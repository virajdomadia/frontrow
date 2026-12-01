"""Orders, payments and tickets (06 §C): `/orders`, `/orders/{id}/verify`, `/orders/{id}/demo-pay`,
`/webhooks/razorpay`, `/tickets/{order_id}`, `/my/tickets`. Everything here is per-user and
`no-store`."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_session
from app.errors import ApiError
from app.models import Order, User, WebhookEvent
from app.models.enums import OrderStatus
from app.redis import optional_redis, require_redis
from app.schemas.orders import AppPay, CreateOrder, MyTickets, TicketBundle, VerifyPayment
from app.schemas.orders import Order as OrderOut
from app.services import boxoffice, push, reviews
from app.services import orders as svc
from app.services import tickets as tokens
from app.services.auth import Auth, holder_of, is_demo, require_auth
from app.services.mail import mailer_for, ticket_mail
from app.services.payments import Gateway, gateway_for, webhook_signature_ok
from app.services.schedules import BOOKER_DOMAIN, IST

log = logging.getLogger(__name__)

router = APIRouter(tags=["orders"])

Db = Annotated[AsyncSession, Depends(get_session)]
Signed = Annotated[Auth, Depends(require_auth)]
OptRedis = Annotated[Redis | None, Depends(optional_redis)]


def gateway(request: Request) -> Gateway:
    return gateway_for(request.app)


Pay = Annotated[Gateway, Depends(gateway)]


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _no_mail(user: User) -> bool:
    """Demo and seeded accounts aren't real inboxes."""
    return is_demo(user) or user.email.endswith(BOOKER_DOMAIN)


def email_tickets(request: Request, db: AsyncSession) -> svc.OnPaid:
    """After a sale: push to the phone that booked (v4 M4) and email the M-ticket link (R7).
    Never email demo or seeded accounts, never block the sale — `confirm` logs a failure and
    moves on."""

    async def send(order: Order) -> None:
        mailer = mailer_for(request.app)
        user = await db.get(User, order.user_id) if order.user_id else None
        if user is None:
            return
        show, screen = await svc.show_out(db, order.show_id)
        seats = await svc.seats_out(db, order, screen)
        settings: Settings = request.app.state.settings
        when = show.starts_at.astimezone(IST).strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
        if mailer is not None and not _no_mail(user):  # the email first: it's the receipt
            await mailer.send(
                ticket_mail(
                    user.email,
                    title=show.film.title,
                    when=when,
                    cinema=f"{show.cinema.name} · {show.screen_name}",
                    seats=", ".join(s.label for s in seats),
                    url=f"{settings.web_url.rstrip('/')}/tickets/{order.id}",
                )
            )
        await push.notify(
            request.app, [user.id], title=f"Booked: {show.film.title}",
            body=f"{when}, {show.cinema.name}. Seats {', '.join(s.label for s in seats)}",
            path=f"/ticket/{order.id}", sid=order.sid,
        )  # fmt: skip

    return send


async def mail_if_cancelled(
    request: Request, db: AsyncSession, order: Order, now: datetime
) -> None:
    """A payment that landed after the show was cancelled gets the cancellation email now,
    not only if the owner runs cancel again (idempotent: one email per order)."""
    if order.status == OrderStatus.REFUNDED and order.refund_reason == svc.SHOW_CANCELLED:
        settings: Settings = request.app.state.settings
        await boxoffice.mail_cancelled(
            db, mailer_for(request.app), order.show_id, web_url=settings.web_url, now=now
        )


@router.post("/orders", response_model=OrderOut, status_code=201)
async def create_order(
    body: CreateOrder,
    request: Request,
    response: Response,
    db: Db,
    auth: Signed,
    pay: Pay,
    redis: Annotated[Redis, Depends(require_redis)],
) -> OrderOut:
    """Check the holds, price the seats server-side, open a gateway order. 409 `hold_missing`
    when a hold lapsed; pressing Proceed twice returns the same pending order."""
    _no_store(response)
    holder = holder_of(request, response, auth, create=False)
    if holder is None:
        raise ApiError(
            "hold_missing",
            "Pick your seats on the map first",
            status=409,
            details={"missing": body.seat_ids},
        )
    order = await svc.create(
        db,
        redis,
        pay,
        user=auth.user,
        holder=holder,
        show_id=body.show_id,
        seat_ids=body.seat_ids,
        now=datetime.now(UTC),
    )
    return _app_pay(request, await svc.view(db, order, pay, user=auth.user, redis=redis))


