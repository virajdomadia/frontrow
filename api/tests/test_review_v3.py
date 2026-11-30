"""The v3 review's findings (29 Nov), each pinned: the seed never pays real businesses' weeks,
waitlist offers start when seen and survive a lapse for the next demo visitor, a cancelled show
closes its line, the demo customer and demo staff stay behind the demo wall, refunds after a
paid week are clawed back to the paisa, and the counter and reports refuse what they should."""

import asyncio
import uuid
from datetime import UTC, datetime, time, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import (
    Business,
    Cinema,
    EmailOutbox,
    Order,
    Payout,
    Review,
    Screen,
    Seat,
    Show,
    User,
)
from app.models.enums import OrderStatus, ShowStatus
from app.redis import redis_for
from app.seed import seed
from app.services import holds, shows
from app.services.money import monday
from app.services.schedules import _Batch, at_ist, ist_today
from tests.helpers import code_sign_in, demo, open_show, orbit_owner, signed_in, tab
from tests.test_boxoffice import orbit_show
from tests.test_money import STAFF, orbit, sell
from tests.test_waitlist import entries, sell_all_but

pytestmark = [pytest.mark.db, pytest.mark.redis]


def at(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


# --- H1: the seed and real businesses -------------------------------------------------------------


async def test_reseed_never_marks_a_real_business_paid(
    db_engine: AsyncEngine, db: AsyncSession
) -> None:
    now = datetime.now(UTC)
    await seed(db_engine, now=now, past=True)
    orbit_row = await orbit(db)
    real = Business(name="Real Talkies", slug="real-talkies", status=orbit_row.status, phone="9")
    db.add(real)
    await db.flush()
    cinema = Cinema(
        business_id=real.id, name="Real Talkies", area="Andheri", address="x", facilities=[]
    )
    db.add(cinema)
    await db.flush()
    src = await db.scalar(select(Show).limit(1))
    assert src is not None
    tpl = await db.get(Screen, src.screen_id)
    assert tpl is not None
    screen = Screen(
        cinema_id=cinema.id, name="Screen 1", template=tpl.template, knobs=tpl.knobs,
        layout=tpl.layout, tiers=tpl.tiers, formats=tpl.formats, seat_count=tpl.seat_count,
    )  # fmt: skip
    db.add(screen)
    await db.flush()
    seat = await db.scalar(select(Seat).where(Seat.screen_id == src.screen_id).limit(1))
    assert seat is not None
    starts = at_ist(monday(ist_today(now)) - timedelta(weeks=2) + timedelta(days=3), time(19))
    show = Show(
        screen_id=screen.id, film_id=src.film_id, language=src.language, format=src.format,
        starts_at=starts, ends_at=starts + timedelta(hours=2), status=ShowStatus.SCHEDULED,
    )  # fmt: skip
    db.add(show)
    buyer = User(email="realbuyer@example.com", name="Real")
    db.add(buyer)
    await db.flush()
    batch = _Batch(show.id, "real")
    batch.order([str(seat.id)], seat.tier_key, 25_000, buyer.id, starts - timedelta(hours=3))
    await batch.insert(db)
    await db.commit()

    await seed(db_engine, now=now, past=True)  # the hand-run workflow, again
    paid = await db.scalar(
        select(func.count()).select_from(Payout).where(Payout.business_id == real.id)
    )
    assert paid == 0
    assert (await db.scalar(select(func.count()).select_from(Payout)) or 0) > 0  # demo weeks are


# --- H2 / M4: offers start when seen; the next demo visitor gets one -----------------------------


async def test_offer_clock_starts_when_the_customer_sees_it(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    settings = db_app.state.settings
    settings.hold_ttl_seconds, settings.offer_wait_seconds = 60, 60
    async with signed_in(db_app, "fan") as fan, signed_in(db_app, "wanda") as wanda:
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        await wanda.post(f"/shows/{show}/waitlist", json={"seats": 1})
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})
        assert [e.status for e in await entries(db, found.show.id)] == ["offered"]
        settings.hold_ttl_seconds = 2  # "10 minutes", from when she looks
        await asyncio.sleep(2.5)  # past the 10 minutes (2 s here): Wanda hasn't looked yet
        seats = (await fan.get(f"/shows/{show}/seats")).json()
        assert [h["seat_id"] for h in seats["held"]] == last  # still hers, not free for the fan
        assert [e.status for e in await entries(db, found.show.id)] == ["offered"]

        mine = (await wanda.get("/my/waitlist")).json()
        assert [m["status"] for m in mine] == ["offered"]
        assert mine[0]["offered_seat_ids"] == last  # the seat map paints them "yours"
        left = (at(mine[0]["offered_until"]) - datetime.now(UTC)).total_seconds()
        assert 0 < left <= 2.5  # her clock started now
        await asyncio.sleep(2.5)
        await fan.get(f"/shows/{show}/seats")
        assert [e.status for e in await entries(db, found.show.id)] == ["lapsed"]


