"""Frontrow staff routes (06 §C 🛠): staff only (customers and owners get 403); the demo staff
account reads everything and changes nothing (403 `demo_read_only`), and sees owners' contact
details masked and their request notes left out — anyone on the internet can open it."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from redis.asyncio import Redis
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.errors import ApiError
from app.models import EmailOutbox
from app.redis import optional_redis
from app.schemas.staff import (
    BusinessDecision,
    FilmIn,
    Marketplace,
    OutboxItem,
    RefundIn,
    RequestDecision,
    StaffBooking,
    StaffBusiness,
    StaffCounts,
    StaffFilm,
    StaffFilmRequest,
)
from app.schemas.v3 import MarkPaid, RemoveReview, StaffPayoutRow, StaffPayouts, StaffReview
from app.services import money, outbox, reviews, support, waitlist
from app.services import staff as svc
from app.services.auth import (
    DEMO_DOMAIN,
    Auth,
    initials,
    is_demo,
    mask_email,
    mask_phone,
    require_staff,
    require_staff_writer,
)
from app.services.mail import mailer_for
from app.services.marketplace import marketplace
from app.services.payments import gateway_for
from app.services.schedules import BOOKER_DOMAIN

router = APIRouter(prefix="/staff", tags=["frontrow staff"])

Db = Annotated[AsyncSession, Depends(get_session)]
Reader = Annotated[Auth, Depends(require_staff)]
Writer = Annotated[Auth, Depends(require_staff_writer)]


def _now(response: Response) -> datetime:
    response.headers["Cache-Control"] = "no-store"
    return datetime.now(UTC)


@router.get("/counts", response_model=StaffCounts)
async def counts(response: Response, db: Db, staff: Reader) -> StaffCounts:
    _now(response)
    return await svc.counts(db)


@router.get("/films", response_model=list[StaffFilm])
async def films(response: Response, db: Db, staff: Reader) -> list[StaffFilm]:
    return await svc.list_films(db, _now(response))


@router.get("/films/{film_id}", response_model=StaffFilm)
async def film(film_id: str, response: Response, db: Db, staff: Reader) -> StaffFilm:
    return await svc.get_film(db, film_id, _now(response))


@router.post("/films", response_model=StaffFilm, status_code=201)
async def add_film(body: FilmIn, response: Response, db: Db, staff: Writer) -> StaffFilm:
    """Add a film to the shared catalogue; with `request_id`, the owner's request is answered."""
    return await svc.create_film(db, staff.user, body, _now(response))


@router.patch("/films/{film_id}", response_model=StaffFilm)
async def edit_film(
    film_id: str, body: FilmIn, response: Response, db: Db, staff: Writer
) -> StaffFilm:
    """Edit details or move the status on (coming soon → now showing → ended)."""
    return await svc.update_film(db, film_id, body, _now(response))


@router.get("/film-requests", response_model=list[StaffFilmRequest])
async def film_requests(
    response: Response,
    db: Db,
    staff: Reader,
    status: Literal["open", "added", "declined"] | None = None,
) -> list[StaffFilmRequest]:
    _now(response)
    out = await svc.list_requests(db, status)
    if is_demo(staff.user):
        for r in out:
            r.note = None
    return out


@router.patch("/film-requests/{request_id}", response_model=StaffFilmRequest)
async def decide_request(
    request_id: str, body: RequestDecision, response: Response, db: Db, staff: Writer
) -> StaffFilmRequest:
    """Decline with a reason, or link a film that is already in the catalogue."""
    _now(response)
    return await svc.decide_request(db, request_id, body)


@router.get("/businesses", response_model=list[StaffBusiness])
async def businesses(
    response: Response,
    db: Db,
    staff: Reader,
    status: Annotated[
        Literal["pending", "verified", "rejected", "suspended"] | None, Query()
    ] = None,
) -> list[StaffBusiness]:
    out = await svc.list_businesses(db, status, _now(response))
    if is_demo(staff.user):
        for b in out:
            b.phone = mask_phone(b.phone)
            for p in b.owners:
                p.name, p.email = initials(p.name), mask_email(p.email)
            for h in b.history:
                h.staff = initials(h.staff)
    return out


@router.patch("/businesses/{business_id}", response_model=StaffBusiness)
async def decide_business(
    business_id: str, body: BusinessDecision, response: Response, db: Db, staff: Writer
) -> StaffBusiness:
    """Approve (their shows go public), reject with a reason, suspend a verified business with
    a reason (its shows hide; tickets sold still work) or reinstate it."""
    return await svc.decide_business(db, staff.user, business_id, body, _now(response))


@router.get("/outbox", response_model=list[OutboxItem])
async def email_outbox(response: Response, db: Db, staff: Reader) -> list[OutboxItem]:
    """The latest 100 customer emails with their send status: the preview of what customers
    get while SMTP is off. Demo staff see only demo and seeded accounts' emails, masked (the
    same wall as Support)."""
    _now(response)
    stmt = select(EmailOutbox).order_by(EmailOutbox.created_at.desc()).limit(100)
    demo = is_demo(staff.user)
    if demo:
        stmt = stmt.where(
            or_(
                EmailOutbox.to_email.like(f"%{DEMO_DOMAIN}"),
                EmailOutbox.to_email.like(f"%{BOOKER_DOMAIN}"),
            )
        )
    return [
        OutboxItem(
            id=r.id,
            to=mask_email(r.to_email) if demo else r.to_email,
            subject=r.subject,
            body=r.body,
            kind=r.kind,
            status=r.status,  # type: ignore[arg-type]
            error=r.error,
            order_id=r.order_id,
            created_at=r.created_at,
            sent_at=r.sent_at,
        )
        for r in await db.scalars(stmt)
    ]