@router.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: str,
    request: Request,
    response: Response,
    db: Db,
    auth: Signed,
    pay: Pay,
    redis: OptRedis,
) -> OrderOut:
    _no_store(response)
    order = await svc.owned_order(db, order_id, auth.user, datetime.now(UTC))
    return _app_pay(request, await svc.view(db, order, pay, user=auth.user, redis=redis))


def _app_pay(request: Request, out: OrderOut) -> OrderOut:
    if out.status == "pending" and out.razorpay_order_id:
        out.app_pay_token = tokens.sign_pay(request.app.state.settings, out.id, out.pay_by)
    return out


@router.get("/orders/{order_id}/app-pay", response_model=AppPay)
async def app_pay(
    order_id: str, token: str, request: Request, response: Response, db: Db, pay: Pay
) -> AppPay:
    """The website checkout for the app in Expo Go reads the payment's details here, by the
    order's `app_pay_token`, so a link can't point Frontrow's page at someone else's Razorpay."""
    _no_store(response)
    now = datetime.now(UTC)
    found = tokens.paying(request.app.state.settings, token, now=now)
    order = await db.get(Order, found) if found and str(found) == order_id else None
    if order is None or order.status != OrderStatus.PENDING or not order.razorpay_order_id:
        raise ApiError("not_found", "No order to pay")
    show, _ = await svc.show_out(db, order.show_id)
    return AppPay(
        key_id=pay.key_id or "", razorpay_order_id=order.razorpay_order_id,
        amount_paise=order.total_paise, film=show.film.title,
    )  # fmt: skip


@router.post("/orders/{order_id}/verify", response_model=OrderOut)
async def verify_payment(
    order_id: str,
    body: VerifyPayment,
    request: Request,
    response: Response,
    db: Db,
    auth: Signed,
    pay: Pay,
    redis: OptRedis,
) -> OrderOut:
    """The Checkout handler's fast path: a valid signature confirms at once (the webhook,
    arriving later, finds the order paid and does nothing)."""
    _no_store(response)
    now = datetime.now(UTC)
    order = await svc.owned_order(db, order_id, auth.user, now)
    if not order.razorpay_order_id or not pay.signature_ok(
        order.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature
    ):
        raise ApiError("bad_signature", "The payment signature didn't verify", status=400)
    # A signature proves authorisation, not capture: check the payment itself, and capture it
    # here (if the order still needs it) rather than wait on the account's auto-capture timing.
    payment = await pay.payment(body.razorpay_payment_id)
    if not _matches(payment, order):
        raise ApiError("payment_mismatch", "That payment isn't for this order", status=400)
    status = payment.get("status")
    if status in ("authorized", "captured"):
        order = await svc.take_payment(
            db, redis, pay, order.id, payment_id=body.razorpay_payment_id,
            captured=status == "captured", now=now, on_paid=email_tickets(request, db),
        )  # fmt: skip
        await mail_if_cancelled(request, db, order, now)
    elif order.status not in (OrderStatus.PAID, OrderStatus.REFUNDED):
        raise ApiError(
            "payment_pending",
            "Your payment is still being confirmed. Your tickets will appear here once it is.",
            status=409,
        )
    return await svc.view(db, order, pay, user=auth.user, redis=redis)


@router.post("/orders/{order_id}/demo-pay", response_model=OrderOut)
async def demo_pay(
    order_id: str,
    request: Request,
    response: Response,
    db: Db,
    auth: Signed,
    pay: Pay,
    redis: OptRedis,
) -> OrderOut:
    """Test-mode payment when no Razorpay keys are configured: confirms through the same path
    as a webhook. 409 when real Razorpay is configured."""
    _no_store(response)
    if pay.mode != "demo":
        raise ApiError("conflict", "Pay with Razorpay Checkout")
    now = datetime.now(UTC)
    order = await svc.owned_order(db, order_id, auth.user, now)
    order = await svc.confirm(
        db, redis, pay, order.id, payment_id=svc.demo_payment_id(), now=now,
        on_paid=email_tickets(request, db),
    )  # fmt: skip
    await mail_if_cancelled(request, db, order, now)
    return await svc.view(db, order, pay, user=auth.user, redis=redis)


