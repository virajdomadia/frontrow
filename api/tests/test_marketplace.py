"""L8: the marketplace view. Tickets, sales and Frontrow's fee for today / the last 7 / 30 days
match the paid orders (seeded + new, refunds left out), busiest films and cinemas rank by
tickets; the answer is cached for a minute; staff only (demo staff may look: no personal data)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Order, OrderSeat
from app.models.enums import OrderStatus
from app.seed import seed
from app.services import orders as order_svc
from app.services.schedules import IST
from tests.helpers import demo, orbit_owner, tab
from tests.test_boxoffice import orbit_show
from tests.test_cancel import CountingGateway, buy

pytestmark = [pytest.mark.db, pytest.mark.redis]


async def expected(db: AsyncSession, since: datetime) -> tuple[int, int, int]:
    paid = (Order.status == OrderStatus.PAID, Order.paid_at >= since)
    tickets = await db.scalar(select(func.count()).select_from(OrderSeat).join(Order).where(*paid))
    sales, fee = (
        await db.execute(
            select(func.sum(Order.subtotal_paise), func.sum(Order.fee_paise)).where(*paid)
        )
    ).one()
    return tickets or 0, sales or 0, fee or 0


async def test_numbers_match_the_orders(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    now = datetime.now(UTC)
    await seed(db_engine, now=now)
    found = await orbit_show(db)
    db_app.state.gateway = CountingGateway()
    free = found.all_free
    await buy(db_app, "fan", found.show.id, free[:3])
    refunded = await buy(db_app, "other", found.show.id, [free[3]])
    async with tab(db_app) as staff, tab(db_app) as customer:
        await demo(staff, "staff")  # read-only staff may look: there is no personal data here
        await demo(customer, "customer")
        assert (await customer.get("/staff/marketplace")).status_code == 403
        await order_svc.refund_order(db, db_app.state.gateway, uuid.UUID(refunded), "support")

        midnight = datetime.combine(now.astimezone(IST).date(), datetime.min.time(), IST)
        for period, since in (
            ("today", midnight),
            ("week", now - timedelta(days=7)),
            ("month", now - timedelta(days=30)),
        ):
            res = await staff.get("/staff/marketplace", params={"period": period})
            assert res.status_code == 200, res.text
            body = res.json()
            tickets, sales, fee = await expected(db, since)
            assert (body["tickets"], body["sales_paise"], body["fee_paise"]) == (
                tickets,
                sales,
                fee,
            ), period
            assert body["tickets"] >= 3
            films = body["films"]
            assert films and films == sorted(films, key=lambda f: -f["tickets"])
            assert len(films) <= 5 and len(body["cinemas"]) <= 5
            assert sum(c["tickets"] for c in body["cinemas"]) <= body["tickets"]

        # One cinema's "booked today" never exceeds the whole marketplace's (one definition).
        market = (await staff.get("/staff/marketplace", params={"period": "today"})).json()
        async with tab(db_app) as owner:
            await orbit_owner(db_app, owner, db)
            board = (await owner.get("/owner/today")).json()
        assert 3 <= board["booked_tickets"] <= market["tickets"]
        assert board["booked_paise"] <= market["sales_paise"]

        # Cached for a minute: a new sale shows on the next minute's read, not this one.
        before = (await staff.get("/staff/marketplace", params={"period": "today"})).json()
        await buy(db_app, "late", found.show.id, [free[5]])
        again = (await staff.get("/staff/marketplace", params={"period": "today"})).json()
        assert again["tickets"] == before["tickets"]
        assert (await staff.get("/staff/marketplace", params={"period": "year"})).status_code == 422
