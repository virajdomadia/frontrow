"""Regressions from the v4 code and security review (reviews/2026-11-30-v4)."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Business, Cinema, DeviceToken, Screen, Session, Show, Ticket, User
from app.models.enums import BusinessStatus
from app.seed import seed
from app.services import demo_door
from tests.helpers import code_sign_in, open_show, tab
from tests.test_demo_door import demo_owner, real_ticket
from tests.test_orders import hold_and_order, use_razorpay

pytestmark = [pytest.mark.db, pytest.mark.redis]
STAFF = "ops@frontrow.example"


def scan(ticket_id: str, show_id: str, at: datetime) -> dict:
    return {
        "client_scan_id": str(uuid.uuid4()),
        "show_id": show_id,
        "ticket_id": ticket_id,
        "scanned_at": at.isoformat(),
    }


async def shows_of(db: AsyncSession, business_id: uuid.UUID) -> int | None:
    return await db.scalar(
        select(func.count())
        .select_from(Show)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .where(Cinema.business_id == business_id)
    )


async def test_h1_a_squatted_demo_door_slug_changes_nothing(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Nobody can register the sandbox's slug, and a business that already has it (registered
    before the slug was reserved) is never taken over: its shows stay, the demo door still works."""
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as squatter, tab(db_app) as phone:
        await code_sign_in(
            db_app, squatter, "squat@evil.example", door="business",
            business={"name": "Frontrow Demo Door", "phone": "+91 98765 43210"},
        )  # fmt: skip
        mine = (await squatter.get("/owner/business")).json()
        assert mine["slug"] != "frontrow-demo-door"

        # an older squatter with screens and shows already holds the slug
        old = await db.scalar(
            select(Business).where(
                Business.slug != "orbit-cinemas", Business.status == BusinessStatus.VERIFIED
            )
        )
        assert old is not None
        old_id = old.id
        await db.execute(
            update(Business).where(Business.id == old_id).values(slug="frontrow-demo-door")
        )
        await db.commit()
        before = await shows_of(db, old_id)
        assert before is not None and before > 0

        h = await demo_owner(phone)
        door = await phone.post("/demo/door", headers=h)
        assert door.status_code == 200, door.text
        db.expire_all()
        assert await shows_of(db, old_id) == before
        sandbox = await db.get(Business, demo_door.SANDBOX_ID)
        assert sandbox is not None and sandbox.status == BusinessStatus.REJECTED
        show = await db.get(Show, uuid.UUID(door.json()["show"]["id"]))
        assert show is not None
        screen = await db.get(Screen, show.screen_id)
        assert screen is not None
        cinema = await db.get(Cinema, screen.cinema_id)
        assert cinema is not None and cinema.business_id == demo_door.SANDBOX_ID

        # the demo owner gets nothing of the squatter's
        theirs = await db.scalar(
            select(Show.id)
            .join(Screen, Screen.id == Show.screen_id)
            .join(Cinema, Cinema.id == Screen.cinema_id)
            .where(Cinema.business_id == old_id)
        )
        listed = await phone.get(f"/owner/shows/{theirs}/scan-list", headers=h)
        assert listed.status_code == 404


