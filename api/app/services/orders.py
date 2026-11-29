"""Orders, payment confirmation and tickets (04 §6, R6/R7).

Create: every seat must still be held by the caller (Redis) and unsold (Postgres); the total is
computed here from `show_prices` + the flat fee, never taken from the client; the gateway order
is created; the price per seat is frozen in `order_seats`.

Confirm (`verify` fast path, webhook, demo pay — all the same function, all idempotent through
`orders.status` under a row lock): insert one ticket per seat. `UNIQUE (show_id, seat_id)` is
the final guard — if the hold lapsed and someone else bought a seat meanwhile, the insert fails,
the payment is refunded and the order is `refunded` with `refund_reason = seat_sold`. If the
hold lapsed but the seats are still free, the sale simply goes through (paid after expiry).
A refund the gateway didn't take leaves `refund_id` empty ("refund in progress") and is retried
whenever the order is read or confirmed again (no cron).

Pending orders older than 15 minutes read as `expired` (no cron).
"""

from __future__ import annotations

import logging
import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import ApiError
from app.models import Cinema, Film, Order, OrderSeat, Screen, Seat, Show, ShowPrice, Ticket, User
from app.models.enums import OrderChannel, OrderStatus, ShowStatus
from app.schemas.orders import (
    Customer,
    MyTickets,
    OrderCinema,
    OrderFilm,
    OrderSeatOut,
    OrderShow,
    TicketBundle,
    TicketGroup,
    TicketOut,
)
from app.schemas.orders import Order as OrderOut
from app.services import holds
from app.services import tickets as tokens
from app.services.payments import Gateway
from app.services.schedules import FEE_PAISE
from app.services.shows import check_seats, load, parse_id, show_lock, taken_seats

log = logging.getLogger(__name__)

PAY_WINDOW = timedelta(minutes=15)
SEAT_SOLD = "seat_sold"
SEAT_UNAVAILABLE = "seat_unavailable"  # the cinema blocked it while the customer paid (L3)
SHOW_CANCELLED = "show_cancelled"  # the cinema cancelled the show (L5)
SUPPORT = "support"  # Frontrow staff refunded it for the customer (L7)
CASH_REFUND = "cash"  # a counter sale's refund is cash handed back at the box office (L5)
VOIDED = "void"  # never captured: Razorpay releases the authorisation itself, nothing to refund

OnPaid = Callable[[Order], Awaitable[None]]


def seat_label(row: str, n: int) -> str:
    """ "G9" — row letters run on from the stalls into the balcony, so they're unique."""
    return f"{row}{n}"


# --- create ---------------------------------------------------------------------------------------


async def create(
    db: AsyncSession,
    redis: Redis,
    gateway: Gateway,
    *,
    user: User,
    holder: str,
    show_id: uuid.UUID,
    seat_ids: list[str],
    now: datetime,
) -> Order:
    show, _, _, _ = await load(db, show_id, now)
    ids = await check_seats(db, show, seat_ids)

    # Idempotent: Proceed pressed twice (or a refresh) returns the same pending order. The lock
    # on the user makes a double-submit wait for the first to commit, then find its order.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    for existing in await db.scalars(
        select(Order).where(
            Order.user_id == user.id,
            Order.show_id == show.id,
            Order.status == OrderStatus.PENDING,
            Order.created_at > now - PAY_WINDOW,
        )
    ):
        seats = {
            str(s)
            for s in await db.scalars(
                select(OrderSeat.seat_id).where(OrderSeat.order_id == existing.id)
            )
        }
        if seats == set(ids):
            return existing

    mine, _ = await holds.owned(redis, show.id, holder, ids)
    missing = [s for s in ids if s not in set(mine)]
    if missing:
        raise ApiError(
            "hold_missing",
            "Your hold on these seats has lapsed. Pick them again on the map.",
            status=409,
            details={"missing": missing},
        )
    sold, blocked = await taken_seats(db, show.id)
    gone = (set(sold) | set(blocked)) & set(ids)
    if gone:
        raise ApiError(
            "seat_taken", "Some of these seats aren't available any more", status=409,
            details={"taken": sorted(gone)},
        )  # fmt: skip

    prices = {
        p.tier_key: p.price_paise
        for p in await db.scalars(select(ShowPrice).where(ShowPrice.show_id == show.id))
    }
    seat_rows = list(await db.scalars(select(Seat).where(Seat.id.in_([uuid.UUID(i) for i in ids]))))
    subtotal = sum(prices[s.tier_key] for s in seat_rows)
    fee = FEE_PAISE * len(seat_rows)
    order = Order(
        user_id=user.id,
        sid=holder,
        show_id=show.id,
        status=OrderStatus.PENDING,
        subtotal_paise=subtotal,
        fee_paise=fee,
        total_paise=subtotal + fee,
    )
    db.add(order)
    await db.flush()
    db.add_all(
        OrderSeat(
            order_id=order.id, seat_id=s.id, tier_key=s.tier_key, price_paise=prices[s.tier_key]
        )
        for s in seat_rows
    )
    order.razorpay_order_id = await gateway.create_order(order.total_paise, receipt=str(order.id))
    await db.commit()
    return order


