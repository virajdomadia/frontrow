"""L7: staff customer support. Find a booking by ID, short booking ID or email; see seats, payment
and scan status; resend the ticket email; refund it (once, through `orders.refund_order`). Every
change is in the audit log. Demo staff see only demo bookings, masked, and can't change anything."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import EmailOutbox, Order, StaffAction, Ticket
from app.models.enums import OrderStatus
from app.seed import seed
from app.services import orders as order_svc
from tests.helpers import Outbox, code_sign_in, demo, orbit_owner, tab
from tests.test_boxoffice import orbit_show
from tests.test_cancel import CountingGateway, buy

pytestmark = [pytest.mark.db, pytest.mark.redis]

STAFF = "boss@frontrow.example"


async def setup(db_engine: AsyncEngine, db: AsyncSession, app: FastAPI):
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    found = await orbit_show(db)
    gateway = CountingGateway()
    app.state.gateway = gateway
    free = found.all_free
    fan = await buy(app, "fan", found.show.id, [free[0], free[1]])
    other = await buy(app, "other", found.show.id, [free[2]])
    return found, gateway, fan, other


async def test_find_resend_and_refund_once(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, fan, _ = await setup(db_engine, db, db_app)
    async with tab(db_app) as staff:
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        short = fan[:8].upper()
        for q in (fan, short, f"#{short.lower()}", "FAN@example.com"):
            res = await staff.get("/staff/bookings", params={"q": q})
            assert res.status_code == 200, res.text
            assert [b["id"] for b in res.json()] == [fan], q
        assert (await staff.get("/staff/bookings", params={"q": "ab"})).status_code == 422
        [b] = (await staff.get("/staff/bookings", params={"q": fan})).json()
        assert b["booking_id"] == short and b["status"] == "paid" and b["channel"] == "online"
        assert b["customer"]["email"] == "fan@example.com"
        assert len(b["seats"]) == 2 and all(s["checked_in_at"] is None for s in b["seats"])
        assert b["show"]["cinema"]["name"].startswith("Orbit Cinemas") and b["payment_method"]

        resent = await staff.post(f"/staff/orders/{fan}/resend")
        assert resent.status_code == 200, resent.text
        assert [e["kind"] for e in resent.json()["emails"]] == ["ticket_resent"]
        mailer: Outbox = db_app.state.mailer
        assert any(f"/tickets/{fan}" in m.text for m in mailer.sent if m.to == "fan@example.com")

        assert (await staff.post(f"/staff/orders/{fan}/refund", json={})).status_code == 422
        why = {"reason": "Charged twice by the bank, customer called"}
        both = await asyncio.gather(
            staff.post(f"/staff/orders/{fan}/refund", json=why),
            staff.post(f"/staff/orders/{fan}/refund", json=why),
        )
        assert sorted(r.status_code for r in both) in ([200, 200], [200, 409]), both[0].text
        assert len(gateway.refunds) == 1  # one refund, however many clicks
        done = (await staff.get("/staff/bookings", params={"q": fan})).json()[0]
        assert done["status"] == "refunded" and done["refund_reason"] == "support"
        assert [h["action"] for h in done["history"]][-1] == "refund"
        assert done["history"][-1]["note"] == why["reason"]
        refunded_mails = await db.scalar(
            select(func.count())
            .select_from(EmailOutbox)
            .where(EmailOutbox.order_id == uuid.UUID(fan), EmailOutbox.kind == "refunded")
        )
        assert refunded_mails == 1
        audit = select(func.count()).select_from(StaffAction)
        refunds = audit.where(
            StaffAction.order_id == uuid.UUID(fan), StaffAction.action == "refund"
        )
        assert await db.scalar(refunds) == 1
        assert (await staff.post(f"/staff/orders/{fan}/refund", json=why)).status_code == 409
        # The seats are free again on the live map.
        seats = (await staff.get(f"/shows/{found.show.id}/seats")).json()
        assert found.all_free[0] not in seats["sold"]


async def test_a_refund_racing_a_cancel_is_a_409_with_no_audit_line_or_email(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cinema's cancel refunds the order while support's refund waits on its lock."""
    _, gateway, fan, _ = await setup(db_engine, db, db_app)
    real = order_svc.refund_order

    async def cancel_got_there_first(session, gw, order_id, reason):  # type: ignore[no-untyped-def]
        await real(session, gw, order_id, order_svc.SHOW_CANCELLED)
        return await real(session, gw, order_id, reason)

    monkeypatch.setattr(order_svc, "refund_order", cancel_got_there_first)
    async with tab(db_app) as staff:
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        why = {"reason": "Customer asked"}
        res = await staff.post(f"/staff/orders/{fan}/refund", json=why)
        assert res.status_code == 409, res.text
    order_id = uuid.UUID(fan)
    assert (
        await db.scalar(
            select(func.count()).select_from(StaffAction).where(StaffAction.order_id == order_id)
        )
        == 0
    )
    assert (
        await db.scalar(
            select(func.count()).select_from(EmailOutbox).where(EmailOutbox.order_id == order_id)
        )
        == 0
    )
    assert len(gateway.refunds) == 1


