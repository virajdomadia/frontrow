"""A2: the waitlist for sold-out shows. When seats free up, the first in line gets them as an
exclusive hold; they claim it and book, or it lapses and the next person gets it. Offers never
double-hold: two offers never share a seat, one entry is never offered twice, and nobody
browsing can take an offered seat."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.models import EmailOutbox, User, WaitlistEntry
from app.redis import redis_for
from app.seed import seed
from app.services import waitlist
from app.services.schedules import _Batch
from tests.helpers import OpenShow, open_show, signed_in

pytestmark = [pytest.mark.db, pytest.mark.redis]

LAPSE = 6.0  # seconds: the crowd's holds outlive the joins on a slow machine, then lapse


async def lapse(since: float) -> None:
    await asyncio.sleep(max(0.0, LAPSE + 0.3 - (asyncio.get_running_loop().time() - since)))


async def sell_all_but(db: AsyncSession, found: OpenShow, leave: int) -> list[str]:
    """Sell every free seat of the show except `leave` of them; returns those."""
    buyer = User(email=f"crowd-{uuid.uuid4().hex[:6]}@example.com", name="Crowd")
    db.add(buyer)
    await db.flush()
    batch = _Batch(found.show.id)
    keep: list[str] = []
    for tier, seats in found.free.items():
        for seat in seats:
            if len(keep) < leave:
                keep.append(seat)
            else:
                batch.order([seat], tier, 10000, buyer.id, datetime.now(UTC))
    await batch.insert(db)
    await db.commit()
    return keep


async def entries(db: AsyncSession, show_id: uuid.UUID) -> list[WaitlistEntry]:
    return list(
        await db.scalars(
            select(WaitlistEntry)
            .where(WaitlistEntry.show_id == show_id)
            .order_by(WaitlistEntry.created_at)
            .execution_options(populate_existing=True)
        )
    )


async def test_lapse_offer_claim(db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI) -> None:
    """A hold lapses → the first in line is offered those seats → claims → books them."""
    await seed(db_engine, now=datetime.now(UTC))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 2)
    async with (
        signed_in(db_app, "fan") as fan,
        signed_in(db_app, "wanda") as wanda,
        signed_in(db_app, "walt") as walt,
    ):
        # Seats free: no waitlist yet, book them instead.
        early = await wanda.post(f"/shows/{show}/waitlist", json={"seats": 2})
        assert early.status_code == 409 and early.json()["error"]["code"] == "seats_available"
        db_app.state.settings.hold_ttl_seconds = int(LAPSE)
        held_at = asyncio.get_running_loop().time()
        assert (await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})).status_code == 200

        state = (await wanda.get(f"/shows/{show}/waitlist")).json()
        assert state["can_join"] is True and state["mine"] is None
        joined = await wanda.post(f"/shows/{show}/waitlist", json={"seats": 2})
        assert joined.status_code == 201, joined.text
        assert joined.json()["status"] == "waiting" and joined.json()["position"] == 1
        again = await wanda.post(f"/shows/{show}/waitlist", json={"seats": 2})  # double tap
        assert again.json()["id"] == joined.json()["id"]
        second = (await walt.post(f"/shows/{show}/waitlist", json={"seats": 1})).json()
        assert second["position"] == 2

        db_app.state.settings.hold_ttl_seconds = 60  # the offer outlives the test's steps
        await lapse(held_at)  # the fan's hold lapses
        mine = (await wanda.get("/my/waitlist")).json()  # a read makes the offer
        assert [m["status"] for m in mine] == ["offered"]
        assert len(mine[0]["offered_seats"]) == 2 and mine[0]["offered_until"]
        assert (await walt.get(f"/shows/{show}/waitlist")).json()["mine"]["status"] == "waiting"

        # Exclusive: the fan can't take them back, and Walt isn't offered them too.
        taken = await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        assert taken.status_code == 409
        mail = await db.scalar(select(EmailOutbox).where(EmailOutbox.kind == "waitlist_offer"))
        assert mail is not None and mail.to_email == "wanda@example.com"

        claimed = await wanda.post(f"/waitlist/{mine[0]['id']}/claim")
        assert claimed.status_code == 200, claimed.text
        assert sorted(claimed.json()["seat_ids"]) == sorted(last)
        seats = (await wanda.get(f"/shows/{show}/seats")).json()
        assert sorted(seats["mine"]) == sorted(last)
        # Holding seats: book them, don't queue again.
        assert (await wanda.get(f"/shows/{show}/waitlist")).json()["can_join"] is False
        requeue = await wanda.post(f"/shows/{show}/waitlist", json={"seats": 2})
        assert requeue.status_code == 409
        order = await wanda.post("/orders", json={"show_id": show, "seat_ids": last})
        assert order.status_code == 201, order.text
        paid = await wanda.post(f"/orders/{order.json()['id']}/demo-pay")
        assert paid.json()["status"] == "paid"
        assert (await wanda.post(f"/waitlist/{mine[0]['id']}/claim")).status_code == 410
        assert (await wanda.get("/my/waitlist")).json() == []


async def test_unclaimed_offer_goes_to_the_next(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    async with (
        signed_in(db_app, "fan") as fan,
        signed_in(db_app, "wanda") as wanda,
        signed_in(db_app, "walt") as walt,
    ):
        db_app.state.settings.hold_ttl_seconds = int(LAPSE)
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        first = (await wanda.post(f"/shows/{show}/waitlist", json={"seats": 1})).json()
        assert (await walt.post(f"/shows/{show}/waitlist", json={"seats": 1})).status_code == 201
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})  # released
        await fan.get(f"/shows/{show}/seats")  # (or lapsed already, on a slow machine: a read)
        assert [e.status for e in await entries(db, found.show.id)] == ["offered", "waiting"]
        await wanda.get("/my/waitlist")  # she sees it: her minutes start now
        offered_at = asyncio.get_running_loop().time()

        await lapse(offered_at)  # Wanda lets the offer lapse
        nxt = (await walt.get("/my/waitlist")).json()
        assert [e["status"] for e in nxt] == ["offered"]
        assert [e.status for e in await entries(db, found.show.id)] == ["lapsed", "offered"]
        late = await wanda.post(f"/waitlist/{first['id']}/claim")
        assert late.status_code == 410 and late.json()["error"]["code"] == "offer_lapsed"


async def test_offers_never_double_hold(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Four seats free up at once with three people in line for two each, and five requests
    race to make the offers: two offers, no seat in both, the third still waiting."""
    await seed(db_engine, now=datetime.now(UTC))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 4)
    db_app.state.settings.hold_ttl_seconds = 60
    async with signed_in(db_app, "fan") as fan:
        assert (await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})).status_code == 200
        for who in ("ann", "bob", "cat"):
            async with signed_in(db_app, who) as c:
                res = await c.post(f"/shows/{show}/waitlist", json={"seats": 2})
                assert res.status_code == 201, res.text
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})

    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def race() -> None:
        async with factory() as s:
            await waitlist.nudge(db_app, s, redis_for(db_app), found.show.id, now=datetime.now(UTC))

    await asyncio.gather(*(race() for _ in range(5)))
    rows = await entries(db, found.show.id)
    assert [e.status for e in rows] == ["offered", "offered", "waiting"]
    a, b = (set(e.offered_seats or []) for e in rows[:2])
    assert len(a) == len(b) == 2 and not a & b and a | b == set(last)