# --- read -----------------------------------------------------------------------------------------


async def expire_if_stale(db: AsyncSession, order: Order, now: datetime) -> None:
    if order.status == OrderStatus.PENDING and order.created_at + PAY_WINDOW <= now:
        order.status = OrderStatus.EXPIRED
        await db.commit()


async def owned_order(db: AsyncSession, order_id: str, user: User, now: datetime) -> Order:
    """The caller's order, or 404 — someone else's order doesn't exist for them."""
    order = await db.get(Order, parse_id(order_id, "order"))
    if order is None or order.user_id != user.id:
        raise ApiError("not_found", "No such order")
    await expire_if_stale(db, order, now)
    return order


async def show_out(db: AsyncSession, show_id: uuid.UUID) -> tuple[OrderShow, Screen]:
    row = (
        await db.execute(
            select(Show, Film, Screen, Cinema)
            .join(Film, Film.id == Show.film_id)
            .join(Screen, Screen.id == Show.screen_id)
            .join(Cinema, Cinema.id == Screen.cinema_id)
            .where(Show.id == show_id)
        )
    ).one()
    show, film, screen, cinema = row._tuple()
    return (
        OrderShow(
            id=show.id,
            starts_at=show.starts_at,
            ends_at=show.ends_at,
            language=show.language,
            format=show.format,
            screen_name=screen.name,
            film=OrderFilm(
                slug=film.slug,
                title=film.title,
                cert=film.cert.value if film.cert else None,  # type: ignore[arg-type]
                poster_url=film.poster_url,
                runtime_min=film.runtime_min,
            ),
            cinema=OrderCinema(
                id=cinema.id, name=cinema.name, area=cinema.area, address=cinema.address
            ),
        ),
        screen,
    )


async def seats_out(db: AsyncSession, order: Order, screen: Screen) -> list[OrderSeatOut]:
    tier_labels = {t["key"]: t["label"] for t in screen.tiers}
    rows = (
        await db.execute(
            select(OrderSeat, Seat)
            .join(Seat, Seat.id == OrderSeat.seat_id)
            .where(OrderSeat.order_id == order.id)
            .order_by(Seat.row_label, Seat.number)
        )
    ).all()
    return [
        OrderSeatOut(
            seat_id=str(seat.id),
            label=seat_label(seat.row_label, seat.number),
            tier_key=os.tier_key,
            tier_label=tier_labels.get(os.tier_key, os.tier_key),
            price_paise=os.price_paise,
        )
        for os, seat in (r._tuple() for r in rows)
    ]


def for_update(where):  # type: ignore[no-untyped-def]
    """SELECT … FOR UPDATE that re-reads the row: an Order this session already holds would
    otherwise keep its stale fields (a second refund call saw `paid` and refunded twice)."""
    return select(Order).where(where).with_for_update().execution_options(populate_existing=True)


async def settle_refund(db: AsyncSession, gateway: Gateway, order: Order) -> None:
    """Retry a refund the gateway didn't take the first time — under the order's row lock, so
    two readers (or a reader and a cancel) never ask the gateway twice."""
    if not (
        order.status == OrderStatus.REFUNDED
        and order.refund_id is None
        and order.razorpay_payment_id
    ):
        return
    locked = await db.scalar(for_update(Order.id == order.id))
    if locked is not None and locked.refund_id is None and locked.razorpay_payment_id:
        locked.refund_id = await gateway.refund(locked.razorpay_payment_id, locked.total_paise)
    await db.commit()


