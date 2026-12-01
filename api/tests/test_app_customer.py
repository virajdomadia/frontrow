"""v4 M2: a customer books in the phone app with a bearer token only (no cookies): hold seats,
order, pay (demo gateway and Razorpay test mode), and the ticket scans at the door."""

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.seed import seed
from tests.helpers import orbit_owner, tab
from tests.test_boxoffice import orbit_show
from tests.test_orders import KEY_SECRET, hmac_hex, use_razorpay

pytestmark = [pytest.mark.db, pytest.mark.redis]


async def phone_call(phone: AsyncClient, token: str, method: str, url: str, **kw):  # type: ignore[no-untyped-def]
    phone.cookies.clear()  # a phone sends its bearer token, never a cookie
    res = await phone.request(method, url, headers={"authorization": f"Bearer {token}"}, **kw)
    assert "fr_sid" not in res.headers.get("set-cookie", ""), "holds must key on the token"
    return res


async def test_demo_customer_books_on_the_phone_and_the_ticket_scans(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    seats = found.free["classic"][:2]
    async with tab(db_app) as phone, tab(db_app) as door:
        made = await phone.post("/auth/demo/token", json={"as": "customer"})
        assert made.status_code == 201, made.text
        token = made.json()["token"]
        mine = (await phone_call(phone, token, "GET", "/my/tickets")).json()
        assert mine["upcoming"], "the demo customer always has an upcoming booking"

        url = f"/shows/{found.show.id}/holds"
        held = await phone_call(phone, token, "POST", url, json={"seat_ids": seats})
        assert held.status_code == 200, held.text
        state = (await phone_call(phone, token, "GET", f"/shows/{found.show.id}/seats")).json()
        assert sorted(state["mine"]) == sorted(seats)  # the same holder on the next request
        body = {"show_id": str(found.show.id), "seat_ids": seats}
        order = await phone_call(phone, token, "POST", "/orders", json=body)
        assert order.status_code == 201, order.text
        oid = order.json()["id"]
        paid = await phone_call(phone, token, "POST", f"/orders/{oid}/demo-pay")
        assert paid.json()["status"] == "paid"
        bundle = (await phone_call(phone, token, "GET", f"/tickets/{oid}")).json()
        qr = bundle["tickets"][0]["qr_token"]

        await orbit_owner(db_app, door, db)
        scan = await door.post("/checkin", json={"token": qr, "show_id": str(found.show.id)})
        assert scan.json()["result"] == "valid"


async def test_razorpay_test_payment_from_the_phone(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    use_razorpay(db_app)
    found = await orbit_show(db)
    seat = found.free["classic"][:1]
    async with tab(db_app) as phone:
        token = (await phone.post("/auth/demo/token", json={"as": "customer"})).json()["token"]
        url = f"/shows/{found.show.id}/holds"
        assert (await phone_call(phone, token, "POST", url, json={"seat_ids": seat})).is_success
        body = {"show_id": str(found.show.id), "seat_ids": seat}
        order = (await phone_call(phone, token, "POST", "/orders", json=body)).json()
        assert order["gateway"] == "razorpay" and order["key_id"] == "rzp_test_frontrow"
        sig = hmac_hex(KEY_SECRET, f"{order['razorpay_order_id']}|pay_app".encode())
        pay = {"razorpay_payment_id": "pay_app", "razorpay_signature": sig}
        ok = await phone_call(phone, token, "POST", f"/orders/{order['id']}/verify", json=pay)
        assert ok.json()["status"] == "paid"


async def test_a_new_customer_signs_up_in_the_app(db_engine: AsyncEngine, db_app: FastAPI) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        email = "new.customer@example.com"
        assert (await phone.post("/auth/code", json={"email": email})).status_code == 204
        code = db_app.state.mailer.code_for(email)
        nameless = await phone.post("/auth/token", json={"email": email, "code": code})
        assert nameless.status_code == 422 and nameless.json()["error"]["code"] == "name_required"
        made = await phone.post("/auth/token", json={"email": email, "code": code, "name": "Meera"})
        assert made.status_code == 201, made.text
        assert made.json()["me"]["name"] == "Meera" and made.json()["me"]["businesses"] == []