async def test_next_demo_visitor_gets_an_offer_after_one_lapsed(
    db_engine: AsyncEngine, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    db_app.state.settings.hold_ttl_seconds = 2
    async with signed_in(db_app) as first:
        seen = (await first.get("/my/waitlist")).json()  # sees it, never claims
        assert [m["status"] for m in seen] == ["offered"]
    await asyncio.sleep(2.5)
    db_app.state.settings.hold_ttl_seconds = 60
    async with signed_in(db_app) as second:
        mine = (await second.get("/my/waitlist")).json()
        assert [m["status"] for m in mine] == ["offered"] and len(mine[0]["offered_seats"]) == 2
        assert mine[0]["id"] != seen[0]["id"]
        assert at(mine[0]["offered_until"]) > datetime.now(UTC)


@pytest.mark.redis
async def test_the_stream_hands_a_lapsed_hold_to_the_line(app: FastAPI) -> None:
    """A map open on the stream wakes for a deadline and lets the line in before it re-reads,
    so a seat the line is about to take never shows as free."""
    from tests.test_live import next_event

    redis = redis_for(app)
    assert redis is not None
    show, seat = uuid.uuid4(), str(uuid.uuid4())

    async def reload() -> tuple[list[str], list[str]]:
        return [], []

    async def line() -> None:  # what `waitlist.nudge` does: the first in line holds it
        await holds.acquire(redis, show, "wl:next", [seat], ttl_seconds=60, now=datetime.now(UTC))

    await holds.acquire(redis, show, "a", [seat], ttl_seconds=1, now=datetime.now(UTC))
    events = shows.live_seats(redis, show, "b", reload, seconds=5, on_lapse=line)
    _, first = await next_event(events)
    assert [h["seat_id"] for h in first["held"]] == [seat]
    _, after = await asyncio.wait_for(next_event(events), 3.0)
    assert [h["seat_id"] for h in after["held"]] == [seat]  # the line's now, never free
    await events.aclose()  # type: ignore[attr-defined]


# --- M1: a cancelled show closes its line ---------------------------------------------------------


async def test_cancelling_a_show_closes_its_waitlist(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    db_app.state.settings.hold_ttl_seconds = 60
    async with (
        signed_in(db_app, "fan") as fan,
        signed_in(db_app, "wanda") as wanda,
        signed_in(db_app, "walt") as walt,
    ):
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        first = (await wanda.post(f"/shows/{show}/waitlist", json={"seats": 1})).json()
        await walt.post(f"/shows/{show}/waitlist", json={"seats": 1})
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})
        assert [m["status"] for m in (await wanda.get("/my/waitlist")).json()] == ["offered"]
        async with tab(db_app) as owner:
            await orbit_owner(db_app, owner, db)
            res = await owner.post(f"/owner/shows/{show}/cancel", json={"reason": "Projector"})
            assert res.status_code == 200, res.text
        for who in (wanda, walt):  # told in the app, not left "in line"
            assert [m["status"] for m in (await who.get("/my/waitlist")).json()] == ["cancelled"]
        claim = await wanda.post(f"/waitlist/{first['id']}/claim")
        assert claim.status_code == 410
        live = await holds.snapshot(redis_for(db_app), found.show.id, None, now=datetime.now(UTC))
        assert live.others == []
        mailed = set(
            await db.scalars(
                select(EmailOutbox.to_email).where(EmailOutbox.kind == "waitlist_cancelled")
            )
        )
        assert mailed == {"wanda@example.com", "walt@example.com"}