async def refund_order(
    db: AsyncSession, gateway: Gateway, order_id: uuid.UUID, reason: str
) -> tuple[Order, bool]:
    """Refund a paid order in full, once, however often it's called (L5 cancel, L7 support).
    Returns the order and whether this call is the one that refunded it.

    1. Under the order's row lock: paid → `refunded` with `reason`, and its tickets are voided
       (deleted, so the seats free up and the QR stops opening the door; the order and its seats
       stay as the record). A ticket already scanned in → 409: the customer has been admitted.
    2. Committed, then under the lock again: the gateway refund, unless one is recorded. A
       counter sale's refund is cash at the box office (`refund_id = "cash"`). A gateway that
       fails leaves `refund_id` empty ("refund in progress"), retried by the next call or read;
       `Gateway.refund` itself adopts a refund Razorpay already has, so a retry after a lost
       answer can't refund twice."""
    order = await db.scalar(for_update(Order.id == order_id))
    if order is None:
        raise ApiError("not_found", "No such order")
    did = order.status == OrderStatus.PAID
    if did:
        # Void only unscanned tickets; a scan committing at the same moment leaves its ticket,
        # and then nothing is refunded.
        total = await db.scalar(
            select(func.count()).select_from(Ticket).where(Ticket.order_id == order.id)
        )
        voided = (
            await db.scalars(
                delete(Ticket)
                .where(Ticket.order_id == order.id, Ticket.checked_in_at.is_(None))
                .returning(Ticket.id)
            )
        ).all()
        if len(voided) != total:
            await db.rollback()
            raise ApiError(
                "already_admitted", "A ticket on this order was already scanned in at the door",
                status=409,
            )  # fmt: skip
        order.status = OrderStatus.REFUNDED
        order.refund_reason = reason
        order.refunded_at = datetime.now(UTC)  # after its week was paid: clawed back (money)
        if order.channel == OrderChannel.COUNTER:
            order.refund_id = CASH_REFUND
    elif order.status != OrderStatus.REFUNDED:
        raise ApiError("conflict", "Only a paid order can be refunded", status=409)
    await db.commit()
    await settle_refund(db, gateway, order)
    return order, did


async def view(
    db: AsyncSession,
    order: Order,
    gateway: Gateway,
    *,
    user: User,
    redis: Redis | None,
) -> OrderOut:
    await settle_refund(db, gateway, order)
    show, screen = await show_out(db, order.show_id)
    seats = await seats_out(db, order, screen)
    hold_expires_at = None
    if order.status == OrderStatus.PENDING and redis is not None:
        try:
            _, hold_expires_at = await holds.owned(
                redis, order.show_id, order.sid, [s.seat_id for s in seats]
            )
        except ApiError:
            hold_expires_at = None
    return OrderOut(
        id=order.id,
        status=order.status.value,  # type: ignore[arg-type]
        show=show,
        seats=seats,
        subtotal_paise=order.subtotal_paise,
        fee_paise=order.fee_paise,
        total_paise=order.total_paise,
        created_at=order.created_at,
        paid_at=order.paid_at,
        payment_method=order.payment_method,
        pay_by=order.created_at + PAY_WINDOW,
        hold_expires_at=hold_expires_at,
        refund_reason=order.refund_reason,
        refund_pending=order.status == OrderStatus.REFUNDED and order.refund_id is None,
        voided=order.refund_id == VOIDED,
        gateway=gateway.mode,
        razorpay_order_id=order.razorpay_order_id,
        key_id=gateway.key_id,
        customer=Customer(name=user.name, email=user.email),
    )


# --- confirm --------------------------------------------------------------------------------------