async def test_l4_two_first_visits_at_once_share_one_sandbox(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as a, tab(db_app) as b:
        ha, hb = await demo_owner(a), await demo_owner(b)
        one, two = await asyncio.gather(
            a.post("/demo/door", headers=ha), b.post("/demo/door", headers=hb)
        )
        assert one.status_code == two.status_code == 200, (one.text, two.text)
        assert one.json()["show"]["id"] == two.json()["show"]["id"]
        assert await shows_of(db, demo_door.SANDBOX_ID) == 1


@pytest.mark.parametrize("expo", ["down", "timeout"])
async def test_h2_a_push_failure_never_breaks_the_sale(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI, expo: str
) -> None:
    """Expo failing still leaves a paid order with its ticket and email, and a registered
    business still answers 201."""

    def handler(request: httpx.Request) -> httpx.Response:
        if expo == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(503, text="down")

    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    db_app.state.push_transport = httpx.MockTransport(handler)
    db_app.state.settings = db_app.state.settings.model_copy(update={"push_enabled": True})
    found = await open_show(db)
    async with tab(db_app) as c, tab(db_app) as staff, tab(db_app) as owner:
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        token = {"token": "ExponentPushToken[staff]", "platform": "android"}
        assert (await staff.put("/devices", json=token)).status_code == 204
        await code_sign_in(db_app, c, "buyer@x.example", name="Buyer")
        token = {"token": "ExponentPushToken[buyer]", "platform": "android"}
        assert (await c.put("/devices", json=token)).status_code == 204
        order = await hold_and_order(c, found.show, found.all_free[:1])
        paid = await c.post(f"/orders/{order['id']}/demo-pay")
        assert paid.status_code == 200, paid.text
        assert paid.json()["status"] == "paid"
        assert any(m.to == "buyer@x.example" for m in db_app.state.mailer.sent[-3:])
        tickets = await c.get(f"/tickets/{order['id']}")
        assert tickets.status_code == 200 and tickets.json()["tickets"]

        await code_sign_in(db_app, owner, "new-owner@x.example", name="New Owner")
        made = await owner.post(
            "/owner/business", json={"name": "Late Show", "phone": "9845012345"}
        )
        assert made.status_code == 201, made.text


async def test_m1_a_foreign_scan_is_rejected_alone(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """A queued scan for a show this account doesn't own (an old demo show, a previous user's
    show) is rejected by itself; the rest of the batch syncs."""
    await seed(db_engine, now=datetime.now(UTC))
    real_show, _, real_tid = await real_ticket(db_app, db)
    async with tab(db_app) as phone:
        h = await demo_owner(phone)
        show = (await phone.post("/demo/door", headers=h)).json()["show"]["id"]
        tid = await db.scalar(select(Ticket.id).where(Ticket.show_id == uuid.UUID(show)))
        now = datetime.now(UTC)
        stale, good = scan(real_tid, real_show, now), scan(str(tid), show, now)
        res = await phone.post(
            "/checkins/sync", json={"device": "p", "scans": [stale, good]}, headers=h
        )
        assert res.status_code == 200, res.text
        assert [r["status"] for r in res.json()["results"]] == ["rejected", "confirmed"]
        assert [s["show_id"] for s in res.json()["shows"]] == [show]
        real = await db.get(Ticket, uuid.UUID(real_tid))
        assert real is not None and real.checked_in_at is None


async def test_l5_a_phone_clock_in_the_past_cant_backdate_admission(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        h = await demo_owner(phone)
        show_id = (await phone.post("/demo/door", headers=h)).json()["show"]["id"]
        tid = await db.scalar(select(Ticket.id).where(Ticket.show_id == uuid.UUID(show_id)))
        long_ago = datetime(1970, 1, 2, tzinfo=UTC)
        res = await phone.post(
            "/checkins/sync",
            json={"device": "p", "scans": [scan(str(tid), show_id, long_ago)]},
            headers=h,
        )
        assert res.json()["results"][0]["status"] == "confirmed"
        stamped = await db.scalar(select(Ticket.checked_in_at).where(Ticket.id == tid))
        assert stamped is not None and stamped >= datetime.now(UTC) - timedelta(
            days=1, minutes=5
        )  # not 1970


async def test_l2_l3_a_push_token_stays_with_its_live_session(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Another account can't take a phone's token while its session lives; signing out
    (revoking the session) stops pushes to that phone even if the app couldn't say so."""
    await seed(db_engine, now=datetime.now(UTC))
    tok = {"token": "ExponentPushToken[victimVictim123]", "platform": "android"}

    async def owner_of() -> str | None:
        db.expire_all()
        row = await db.scalar(select(DeviceToken).where(DeviceToken.token == tok["token"]))
        user = await db.get(User, row.user_id) if row else None
        return user.email if user else None

    async with tab(db_app) as a, tab(db_app) as b:
        bearer = (await a.post("/auth/demo/token", json={"as": "customer"})).json()["token"]
        ha = {"authorization": f"Bearer {bearer}"}
        await code_sign_in(db_app, b, "attacker@x.example")
        assert (await a.put("/devices", json=tok, headers=ha)).status_code == 204
        assert (await b.put("/devices", json=tok)).status_code == 204
        assert await owner_of() == "customer@frontrow.demo"

        # the app signs out but its DELETE /devices never arrived: revoking still drops it
        assert (await a.delete("/auth/token", headers=ha)).status_code == 204
        assert await owner_of() is None
        assert (await b.put("/devices", json=tok)).status_code == 204
        assert await owner_of() == "attacker@x.example"


async def test_l6_demo_app_sessions_last_a_day(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as c:
        res = (await c.post("/auth/demo/token", json={"as": "owner"})).json()
        expires = datetime.fromisoformat(res["expires_at"])
        assert expires <= datetime.now(UTC) + timedelta(days=1, minutes=1)
    assert await db.scalar(select(func.count()).select_from(Session)) == 1


async def test_m2_app_pay_details_come_from_the_server(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """`/app-pay` gets the Razorpay key, order and amount from the api, by a signed token the
    order's owner got; nothing about the payment comes from the link."""
    await seed(db_engine, now=datetime.now(UTC))
    use_razorpay(db_app)
    found = await open_show(db)
    async with tab(db_app) as c, tab(db_app) as anon:
        await code_sign_in(db_app, c, "buyer@x.example", name="Buyer")
        order = await hold_and_order(c, found.show, found.all_free[:1])
        token = order["app_pay_token"]
        assert token
        res = await anon.get(f"/orders/{order['id']}/app-pay", params={"token": token})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["key_id"] == "rzp_test_frontrow"
        assert body["razorpay_order_id"] == order["razorpay_order_id"]
        assert body["amount_paise"] == order["total_paise"]
        assert body["film"] == order["show"]["film"]["title"]

        other = str(uuid.uuid4())
        for bad in (
            anon.get(f"/orders/{order['id']}/app-pay", params={"token": token + "x"}),
            anon.get(f"/orders/{other}/app-pay", params={"token": token}),
            anon.get(f"/orders/{order['id']}/app-pay"),
        ):
            assert (await bad).status_code in (404, 422)