async def test_refund_refuses_admitted_and_counter_orders(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, _, other = await setup(db_engine, db, db_app)
    await db.execute(
        update(Ticket)
        .where(Ticket.order_id == uuid.UUID(other))
        .values(checked_in_at=datetime.now(UTC))
    )
    await db.commit()
    async with tab(db_app) as staff, tab(db_app) as owner:
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        why = {"reason": "Customer asked"}
        res = await staff.post(f"/staff/orders/{other}/refund", json=why)
        assert res.status_code == 409 and res.json()["error"]["code"] == "already_admitted"
        [b] = (await staff.get("/staff/bookings", params={"q": other})).json()
        assert b["seats"][0]["checked_in_at"] is not None

        await orbit_owner(db_app, owner, db)
        counter = await owner.post(
            f"/owner/shows/{found.show.id}/counter-orders",
            json={"seat_ids": [found.all_free[5]], "idempotency_key": uuid.uuid4().hex},
        )
        cash = counter.json()["order"]["id"]
        res = await staff.post(f"/staff/orders/{cash}/refund", json=why)
        assert res.status_code == 409  # cash is handed back at the box office
        assert (await staff.post(f"/staff/orders/{cash}/resend")).status_code == 409
    assert gateway.refunds == []
    kept = await db.get(Order, uuid.UUID(other), populate_existing=True)
    assert kept is not None and kept.status == OrderStatus.PAID
    assert await db.scalar(select(func.count()).select_from(StaffAction)) == 0


async def test_demo_staff_see_only_demo_bookings_masked_and_change_nothing(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    _, gateway, fan, _ = await setup(db_engine, db, db_app)
    async with tab(db_app) as viewer, tab(db_app) as customer:
        await demo(viewer, "staff")
        await demo(customer, "customer")
        for q in (fan, fan[:8], "fan@example.com"):
            assert (await viewer.get("/staff/bookings", params={"q": q})).json() == [], q
        mine = (await viewer.get("/staff/bookings", params={"q": "customer@frontrow.demo"})).json()
        assert mine and all(b["customer"]["email"] == "c***@frontrow.demo" for b in mine)
        assert all(b["payment_id"] is None for b in mine)
        some = mine[0]["id"]
        why = {"reason": "Just looking"}
        assert (await viewer.post(f"/staff/orders/{some}/refund", json=why)).status_code == 403
        assert (await viewer.post(f"/staff/orders/{fan}/refund", json=why)).status_code == 403
        assert (await viewer.post(f"/staff/orders/{some}/resend")).status_code == 403
        assert (await customer.get("/staff/bookings", params={"q": fan})).status_code == 403
    assert gateway.refunds == []


async def test_business_decisions_are_audited(db_engine: AsyncEngine, db_app: FastAPI) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    async with tab(db_app) as staff:
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        [pending] = (await staff.get("/staff/businesses", params={"status": "pending"})).json()
        url = f"/staff/businesses/{pending['id']}"
        await staff.patch(url, json={"action": "approve"})
        await staff.patch(url, json={"action": "suspend", "note": "Licence lapsed"})
        await staff.patch(url, json={"action": "reinstate"})
        [b] = [b for b in (await staff.get("/staff/businesses")).json() if b["id"] == pending["id"]]
        assert [(h["action"], h["note"]) for h in b["history"]] == [
            ("approve", None),
            ("suspend", "Licence lapsed"),
            ("reinstate", None),
        ]