async def test_leaving_passes_the_offer_on(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    async with (
        signed_in(db_app, "fan") as fan,
        signed_in(db_app, "wanda") as wanda,
        signed_in(db_app, "walt") as walt,
    ):
        db_app.state.settings.hold_ttl_seconds = 60
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        first = (await wanda.post(f"/shows/{show}/waitlist", json={"seats": 1})).json()
        await walt.post(f"/shows/{show}/waitlist", json={"seats": 1})
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})
        assert (await walt.delete(f"/waitlist/{first['id']}")).status_code == 404  # not his
        assert (await wanda.delete(f"/waitlist/{first['id']}")).status_code == 204
        assert [e["status"] for e in (await walt.get("/my/waitlist")).json()] == ["offered"]


async def test_the_demo_customer_has_an_offer_to_claim(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """The recruiter path: sign in as the demo customer → an offer on a sold-out show, first in
    line, with seeded bookers behind; signing in again doesn't make a second offer."""
    await seed(db_engine, now=datetime.now(UTC))
    db_app.state.settings.hold_ttl_seconds = 60
    async with signed_in(db_app) as demo:
        mine = (await demo.get("/my/waitlist")).json()
        assert [m["status"] for m in mine] == ["offered"] and len(mine[0]["offered_seats"]) == 2
        show = mine[0]["show"]["id"]
        state = (await demo.get(f"/shows/{show}/waitlist")).json()
        assert state["can_join"] is True and state["waiting"] == 3
        assert state["mine"]["id"] == mine[0]["id"]
    async with signed_in(db_app) as again:
        assert [m["id"] for m in (await again.get("/my/waitlist")).json()] == [mine[0]["id"]]
        claimed = await again.post(f"/waitlist/{mine[0]['id']}/claim")
        assert claimed.status_code == 200, claimed.text