# --- M2 / M3: the demo wall -----------------------------------------------------------------------


async def test_the_demo_customer_only_queues_for_the_demo_show(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    db_app.state.settings.hold_ttl_seconds = 60
    async with signed_in(db_app, "fan") as fan, signed_in(db_app) as demo_customer:
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        res = await demo_customer.post(f"/shows/{show}/waitlist", json={"seats": 1})
        assert res.status_code == 403 and res.json()["error"]["code"] == "demo_waitlist"
        own = (await demo_customer.get("/my/waitlist")).json()[0]["show"]["id"]
        again = await demo_customer.post(f"/shows/{own}/waitlist", json={"seats": 2})
        assert again.status_code == 201  # its own place, as before
    assert [e.status for e in await entries(db, found.show.id)] == []


async def test_demo_staff_never_read_removed_reviews(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), past=True)
    review = await db.scalar(select(Review).order_by(Review.created_at.desc()).limit(1))
    assert review is not None
    review.removed_at, review.removed_reason = datetime.now(UTC), "Posted a phone number"
    review.body = "call me on 98xxxxxx12"
    await db.commit()
    async with tab(db_app) as ds:
        await demo(ds, "staff")
        removed = (await ds.get("/staff/reviews", params={"status": "removed"})).json()
        assert [r["id"] for r in removed] == [str(review.id)]
        assert removed[0]["body"] is None and removed[0]["removed_reason"] is None


async def test_staff_reviews_page_and_search_the_author(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff="mod@frontrow.example", past=True)
    async with tab(db_app) as staff:
        await code_sign_in(db_app, staff, "mod@frontrow.example", door="staff", name=None)
        first = (await staff.get("/staff/reviews")).json()
        older = (await staff.get("/staff/reviews", params={"offset": 20})).json()
        assert (
            len(first) == 20 and older and not {r["id"] for r in first} & {r["id"] for r in older}
        )
        name = first[0]["author"].split()[0]
        found = (await staff.get("/staff/reviews", params={"q": name})).json()
        assert found and all(name.lower() in r["author"].lower() for r in found if not (
            r["body"] and name.lower() in r["body"].lower()
        ))  # fmt: skip


# --- A4: a refund after a paid week comes off the next statement ---------------------------------


