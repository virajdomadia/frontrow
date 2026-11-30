"""v3 L2: sales reports (A3: totals match orders), the payout ledger (A4: statement = sales −
fee to the paisa; staff mark paid, once) and the seat heatmap (A5: matches the sales)."""

import uuid
from datetime import UTC, datetime, time, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Business, Cinema, Order, Screen, Show, ShowPrice, Ticket, User
from app.models.enums import OrderChannel, OrderStatus, ShowStatus
from app.seed import seed
from app.services.money import monday
from app.services.schedules import _Batch, at_ist, ist_today
from tests.helpers import code_sign_in, demo, orbit_owner, tab
from tests.test_boxoffice import orbit_show

pytestmark = [pytest.mark.db, pytest.mark.redis]

STAFF = "money@frontrow.example"


async def orbit(db: AsyncSession) -> Business:
    found = await db.scalar(select(Business).where(Business.slug == "orbit-cinemas"))
    assert found is not None
    return found


async def sell(
    db: AsyncSession, show_id: uuid.UUID, seats: list[str], price: int, paid_at: datetime,
    *, counter: bool = False, refunded: bool = False,
) -> uuid.UUID:  # fmt: skip
    """One paid order straight into the tables (the seed's own batch writer)."""
    buyer = User(email=f"m-{uuid.uuid4().hex[:8]}@example.com", name="Money Test")
    db.add(buyer)
    await db.flush()
    batch = _Batch(show_id)
    order_id = batch.order(seats, "classic", price, buyer.id, paid_at)
    if counter:
        batch.orders[0].update(
            channel=OrderChannel.COUNTER, fee_paise=0, total_paise=price * len(seats)
        )
    await batch.insert(db)
    if refunded:  # as a refund leaves it: the order and its seats, no tickets
        await db.execute(delete(Ticket).where(Ticket.order_id == order_id))
        await db.execute(
            update(Order).where(Order.id == order_id).values(status=OrderStatus.REFUNDED)
        )
    await db.commit()
    return order_id


