"""Customer support for Frontrow staff (L7, R2-7): find a booking by ID, the 8-character booking
ID on the ticket, or the customer's email; see its seats, scans, payment and emails; resend the
ticket email; refund it in full through `orders.refund_order` (the L5 refund path: once,
however often it's called). Every change is written to `staff_actions` with who and why.

The demo staff account is walled off: it finds only bookings of demo and seeded accounts, sees
them masked, and can't resend or refund (the router refuses it before this module is reached)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from redis.asyncio import Redis
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import EmailOutbox, Order, StaffAction, Ticket, User
from app.models.enums import OrderChannel, OrderStatus
from app.schemas.orders import Customer
from app.schemas.staff import StaffActionOut, StaffBooking, StaffEmail, StaffSeat
from app.services import holds, outbox
from app.services import orders as order_svc
from app.services.auth import DEMO_DOMAIN, initials, mask_email
from app.services.boxoffice import rupees
from app.services.mail import Mailer, ticket_mail
from app.services.payments import Gateway
from app.services.schedules import BOOKER_DOMAIN, IST
from app.services.shows import parse_id

FOUND_AT_MOST = 20


def demo_account():  # type: ignore[no-untyped-def]
    """The demo customer and the seeded bookers: all demo staff may look at."""
    return or_(User.email.like(f"%{DEMO_DOMAIN}"), User.email.like(f"%{BOOKER_DOMAIN}"))


async def find(db: AsyncSession, q: str, *, demo: bool) -> list[StaffBooking]:
    raw = q.strip().removeprefix("#")
    stmt = select(Order).outerjoin(User, User.id == Order.user_id)
    try:
        stmt = stmt.where(Order.id == uuid.UUID(raw))
    except ValueError:
        if re.fullmatch(r"[0-9a-fA-F]{8}", raw):
            # shortcut: a prefix scan over orders; index a short id column if orders reach millions
            stmt = stmt.where(cast(Order.id, String).like(f"{raw.lower()}%"))
        elif "@" in raw:
            stmt = stmt.where(func.lower(User.email) == raw.lower())
        else:
            raise ApiError(
                "validation",
                "Search by booking ID or the customer's email",
                details={"fields": {"q": "A booking ID (8 characters) or an email address"}},
            ) from None
    if demo:
        stmt = stmt.where(demo_account())
    orders = list(await db.scalars(stmt.order_by(Order.created_at.desc()).limit(FOUND_AT_MOST)))
    return [await booking_out(db, o, demo=demo) for o in orders]


async def history(
    db: AsyncSession,
    *,
    demo: bool,
    order_id: uuid.UUID | None = None,
    business_ids: list[uuid.UUID] | None = None,
) -> list[tuple[uuid.UUID | None, StaffActionOut]]:
    """Audit lines for one order, or for many businesses (keyed by business id)."""
    stmt = select(StaffAction, User.name).join(User, User.id == StaffAction.staff_id)
    if order_id is not None:
        stmt = stmt.where(StaffAction.order_id == order_id)
    else:
        stmt = stmt.where(StaffAction.business_id.in_(business_ids or []))
    rows = await db.execute(stmt.order_by(StaffAction.created_at))
    return [
        (
            a.business_id,
            StaffActionOut(
                action=a.action,  # type: ignore[arg-type]
                note=a.note,
                staff=initials(name) if demo else name,
                at=a.created_at,
            ),
        )
        for a, name in rows.tuples()
    ]


async def booking_out(db: AsyncSession, order: Order, *, demo: bool) -> StaffBooking:
    show, screen = await order_svc.show_out(db, order.show_id)
    seats = await order_svc.seats_out(db, order, screen)
    tickets = await db.execute(
        select(Ticket.seat_id, Ticket.checked_in_at).where(Ticket.order_id == order.id)
    )
    scans = {seat_id: at for seat_id, at in tickets.tuples()}
    user = await db.get(User, order.user_id) if order.user_id else None
    customer = None
    if user is not None:
        customer = Customer(
            name=initials(user.name) if demo else user.name,
            email=mask_email(user.email) if demo else user.email,
        )
    emails = await db.scalars(
        select(EmailOutbox).where(EmailOutbox.order_id == order.id).order_by(EmailOutbox.created_at)
    )
    return StaffBooking(
        id=order.id,
        booking_id=str(order.id)[:8].upper(),
        status=order.status.value,  # type: ignore[arg-type]
        channel=order.channel.value,  # type: ignore[arg-type]
        created_at=order.created_at,
        paid_at=order.paid_at,
        customer=customer,
        show=show,
        seats=[
            StaffSeat(label=s.label, checked_in_at=scans.get(uuid.UUID(s.seat_id))) for s in seats
        ],
        subtotal_paise=order.subtotal_paise,
        fee_paise=order.fee_paise,
        total_paise=order.total_paise,
        payment_method=order.payment_method,
        payment_id=None if demo else order.razorpay_payment_id,
        refund_reason=order.refund_reason,
        refund_pending=order.status == OrderStatus.REFUNDED and order.refund_id is None,
        emails=[StaffEmail(kind=e.kind, status=e.status, at=e.created_at) for e in emails],  # type: ignore[arg-type]
        history=[h for _, h in await history(db, demo=demo, order_id=order.id)],
    )


async def _online_order(db: AsyncSession, order_id: str) -> tuple[Order, User]:
    order = await db.get(Order, parse_id(order_id, "order"))
    if order is None:
        raise ApiError("not_found", "No such order")
    user = await db.get(User, order.user_id) if order.user_id else None
    if order.channel == OrderChannel.COUNTER or user is None:
        raise ApiError(
            "conflict", "A counter sale is paid and refunded in cash at the box office", status=409
        )
    return order, user


def _when(starts_at: datetime) -> str:
    return starts_at.astimezone(IST).strftime("%a %d %b, %I:%M %p").replace(" 0", " ")


async def resend(
    db: AsyncSession, mailer: Mailer | None, staff: User, order_id: str, *, web_url: str,
    now: datetime,
) -> StaffBooking:  # fmt: skip
    order, user = await _online_order(db, order_id)
    if order.status != OrderStatus.PAID:
        raise ApiError("conflict", "Only a paid booking has tickets to send", status=409)
    show, screen = await order_svc.show_out(db, order.show_id)
    seats = await order_svc.seats_out(db, order, screen)
    mail = ticket_mail(
        user.email,
        title=show.film.title,
        when=_when(show.starts_at),
        cinema=f"{show.cinema.name} · {show.screen_name}",
        seats=", ".join(s.label for s in seats),
        url=f"{web_url.rstrip('/')}/tickets/{order.id}",
    )
    row = outbox.queue(
        db, to=user.email, subject=mail.subject, text=mail.text, kind="ticket_resent",
        order_id=order.id,
    )  # fmt: skip
    db.add(StaffAction(staff_id=staff.id, action="resend", order_id=order.id))
    await db.commit()
    await outbox.deliver(db, mailer, [row.id], now=now)
    return await booking_out(db, order, demo=False)


async def refund(
    db: AsyncSession, redis: Redis | None, gateway: Gateway, mailer: Mailer | None,
    staff: User, order_id: str, reason: str, *, web_url: str, now: datetime,
) -> StaffBooking:  # fmt: skip
    order, user = await _online_order(db, order_id)
    # Only a paid booking, or support's own refund the gateway hasn't taken yet (a retry).
    if order.status == OrderStatus.REFUNDED and (
        order.refund_id is not None or order.refund_reason != order_svc.SUPPORT
    ):
        raise ApiError("conflict", "This booking is already refunded", status=409)
    order, did = await order_svc.refund_order(db, gateway, order.id, order_svc.SUPPORT)
    if not did and order.refund_reason != order_svc.SUPPORT:
        # A cancel refunded it while this waited on the lock: its own email covers it.
        raise ApiError("conflict", "This booking is already refunded", status=409)
    if did:  # one audit line per refund, however many staff pressed the button at once
        # On record with the email; a gateway that's down leaves "refund in progress".
        db.add(StaffAction(staff_id=staff.id, action="refund", order_id=order.id, note=reason))
    await holds.announce(redis, order.show_id, "s")  # the seats are free again on open maps
    show, _ = await order_svc.show_out(db, order.show_id)
    when = _when(show.starts_at)
    await outbox.queue_once(
        db, to=user.email, kind="refunded", order_id=order.id,
        subject=f"Refunded: {show.film.title}, {when}",
        text=(
            f"Frontrow support has refunded your booking for {show.film.title} at "
            f"{show.cinema.name} on {when}.\n\n"
            f"We've refunded {rupees(order.total_paise)} in full to the way you paid. "
            "It reaches your account in 5 to 7 working days.\n\n"
            f"Your order: {web_url.rstrip('/')}/checkout/{order.id}"
        ),
    )  # fmt: skip
    await db.commit()
    mails = list(
        await db.scalars(
            select(EmailOutbox.id).where(
                EmailOutbox.order_id == order.id, EmailOutbox.kind == "refunded"
            )
        )
    )
    await outbox.deliver(db, mailer, mails, now=now)
    return await booking_out(db, order, demo=False)
