"""The marketplace view for Frontrow staff (L8, R2-8): tickets sold, sales, Frontrow's fee and
the busiest films and cinemas for today / the last 7 / 30 days. Paid orders only: a refund
takes its order back out. Sales are ticket sales before the fee, the same as the owner's Today
board, so the two always agree; the fee is reported beside them. Aggregates are cached in
Redis for a minute (best effort: without Redis every read computes), so a busy console doesn't
keep waking Neon."""

from __future__ import annotations

from datetime import datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Cinema, Film, Order, OrderSeat, Screen, Show
from app.models.enums import OrderChannel, OrderStatus
from app.schemas.staff import Marketplace, Ranked
from app.services.schedules import IST

CACHE_SECONDS = 60


def since_of(period: str, now: datetime) -> datetime:
    if period == "today":
        return datetime.combine(now.astimezone(IST).date(), datetime.min.time(), IST)
    return now - timedelta(days=7 if period == "week" else 30)


async def _ranked(db: AsyncSession, since: datetime, *cols) -> list[Ranked]:  # type: ignore[no-untyped-def]
    seats = (  # the period's paid orders only, not every order ever
        select(OrderSeat.order_id, func.count().label("n"))
        .join(Order, Order.id == OrderSeat.order_id)
        .where(Order.status == OrderStatus.PAID, Order.paid_at >= since)
        .group_by(OrderSeat.order_id)
        .subquery()
    )
    rows = await db.execute(
        select(*cols, func.sum(seats.c.n), func.sum(Order.subtotal_paise))
        .select_from(Order)
        .join(seats, seats.c.order_id == Order.id)
        .join(Show, Show.id == Order.show_id)
        .join(Film, Film.id == Show.film_id)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .where(Order.status == OrderStatus.PAID, Order.paid_at >= since)
        .group_by(*cols)
        .order_by(func.sum(seats.c.n).desc(), cols[0])
        .limit(5)
    )
    return [
        Ranked(
            name=name,
            detail=", ".join(detail) if isinstance(detail, list) else detail,
            tickets=int(n),
            sales_paise=int(paise),
        )
        for name, detail, n, paise in rows.tuples()
    ]


async def compute(db: AsyncSession, period: str, now: datetime) -> Marketplace:
    # shortcut: scans the period's orders (no index on paid_at), once a minute at most thanks to
    # the cache; add an index on (status, paid_at) when orders reach the hundreds of thousands.
    since = since_of(period, now)
    paid = (Order.status == OrderStatus.PAID, Order.paid_at >= since)
    orders, sales, fee, counter = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Order.subtotal_paise), 0),
                func.coalesce(func.sum(Order.fee_paise), 0),
                func.coalesce(
                    func.sum(Order.subtotal_paise).filter(Order.channel == OrderChannel.COUNTER), 0
                ),
            ).where(*paid)
        )
    ).one()
    tickets = await db.scalar(select(func.count()).select_from(OrderSeat).join(Order).where(*paid))
    return Marketplace(
        period=period,  # type: ignore[arg-type]
        since=since,
        orders=orders,
        tickets=tickets or 0,
        sales_paise=sales,
        fee_paise=fee,
        counter_paise=counter,
        films=await _ranked(db, since, Film.title, Film.languages),
        cinemas=await _ranked(db, since, Cinema.name, Cinema.area),
        cached_at=now,
    )


async def marketplace(
    db: AsyncSession, redis: Redis | None, period: str, now: datetime
) -> Marketplace:
    key = f"fr:mk:{period}"  # every Frontrow key starts fr: (the Upstash db is shared)
    if redis is not None:
        try:
            if hit := await redis.get(key):
                return Marketplace.model_validate_json(hit)
        except RedisError:
            redis = None
    out = await compute(db, period, now)
    if redis is not None:
        try:
            await redis.set(key, out.model_dump_json(), ex=CACHE_SECONDS)
        except RedisError:
            pass
    return out
