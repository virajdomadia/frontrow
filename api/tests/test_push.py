"""v4 M4: server push through Expo's push API, on events (no cron): a booking confirmed, a
waitlist offer, a new cinema for staff to approve. Off unless PUSH_ENABLED; demo accounts are
shared, so their pushes only reach the phone (session) that caused them."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import DeviceToken
from app.seed import seed
from tests.helpers import code_sign_in, open_show, signed_in, tab
from tests.test_waitlist import sell_all_but

pytestmark = [pytest.mark.db, pytest.mark.redis]
STAFF = "ops@frontrow.example"


def push_on(app: FastAPI, *, gone: tuple[str, ...] = ()) -> list[dict]:
    """Turn push on with an in-process Expo; returns the messages it receives."""
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://exp.host/--/api/v2/push/send"
        batch = json.loads(request.content)
        sent.extend(batch)
        data = [
            {"status": "error", "details": {"error": "DeviceNotRegistered"}}
            if m["to"] in gone
            else {"status": "ok", "id": "x"}
            for m in batch
        ]
        return httpx.Response(200, json={"data": data})

    app.state.push_transport = httpx.MockTransport(handler)
    app.state.settings = app.state.settings.model_copy(update={"push_enabled": True})
    return sent


def device(n: int) -> str:
    return f"ExponentPushToken[device-{n}]"


async def test_devices_register_and_forget(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        assert (
            await phone.put("/devices", json={"token": device(1), "platform": "android"})
        ).status_code == 401
        token = (await phone.post("/auth/demo/token", json={"as": "customer"})).json()["token"]
        h = {"authorization": f"Bearer {token}"}
        bad = await phone.put(
            "/devices", json={"token": "not-a-push-token", "platform": "android"}, headers=h
        )
        assert bad.status_code == 422
        for _ in range(2):  # the same phone again: one row
            ok = await phone.put(
                "/devices", json={"token": device(1), "platform": "android"}, headers=h
            )
            assert ok.status_code == 204
        assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 1
        gone = await phone.request("DELETE", "/devices", json={"token": device(1)}, headers=h)
        assert gone.status_code == 204
        assert await db.scalar(select(func.count()).select_from(DeviceToken)) == 0


async def test_a_booking_pushes_only_to_the_phone_that_booked(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Two recruiters use the shared demo customer: only the one who paid hears about it."""
    await seed(db_engine, now=datetime.now(UTC))
    sent = push_on(db_app)
    found = await open_show(db)
    seats = found.all_free[:1]
    async with tab(db_app) as a, tab(db_app) as b:
        ta = (await a.post("/auth/demo/token", json={"as": "customer"})).json()["token"]
        tb = (await b.post("/auth/demo/token", json={"as": "customer"})).json()["token"]
        ha, hb = ({"authorization": f"Bearer {t}"} for t in (ta, tb))
        await a.put("/devices", json={"token": device(1), "platform": "android"}, headers=ha)
        await b.put("/devices", json={"token": device(2), "platform": "android"}, headers=hb)
        a.cookies.clear()
        assert (
            await a.post(f"/shows/{found.show.id}/holds", json={"seat_ids": seats}, headers=ha)
        ).is_success
        body = {"show_id": str(found.show.id), "seat_ids": seats}
        order = (await a.post("/orders", json=body, headers=ha)).json()
        assert (await a.post(f"/orders/{order['id']}/demo-pay", headers=ha)).json()[
            "status"
        ] == "paid"
    assert [m["to"] for m in sent] == [device(1)]
    assert (
        sent[0]["title"].startswith("Booked: ")
        and sent[0]["data"]["path"] == f"/ticket/{order['id']}"
    )


async def test_a_waitlist_offer_pushes_and_a_dead_token_is_dropped(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    sent = push_on(db_app, gone=(device(4),))
    found = await open_show(db)
    show = str(found.show.id)
    last = await sell_all_but(db, found, 1)
    async with signed_in(db_app, "fan") as fan, signed_in(db_app, "wanda") as wanda:
        await wanda.put("/devices", json={"token": device(3), "platform": "android"})
        await wanda.put(
            "/devices", json={"token": device(4), "platform": "ios"}
        )  # uninstalled since
        db_app.state.settings.hold_ttl_seconds = 30  # the fan's hold outlives the join
        await fan.post(f"/shows/{show}/holds", json={"seat_ids": last})
        joined = await wanda.post(f"/shows/{show}/waitlist", json={"seats": 1})
        assert joined.status_code == 201, joined.text
        await fan.request("DELETE", f"/shows/{show}/holds", json={"seat_ids": last})
        await fan.get(f"/shows/{show}/seats")
    offers = [m for m in sent if m["data"]["path"] == f"/book/{show}"]
    assert sorted(m["to"] for m in offers) == [device(3), device(4)]
    assert offers[0]["title"].startswith("Seats came free")
    assert list(await db.scalars(select(DeviceToken.token))) == [device(3)]


async def test_a_new_cinema_alerts_real_staff_only(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    sent = push_on(db_app)
    async with tab(db_app) as staff_phone, tab(db_app) as demo_staff, tab(db_app) as owner:
        await code_sign_in(db_app, staff_phone, STAFF, door="staff", name=None)
        await staff_phone.put("/devices", json={"token": device(5), "platform": "android"})
        t = (await demo_staff.post("/auth/demo/token", json={"as": "staff"})).json()["token"]
        await demo_staff.put(
            "/devices",
            json={"token": device(6), "platform": "android"},
            headers={"authorization": f"Bearer {t}"},
        )
        await code_sign_in(db_app, owner, "newcinema@example.com", name="Ravi")
        made = await owner.post(
            "/owner/business", json={"name": "Lakeview Talkies", "phone": "+91 98450 12345"}
        )
        assert made.status_code == 201, made.text
    assert [(m["to"], m["data"]["path"]) for m in sent] == [(device(5), "/staff/approvals")]
    assert "Lakeview Talkies" in sent[0]["body"]


async def test_push_off_by_default_changes_nothing(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    calls: list[httpx.Request] = []
    db_app.state.push_transport = httpx.MockTransport(
        lambda r: calls.append(r) or httpx.Response(500)
    )
    found = await open_show(db)
    async with signed_in(db_app, "quiet") as c:
        await c.put("/devices", json={"token": device(7), "platform": "android"})
        seat = found.all_free[:1]
        await c.post(f"/shows/{found.show.id}/holds", json={"seat_ids": seat})
        order = (
            await c.post("/orders", json={"show_id": str(found.show.id), "seat_ids": seat})
        ).json()
        assert (await c.post(f"/orders/{order['id']}/demo-pay")).json()["status"] == "paid"
    assert calls == []