@router.post("/outbox/retry", response_model=list[OutboxItem])
async def retry_emails(
    request: Request, response: Response, db: Db, staff: Writer
) -> list[OutboxItem]:
    """Send again the emails that didn't go out (`not_sent` while SMTP was off, `failed`), 25 a
    call; returns the outbox. 503 `email_unavailable` while SMTP is still off."""
    mailer = mailer_for(request.app)
    if mailer is None:
        raise ApiError(
            "email_unavailable", "Email is still switched off on this site. Set up SMTP first.",
            status=503,
        )  # fmt: skip
    await outbox.retry(db, mailer, now=_now(response))
    return await email_outbox(response, db, staff)


# --- L7: customer support (every change audited in staff_actions) --------------------------------


@router.get("/bookings", response_model=list[StaffBooking])
async def find_bookings(
    response: Response, db: Db, staff: Reader, q: Annotated[str, Query(max_length=200)]
) -> list[StaffBooking]:
    """Bookings by order id, the 8-character booking ID, or the customer's email (newest 20).
    The demo staff account finds only demo bookings, masked."""
    _now(response)
    return await support.find(db, q, demo=is_demo(staff.user))


@router.post("/orders/{order_id}/resend", response_model=StaffBooking)
async def resend_ticket(
    order_id: str, request: Request, response: Response, db: Db, staff: Writer
) -> StaffBooking:
    """Email the M-ticket link again (through the outbox: the status shows in `emails`)."""
    return await support.resend(
        db, mailer_for(request.app), staff.user, order_id,
        web_url=request.app.state.settings.web_url, now=_now(response),
    )  # fmt: skip


@router.post("/orders/{order_id}/refund", response_model=StaffBooking)
async def refund_order(
    order_id: str,
    body: RefundIn,
    request: Request,
    response: Response,
    db: Db,
    staff: Writer,
    redis: Annotated[Redis | None, Depends(optional_redis)],
) -> StaffBooking:
    """Refund a paid online booking in full, once (409 when already refunded, a ticket was
    scanned in, or it's a counter sale). The seats go back on sale; the customer is emailed."""
    now = _now(response)
    out = await support.refund(
        db, redis, gateway_for(request.app), mailer_for(request.app), staff.user, order_id,
        body.reason.strip(), web_url=request.app.state.settings.web_url, now=now,
    )  # fmt: skip
    await waitlist.nudge(request.app, db, redis, out.show.id, now=now)  # freed seats → the line
    return out


# --- L8: the marketplace view -----------------------------------------------------------------


@router.get("/marketplace", response_model=Marketplace)
async def marketplace_view(
    response: Response,
    db: Db,
    staff: Reader,
    redis: Annotated[Redis | None, Depends(optional_redis)],
    period: Literal["today", "week", "month"] = "today",
) -> Marketplace:
    """Tickets, sales, Frontrow's fee and the busiest films and cinemas (cached a minute).
    No personal data, so the demo staff account sees the same numbers."""
    return await marketplace(db, redis, period, _now(response))


# --- v3 A4: payouts -------------------------------------------------------------------------------


@router.get("/payouts", response_model=StaffPayouts)
async def payouts(response: Response, db: Db, staff: Reader) -> StaffPayouts:
    """What each cinema business is owed per closed week (online sales minus Frontrow's fee),
    and what was marked paid. Ledger only. Business totals, no personal data."""
    return await money.staff_payouts(db, _now(response))


@router.patch(
    "/payouts",
    response_model=StaffPayoutRow,
    responses={409: {"description": "`week_open`, `nothing_owed` or `already_paid`"}},
)
async def mark_paid(body: MarkPaid, response: Response, db: Db, staff: Writer) -> StaffPayoutRow:
    """Mark a business's closed week paid: its statement is frozen, once, and audited."""
    return await money.mark_paid(db, staff.user, body.business_id, body.week_start, _now(response))


# --- v3 A6: review moderation ---------------------------------------------------------------------


@router.get("/reviews", response_model=list[StaffReview])
async def staff_reviews(
    response: Response,
    db: Db,
    staff: Reader,
    status: Literal["live", "removed"] = "live",
    q: Annotated[str | None, Query(max_length=60)] = None,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[StaffReview]:
    """The latest reviews on movie pages (or the removed ones), 20 at a time from `offset`.
    Masked for the demo account, and removed reviews' words hidden from it."""
    _now(response)
    demo = is_demo(staff.user)
    return await reviews.staff_list(db, removed=status == "removed", q=q, demo=demo, offset=offset)


@router.patch("/reviews/{review_id}", response_model=StaffReview)
async def remove_review(
    review_id: str, body: RemoveReview, response: Response, db: Db, staff: Writer
) -> StaffReview:
    """Remove an abusive review from the movie page, with a reason (audited)."""
    return await reviews.remove(db, staff.user, review_id, body.reason.strip(), _now(response))