def _matches(payment: dict[str, Any], order: Order) -> bool:
    """The gateway's payment is for this order, in full, in rupees."""
    return (
        payment.get("order_id") == order.razorpay_order_id
        and payment.get("amount") == order.total_paise
        and payment.get("currency") == "INR"
    )


def _method(payment: dict[str, Any]) -> str:
    kind = str(payment.get("method") or "").upper()
    return f"Razorpay · {kind}" if kind else "Razorpay"


@router.post("/webhooks/razorpay", tags=["webhooks"])
async def razorpay_webhook(request: Request, db: Db, pay: Pay, redis: OptRedis) -> dict[str, str]:
    """HMAC-checked; deduplicated by Razorpay's event id (a replay is a no-op); always 200
    once the signature is good, so Razorpay stops retrying."""
    settings: Settings = request.app.state.settings
    if settings.razorpay_webhook_secret is None:
        raise ApiError("unavailable", "Webhooks are not configured")
    body = await request.body()
    if not webhook_signature_ok(settings, body, request.headers.get("x-razorpay-signature")):
        raise ApiError("bad_signature", "Invalid webhook signature", status=400)
    event_id = request.headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest()
    try:
        event: dict[str, Any] = json.loads(body)
    except ValueError as e:
        raise ApiError("validation", "Webhook body is not JSON") from e

    fresh = await db.scalar(
        pg_insert(WebhookEvent)
        .values(id=event_id)
        .on_conflict_do_nothing()
        .returning(WebhookEvent.id)
    )
    if fresh is None:
        await db.rollback()
        return {"status": "duplicate"}

    kind = event.get("event")
    paid = kind in ("payment.authorized", "payment.captured")
    payment = (event.get("payload") or {}).get("payment", {}).get("entity", {})
    rzp_order = payment.get("order_id")
    order = None
    if rzp_order:
        order = await db.scalar(select(Order).where(Order.razorpay_order_id == rzp_order))
    if paid and order is not None and not _matches(payment, order):
        log.error("webhook %s: payment doesn't match order %s; not confirmed", event_id, order.id)
        await db.commit()
        return {"status": "ignored"}
    if paid and order is not None and payment.get("id"):
        # The event row commits in the same transaction as the confirm: if capturing or
        # confirming fails, neither sticks and Razorpay's retry gets a clean second go.
        now = datetime.now(UTC)
        order = await svc.take_payment(
            db, redis, pay, order.id, payment_id=str(payment["id"]),
            captured=kind == "payment.captured", now=now, method=_method(payment),
            on_paid=email_tickets(request, db),
        )  # fmt: skip
        await mail_if_cancelled(request, db, order, now)
        return {"status": "confirmed"}
    if kind == "payment.failed" and rzp_order:
        await svc.mark_failed(db, rzp_order)
        return {"status": "failed"}
    await db.commit()
    log.info("webhook %s ignored (%s)", event_id, kind)
    return {"status": "ignored"}


@router.get("/tickets/{order_id}", response_model=TicketBundle)
async def get_tickets(
    order_id: str, request: Request, response: Response, db: Db, auth: Signed, pay: Pay
) -> TicketBundle:
    """One QR per seat. Someone else's order → 404."""
    _no_store(response)
    bundle = await svc.ticket_bundle(
        db, request.app.state.settings, pay, order_id, user=auth.user, now=datetime.now(UTC)
    )
    bundle.emailed = mailer_for(request.app) is not None and not _no_mail(auth.user)
    bundle.review = await reviews.mine(db, bundle.order.show.film.slug, auth.user, bundle.order.id)
    return bundle


@router.get("/my/tickets", response_model=MyTickets)
async def my_tickets(response: Response, db: Db, auth: Signed) -> MyTickets:
    _no_store(response)
    return await svc.my_tickets(db, auth.user, now=datetime.now(UTC))