async def confirm(
    db: AsyncSession,
    redis: Redis | None,
    gateway: Gateway,
    order_id: uuid.UUID,
    *,
    payment_id: str,
    now: datetime,
    method: str | None = None,
    on_paid: OnPaid | None = None,
) -> Order:
    """Turn a captured payment into tickets — or a refund when a seat went to someone else.
    Safe to call any number of times, from any path, concurrently. `on_paid` runs once, after
    the commit, on the call that actually sold the seats (the ticket email)."""
    order = await db.scalar(for_update(Order.id == order_id))
    if order is None:
        raise ApiError("not_found", "No such order")
    if order.status in (OrderStatus.PAID, OrderStatus.REFUNDED):
        await settle_refund(db, gateway, order)
        await db.commit()  # release the row lock
        return order

    seats = list(await db.scalars(select(OrderSeat).where(OrderSeat.order_id == order.id)))
    rows = [
        {
            "id": uuid.uuid4(),
            "order_id": order.id,
            "show_id": order.show_id,
            "seat_id": s.seat_id,
            "user_id": order.user_id,
        }
        for s in seats
    ]
    order.razorpay_payment_id = payment_id
    order.payment_method = method or ("Test payment" if gateway.mode == "demo" else "Razorpay")
    # A block (L3) can land while the customer pays: under the show's lock it either committed
    # first (refund below) or waits for these tickets (and then refuses the sold seats).
    await show_lock(db, order.show_id)
    _, blocked = await taken_seats(db, order.show_id)
    reason = SEAT_UNAVAILABLE if set(blocked) & {str(s.seat_id) for s in seats} else None
    if await db.scalar(select(Show.status).where(Show.id == order.show_id)) == ShowStatus.CANCELLED:
        reason = SHOW_CANCELLED  # paid after the cinema cancelled (L5): no tickets, full refund
    if reason is None:
        try:
            async with db.begin_nested():
                await db.execute(insert(Ticket), rows)
        except IntegrityError:
            reason = SEAT_SOLD
    if reason is not None:
        # A seat went to someone else (or was blocked) after this hold lapsed: refund it all.
        # Recorded and committed first, so the locks aren't held through a slow gateway call;
        # a refund the gateway doesn't take is retried by `settle_refund`.
        order.status = OrderStatus.REFUNDED
        order.refund_reason = reason
        await db.commit()
        await settle_refund(db, gateway, order)  # under the row lock: never twice
        log.info("order %s refunded: %s after the hold lapsed", order.id, reason)
        return order

    order.status = OrderStatus.PAID
    order.paid_at = now
    await db.commit()
    await holds.clear_sold(redis, order.show_id, [str(s.seat_id) for s in seats])
    if on_paid is not None:
        try:
            await on_paid(order)
        except Exception:  # the sale stands whatever happens to the email
            log.exception("after-payment hook failed for order %s", order.id)
    return order


async def unsellable(db: AsyncSession, order: Order) -> str | None:
    """Why this order's seats can't be sold right now, if they can't (cancelled beats blocked
    beats sold). A hint outside the show lock; `confirm` decides under it."""
    if await db.scalar(select(Show.status).where(Show.id == order.show_id)) == ShowStatus.CANCELLED:
        return SHOW_CANCELLED
    sold, blocked = await taken_seats(db, order.show_id)
    seats = {
        str(s)
        for s in await db.scalars(select(OrderSeat.seat_id).where(OrderSeat.order_id == order.id))
    }
    if set(blocked) & seats:
        return SEAT_UNAVAILABLE
    return SEAT_SOLD if set(sold) & seats else None


async def take_payment(
    db: AsyncSession,
    redis: Redis | None,
    gateway: Gateway,
    order_id: uuid.UUID,
    *,
    payment_id: str,
    captured: bool,
    now: datetime,
    method: str | None = None,
    on_paid: OnPaid | None = None,
) -> Order:
    """A gateway payment for this order, from `verify` or the webhook. Captured only while the
    order still needs paying and can still sell; the order's row lock is held through the
    capture, so a second attempt waits and then sees the first.

    - The order is already paid or refunded with another payment: a second attempt (a late UPI
      collect, a second tab). Never kept: refunded if it was captured, else left uncaptured,
      which Razorpay voids on its own with no fee.
    - The same payment again (a retry, a late webhook): nothing to capture, `confirm` no-ops.
    - The seats can't sell (show cancelled, seat sold or blocked): not captured, so it voids;
      the order reads refunded (`refund_id = VOIDED`)."""
    order = await db.scalar(for_update(Order.id == order_id))
    if order is None:
        raise ApiError("not_found", "No such order")
    settled = order.status in (OrderStatus.PAID, OrderStatus.REFUNDED)
    if settled and order.razorpay_payment_id != payment_id:
        log.warning("order %s: extra payment %s not kept", order.id, payment_id)
        # Refunded before anything commits: a failure rolls the webhook's event row back too,
        # so Razorpay retries (and `Gateway.refund` adopts a refund it already made).
        if captured and await gateway.refund(payment_id, order.total_paise) is None:
            raise ApiError(
                "payment_unavailable", "We couldn't settle that payment just now. Try again.",
                status=503,
            )  # fmt: skip
        await db.commit()
        return order
    if not settled and not captured:
        if reason := await unsellable(db, order):
            order.status, order.refund_reason = OrderStatus.REFUNDED, reason
            order.refund_id = VOIDED
            order.razorpay_payment_id = payment_id
            order.payment_method = method or "Razorpay"
            await db.commit()
            log.info("order %s: payment %s left uncaptured (%s)", order.id, payment_id, reason)
            return order
        await gateway.capture(payment_id, order.total_paise)
    return await confirm(
        db, redis, gateway, order.id, payment_id=payment_id, now=now, method=method, on_paid=on_paid
    )