async def test_refund_after_payout_is_clawed_back_to_the_paisa(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Week 1 sells ₹173.37 (+ fee) and is paid. Its order is refunded in week 2, which sells
    nothing: week 2 is short by ₹173.37 and carries it to week 3, which sells ₹300. Week 3
    pays ₹126.63; paid in all ₹300.00, exactly what the cinema kept."""
    now = datetime.now(UTC)
    await seed(db_engine, now=now, staff=STAFF)
    found = await orbit_show(db)
    free = found.free["classic"]
    # Two weeks back: the seed's own sales go up to 2.5 days back, into last week on Mon-Wed.
    w3 = monday(ist_today(now)) - timedelta(weeks=2)
    w2, w1 = w3 - timedelta(weeks=1), w3 - timedelta(weeks=2)
    first = await sell(
        db, found.show.id, free[:1], 17_337, at_ist(w1 + timedelta(days=2), time(19))
    )
    business = await orbit(db)
    async with tab(db_app) as owner, tab(db_app) as staff:
        await orbit_owner(db_app, owner, db)
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)

        async def week(w: object) -> dict:
            weeks = (await owner.get("/owner/payouts")).json()
            return next(x for x in weeks if x["week_start"] == str(w))

        def pay(w: object):  # type: ignore[no-untyped-def]
            body = {"business_id": str(business.id), "week_start": str(w)}
            return staff.patch("/staff/payouts", json=body)

        assert (await pay(w1)).json()["owed_paise"] == 17_337
        await db.execute(  # paid at the start of week 2, so the refund below comes after it
            update(Payout)
            .where(Payout.business_id == business.id)
            .values(paid_at=at_ist(w2, time(10)))
        )
        await db.execute(
            update(Order)
            .where(Order.id == first)
            .values(status=OrderStatus.REFUNDED, refunded_at=at_ist(w2 + timedelta(days=1), time(12)))
        )  # fmt: skip
        await db.commit()
        await sell(db, found.show.id, free[1:2], 30_000, at_ist(w3 + timedelta(days=2), time(19)))

        paid = await week(w1)  # frozen, and its counts still match its money
        assert (paid["status"], paid["owed_paise"], paid["orders"]) == ("paid", 17_337, 1)
        short = await week(w2)
        assert short["status"] == "carried" and short["owed_paise"] == -17_337
        assert [(x["label"], x["paise"]) for x in short["lines"]] == [
            (f"Refund after payout, week of {w1.day} {w1:%b}", -17_337)
        ]
        due = await week(w3)
        assert due["status"] == "due" and due["clawback_paise"] == 17_337
        assert due["sales_paise"] - due["fee_paise"] - due["clawback_paise"] == due["owed_paise"]
        assert due["owed_paise"] == 30_000 - 17_337
        assert [x["paise"] for x in due["lines"]] == [-17_337]
        assert "Carried over" in due["lines"][0]["label"]

        ledger = (await staff.get("/staff/payouts")).json()
        rows = {r["week_start"]: r for r in ledger["rows"] if r["business_id"] == str(business.id)}
        assert str(w2) not in rows and rows[str(w3)]["owed_paise"] == 12_663
        assert (await pay(w2)).json()["error"]["code"] == "nothing_owed"
        done = await pay(w3)
        assert done.status_code == 200 and done.json()["owed_paise"] == 12_663
        frozen = await db.scalar(
            select(Payout).where(Payout.business_id == business.id, Payout.week_start == w3)
        )
        assert frozen is not None and frozen.clawback_paise == 17_337
        total = await db.scalar(
            select(func.sum(Payout.owed_paise)).where(Payout.business_id == business.id)
        )
        assert total == 30_000  # the ledger balances: paid out what the cinema kept
        assert (await week(w3))["status"] == "paid"


async def test_a_refund_records_when(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    found = await orbit_show(db)
    async with signed_in(db_app, "fan") as fan, tab(db_app) as owner:
        seat = found.all_free[:1]
        await fan.post(f"/shows/{found.show.id}/holds", json={"seat_ids": seat})
        order = (
            await fan.post("/orders", json={"show_id": str(found.show.id), "seat_ids": seat})
        ).json()
        await fan.post(f"/orders/{order['id']}/demo-pay")
        await orbit_owner(db_app, owner, db)
        res = await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": "Rain"})
        assert res.status_code == 200
    row = await db.get(Order, uuid.UUID(order["id"]))
    assert row is not None
    await db.refresh(row)
    assert row.status == OrderStatus.REFUNDED and row.refunded_at is not None


# --- L1 / L2 / L3: the counter and the reports ----------------------------------------------------


async def test_counter_sells_only_for_a_verified_business_and_replays(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    url = f"/owner/shows/{found.show.id}/counter-orders"
    body = {"seat_ids": found.all_free[:1], "idempotency_key": uuid.uuid4().hex}
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        sold = await owner.post(url, json=body)
        assert sold.status_code == 201, sold.text
        for status, code in (
            ("suspended", "business_suspended"),
            ("rejected", "business_not_verified"),
            ("pending", "business_not_verified"),
        ):
            await db.execute(
                update(Business).where(Business.slug == "orbit-cinemas").values(status=status)
            )
            await db.commit()
            replay = await owner.post(url, json=body)  # the till retries a sale that went through
            assert replay.status_code == 201
            assert replay.json()["order"]["id"] == sold.json()["order"]["id"]
            fresh = {"seat_ids": found.all_free[1:2], "idempotency_key": uuid.uuid4().hex}
            res = await owner.post(url, json=fresh)
            assert res.status_code == 403 and res.json()["error"]["code"] == code


async def test_reports_refuse_dates_out_of_range(db_engine: AsyncEngine, db_app: FastAPI) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as owner:
        await demo(owner, "owner")
        for params, field in (
            ({"from": "0001-01-01", "to": "0001-01-02"}, "from"),
            ({"from": "9999-12-30", "to": "9999-12-31"}, "to"),
            ({"from": "2026-11-20", "to": "2026-11-10"}, "to"),
        ):
            r = await owner.get("/owner/reports", params=params)
            assert r.status_code == 422, (params, r.text)
            assert field in r.json()["error"]["details"]["fields"]