async def test_report_totals_match_orders(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    free = found.free["classic"]
    now = datetime.now(UTC)
    await sell(db, found.show.id, free[:2], 17_500, now - timedelta(minutes=5))
    await sell(db, found.show.id, free[2:3], 17_500, now - timedelta(minutes=4), counter=True)
    await sell(db, found.show.id, free[3:4], 17_500, now - timedelta(minutes=3), refunded=True)
    business = await orbit(db)
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        today = ist_today(now)
        frm = (today - timedelta(days=6)).isoformat()
        # The truth, straight from the orders: Orbit's paid orders paid in the window.
        mine = (
            select(Order)
            .join(Show, Show.id == Order.show_id)
            .join(Screen, Screen.id == Show.screen_id)
            .join(Cinema, Cinema.id == Screen.cinema_id)
            .where(
                Cinema.business_id == business.id,
                Order.status == OrderStatus.PAID,
                Order.paid_at >= at_ist(today - timedelta(days=6), time.min),
            )
            .subquery()
        )
        orders, sales, fee = (
            await db.execute(
                select(
                    func.count(), func.sum(mine.c.subtotal_paise), func.sum(mine.c.fee_paise)
                ).select_from(mine)
            )
        ).one()
        for by in ("film", "show", "day"):
            res = await owner.get("/owner/reports", params={"by": by, "from": frm})
            assert res.status_code == 200, res.text
            data = res.json()
            assert (data["orders"], data["sales_paise"], data["fee_paise"]) == (orders, sales, fee)
            assert sum(r["sales_paise"] for r in data["rows"]) == data["sales_paise"]
            assert data["counter_paise"] >= 17_500
        csv = await owner.get("/owner/reports", params={"by": "film", "format": "csv"})
        assert csv.headers["content-type"].startswith("text/csv")
        lines = csv.text.strip().splitlines()
        assert lines[0].startswith("film,orders,tickets,sales_inr")
        assert lines[-1].split(",")[3] == f"{sales / 100:.2f}"
        bad = await owner.get("/owner/reports", params={"from": "2026-01-01", "to": "2026-12-31"})
        assert bad.status_code == 422


async def test_statement_is_sales_minus_fee_to_the_paisa(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    now = datetime.now(UTC)
    await seed(db_engine, now=now, staff=STAFF)
    found = await orbit_show(db)
    free = found.free["classic"]
    # Two weeks back: the seed's own sales go up to 2.5 days back, into last week on Mon-Wed.
    last_monday = monday(ist_today(now)) - timedelta(weeks=2)
    paid_at = at_ist(last_monday + timedelta(days=2), time(19, 0))
    # Odd prices so a rounding slip would show: 2 × ₹173.37 online, ₹99.99 counter, a refund.
    await sell(db, found.show.id, free[:2], 17_337, paid_at)
    await sell(db, found.show.id, free[2:3], 9_999, paid_at, counter=True)
    await sell(db, found.show.id, free[3:4], 50_000, paid_at, refunded=True)
    business = await orbit(db)
    async with tab(db_app) as owner, tab(db_app) as staff, tab(db_app) as demo_staff:
        await orbit_owner(db_app, owner, db)
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        await demo(demo_staff, "staff")
        weeks = (await owner.get("/owner/payouts")).json()
        assert (
            weeks[0]["status"] == "in_progress"
            and weeks[0]["week_start"] == monday(ist_today(now)).isoformat()
        )
        week = next(w for w in weeks if w["week_start"] == last_monday.isoformat())
        assert week["status"] == "due"
        assert week["sales_paise"] == 2 * (17_337 + 3_000)
        assert week["fee_paise"] == 2 * 3_000
        assert week["owed_paise"] == week["sales_paise"] - week["fee_paise"] == 2 * 17_337
        assert week["counter_paise"] == 9_999

        ledger = (await staff.get("/staff/payouts")).json()
        row = next(
            r
            for r in ledger["rows"]
            if r["business_id"] == str(business.id) and r["week_start"] == last_monday.isoformat()
        )
        assert row["owed_paise"] == 2 * 17_337 and row["paid_at"] is None
        assert ledger["due_paise"] >= row["owed_paise"]
        body = {"business_id": str(business.id), "week_start": last_monday.isoformat()}
        assert (await demo_staff.patch("/staff/payouts", json=body)).status_code == 403
        open_week = {**body, "week_start": monday(ist_today(now)).isoformat()}
        assert (await staff.patch("/staff/payouts", json=open_week)).json()["error"][
            "code"
        ] == "week_open"
        not_monday = {**body, "week_start": (last_monday + timedelta(days=1)).isoformat()}
        assert (await staff.patch("/staff/payouts", json=not_monday)).status_code == 422
        done = await staff.patch("/staff/payouts", json=body)
        assert done.status_code == 200, done.text
        assert done.json()["owed_paise"] == 2 * 17_337 and done.json()["paid_at"]
        again = await staff.patch("/staff/payouts", json=body)
        assert again.status_code == 409 and again.json()["error"]["code"] == "already_paid"

        week = next(
            w
            for w in (await owner.get("/owner/payouts")).json()
            if w["week_start"] == body["week_start"]
        )
        assert week["status"] == "paid" and week["owed_paise"] == 2 * 17_337
        assert (await demo_staff.get("/staff/payouts")).status_code == 200  # looks, can't pay


async def test_heatmap_matches_the_sales(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Two played shows: A sells first both times, B second, C last once: A > B > C."""
    now = datetime.now(UTC)
    await seed(db_engine, now=now)
    found = await orbit_show(db)
    a, b, c = found.free["classic"][:3]
    for days in (2, 3):
        starts = now - timedelta(days=days)
        show = Show(
            screen_id=found.screen.id, film_id=found.show.film_id, language=found.show.language,
            format=found.show.format, starts_at=starts, ends_at=starts + timedelta(hours=2),
            status=ShowStatus.SCHEDULED,
        )  # fmt: skip
        db.add(show)
        await db.flush()
        db.add(ShowPrice(show_id=show.id, tier_key="classic", price_paise=10_000))
        await sell(db, show.id, [a], 10_000, starts - timedelta(hours=30))
        await sell(db, show.id, [b], 10_000, starts - timedelta(hours=20))
        if days == 2:
            await sell(db, show.id, [c], 10_000, starts - timedelta(hours=1))
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        res = await owner.get(f"/owner/screens/{found.screen.id}/heatmap")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["shows"] >= 2
        heat = {s["seat_id"]: s for s in data["seats"]}
        assert heat[a]["sold"] == 2 and heat[c]["sold"] == 1
        assert heat[a]["heat"] > heat[b]["heat"] > heat[c]["heat"]
        other = await owner.get(f"/owner/screens/{uuid.uuid4()}/heatmap")
        assert other.status_code == 404


async def test_seeded_history_reads_back(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """The demo owner sees reports, a statement and a heatmap from the seed's past alone."""
    now = datetime.now(UTC)
    await seed(db_engine, now=now, past=True)
    async with tab(db_app) as owner:
        await demo(owner, "owner")
        frm = (ist_today(now) - timedelta(days=20)).isoformat()
        report = (await owner.get("/owner/reports", params={"by": "film", "from": frm})).json()
        assert report["tickets"] > 100 and len(report["rows"]) >= 2
        weeks = (await owner.get("/owner/payouts")).json()
        assert any(w["status"] == "paid" for w in weeks) and any(
            w["status"] == "due" for w in weeks
        )
        assert all(w["owed_paise"] == w["sales_paise"] - w["fee_paise"] for w in weeks)
        cinemas = (await owner.get("/owner/cinemas")).json()
        screen = cinemas[0]["screens"][0]["id"]
        heat = (await owner.get(f"/owner/screens/{screen}/heatmap")).json()
        assert heat["shows"] > 5 and heat["seats"]