async def mark_failed(db: AsyncSession, razorpay_order_id: str) -> None:
    order = await db.scalar(for_update(Order.razorpay_order_id == razorpay_order_id))
    if order is not None and order.status == OrderStatus.PENDING:
        order.status = OrderStatus.FAILED
    await db.commit()


def demo_payment_id() -> str:
    return f"pay_demo_{secrets.token_hex(7)}"


# --- tickets --------------------------------------------------------------------------------------


async def ticket_bundle(
    db: AsyncSession,
    settings: Settings,
    gateway: Gateway,
    order_id: str,
    *,
    user: User,
    now: datetime,
) -> TicketBundle:
    order = await owned_order(db, order_id, user, now)
    if order.status != OrderStatus.PAID:
        raise ApiError("not_found", "No tickets for this order")
    out = await view(db, order, gateway, user=user, redis=None)
    labels = {s.seat_id: s for s in out.seats}
    order_of_seats = list(labels)
    exp = tokens.expiry_for(out.show.ends_at)
    tickets = sorted(
        await db.scalars(select(Ticket).where(Ticket.order_id == order.id)),
        key=lambda t: order_of_seats.index(str(t.seat_id)),
    )
    return TicketBundle(
        order=out,
        tickets=[
            TicketOut(
                id=t.id,
                seat_id=str(t.seat_id),
                label=labels[str(t.seat_id)].label,
                tier_label=labels[str(t.seat_id)].tier_label,
                qr_token=tokens.sign(settings, t.id, t.show_id, exp),
                checked_in_at=t.checked_in_at,
            )
            for t in tickets
        ],
    )


async def my_tickets(db: AsyncSession, user: User, *, now: datetime) -> MyTickets:
    orders = list(
        await db.scalars(
            select(Order).where(
                Order.user_id == user.id,
                Order.status == OrderStatus.PAID,
                Order.channel == OrderChannel.ONLINE,  # counter sales are the cinema's (L4)
            )
        )
    )
    scanned = (
        {
            oid: n
            for oid, n in (
                await db.execute(
                    select(Ticket.order_id, func.count())
                    .where(
                        Ticket.order_id.in_([o.id for o in orders]),
                        Ticket.checked_in_at.is_not(None),
                    )
                    .group_by(Ticket.order_id)
                )
            ).tuples()
        }
        if orders
        else {}
    )
    groups: list[TicketGroup] = []
    cache: dict[uuid.UUID, tuple[OrderShow, Screen]] = {}
    for order in orders:
        if order.show_id not in cache:
            cache[order.show_id] = await show_out(db, order.show_id)
        show, screen = cache[order.show_id]
        seats = await seats_out(db, order, screen)
        groups.append(
            TicketGroup(
                order_id=order.id,
                show=show,
                seats=[s.label for s in seats],
                tier_labels=list(dict.fromkeys(s.tier_label for s in seats)),
                total_paise=order.total_paise,
                paid_at=order.paid_at,
                checked_in=scanned.get(order.id, 0),
            )
        )
    upcoming = sorted((g for g in groups if g.show.ends_at > now), key=lambda g: g.show.starts_at)
    past = sorted(
        (g for g in groups if g.show.ends_at <= now), key=lambda g: g.show.starts_at, reverse=True
    )
    return MyTickets(upcoming=upcoming, past=past)
