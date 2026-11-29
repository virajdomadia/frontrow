"""L5: cancel a show. Every buyer is refunded in full exactly once, however often (or however
concurrently) cancel is called; a retry after a lost gateway answer adopts the refund Razorpay
already has; emails are recorded and sent after the money, and a failed or impossible send never
undoes a refund; the demo owner can't cancel a real show."""

import asyncio
import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import EmailOutbox, Order, Ticket, User
from app.models.enums import OrderStatus
from app.seed import seed
from app.services import boxoffice
from app.services.mail import Mail, MailError
from app.services.payments import DemoGateway, RazorpayGateway
from tests.helpers import Outbox, code_sign_in, demo, orbit_owner, signed_in, tab
from tests.test_boxoffice import orbit_show

pytestmark = [pytest.mark.db, pytest.mark.redis]

REASON = "Projector failure"


class CountingGateway(DemoGateway):
    def __init__(self) -> None:
        self.refunds: list[str] = []

    async def refund(self, payment_id: str, amount_paise: int) -> str | None:
        await asyncio.sleep(0.01)  # a real call takes time: let concurrent cancels overlap
        self.refunds.append(payment_id)
        return f"rfnd_{len(self.refunds)}"


class BrokenMailer:
    async def send(self, mail: Mail) -> None:
        raise MailError("SMTP refused: SMTPAuthenticationError")


async def buy(app: FastAPI, who: str, show_id: uuid.UUID, seats: list[str]) -> str:
    async with signed_in(app, who) as c:
        assert (await c.post(f"/shows/{show_id}/holds", json={"seat_ids": seats})).is_success
        order = (await c.post("/orders", json={"show_id": str(show_id), "seat_ids": seats})).json()
        assert (await c.post(f"/orders/{order['id']}/demo-pay")).json()["status"] == "paid"
        return order["id"]


async def setup(db_engine: AsyncEngine, db: AsyncSession, app: FastAPI, buyers: int = 3):
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    gateway = CountingGateway()
    app.state.gateway = gateway
    free = found.all_free
    orders = [await buy(app, f"buyer{i}", found.show.id, [free[i]]) for i in range(buyers)]
    return found, gateway, orders


async def test_cancel_refunds_everyone_once_and_emails_them(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, orders = await setup(db_engine, db, db_app)
    url = f"/owner/shows/{found.show.id}/cancel"
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        counter = await owner.post(
            f"/owner/shows/{found.show.id}/counter-orders",
            json={"seat_ids": [found.all_free[10]], "idempotency_key": uuid.uuid4().hex},
        )
        token = counter.json()["tickets"][0]["qr_token"]
        res = await owner.post(url, json={"reason": REASON})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["refunded"] >= 4 and body["remaining"] == 0 and body["refund_pending"] == 0
        # Our three online buyers; seeded bookers are skipped, the counter buyer gets cash back.
        assert body["emails"].get("sent") == 3

        # Again, and again at once: nothing refunded or emailed twice.
        await asyncio.gather(*(owner.post(url, json={"reason": REASON}) for _ in range(4)))
        paid = set(
            await db.scalars(
                select(Order.razorpay_payment_id).where(
                    Order.show_id == found.show.id, Order.razorpay_payment_id.is_not(None)
                )
            )
        )
        assert sorted(gateway.refunds) == sorted(p for p in paid if p)  # each refunded once
        for o in await db.scalars(select(Order).where(Order.id.in_(map(uuid.UUID, orders)))):
            assert o.status == OrderStatus.REFUNDED and o.refund_reason == "show_cancelled"
        sent: Outbox = db_app.state.mailer
        cancelled = [m for m in sent.sent if m.subject.startswith("Cancelled:")]
        assert len(cancelled) == 3 and REASON in cancelled[0].text

        # The show is gone for customers, its tickets don't open the door, no tickets remain.
        async with tab(db_app) as c:
            assert (await c.get(f"/shows/{found.show.id}/seats")).status_code == 410
        door = await owner.post("/checkin", json={"token": token, "show_id": str(found.show.id)})
        assert door.json()["result"] == "invalid"
        left = await db.scalar(
            select(func.count()).select_from(Ticket).where(Ticket.show_id == found.show.id)
        )
        assert left == 0


async def test_a_payment_after_the_cancel_is_refunded(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, _ = await setup(db_engine, db, db_app, buyers=0)
    seat = found.all_free[0]
    async with signed_in(db_app, "late") as c, tab(db_app) as owner:
        await c.post(f"/shows/{found.show.id}/holds", json={"seat_ids": [seat]})
        made = await c.post("/orders", json={"show_id": str(found.show.id), "seat_ids": [seat]})
        await orbit_owner(db_app, owner, db)
        await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
        paid = (await c.post(f"/orders/{made.json()['id']}/demo-pay")).json()
        assert paid["status"] == "refunded" and paid["refund_reason"] == "show_cancelled"
    assert len(gateway.refunds) == 1
    # The late payer gets the cancellation email without the owner cancelling again.
    mail = await db.scalar(
        select(EmailOutbox).where(EmailOutbox.order_id == uuid.UUID(made.json()["id"]))
    )
    assert mail is not None and mail.kind == "show_cancelled" and mail.status == "sent"


async def test_email_trouble_never_undoes_a_refund(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, orders = await setup(db_engine, db, db_app, buyers=2)
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        db_app.state.mailer = BrokenMailer()
        res = await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
    assert res.status_code == 200
    assert res.json()["emails"].get("failed") == 2 and res.json()["refund_pending"] == 0
    assert len(gateway.refunds) == 2
    errors = list(await db.scalars(select(EmailOutbox.error).where(EmailOutbox.status == "failed")))
    assert errors == ["SMTP refused: SMTPAuthenticationError"] * 2  # never the address


async def test_no_smtp_records_not_sent(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, _, _ = await setup(db_engine, db, db_app, buyers=1)
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        db_app.state.mailer = None  # a deployment with SMTP off
        res = await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
    assert res.json()["emails"].get("not_sent") == 1 and res.json()["refund_pending"] == 0
    # Once SMTP is set up, staff send what was missed (and only that).
    boss = User(email="ops@frontrow.example", name="Ops", is_staff=True)
    db.add(boss)
    await db.commit()
    db_app.state.mailer = Outbox()
    async with tab(db_app) as staff:
        await code_sign_in(db_app, staff, boss.email, door="staff", name=None)
        db_app.state.mailer = None
        off = await staff.post("/staff/outbox/retry")
        assert off.status_code == 503 and off.json()["error"]["code"] == "email_unavailable"
        mailer = db_app.state.mailer = Outbox()
        res = await staff.post("/staff/outbox/retry")
        assert res.status_code == 200, res.text
        mine = [m["status"] for m in res.json() if m["to"] == "buyer0@example.com"]
        assert mine == ["sent"]  # seeded bookers' rows stay `skipped`
        assert [m.to for m in mailer.sent] == ["buyer0@example.com"]
        await staff.post("/staff/outbox/retry")
        assert len(mailer.sent) == 1  # nothing sent twice
    async with tab(db_app) as viewer:
        await demo(viewer, "staff")
        assert (await viewer.post("/staff/outbox/retry")).status_code == 403


async def test_big_show_finishes_over_several_calls(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(boxoffice, "REFUND_BATCH", 2)
    found, gateway, _ = await setup(db_engine, db, db_app, buyers=5)
    url = f"/owner/shows/{found.show.id}/cancel"
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        first = (await owner.post(url, json={"reason": REASON})).json()
        assert first["remaining"] > 0
        while (state := (await owner.post(url, json={"reason": REASON})).json())["remaining"]:
            pass
    assert state["refund_pending"] == 0 and state["emails"].get("sent") == 5
    assert len(gateway.refunds) == len(set(gateway.refunds)) == 5


async def test_demo_owner_cannot_cancel_and_demo_staff_see_no_real_mail(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, _ = await setup(db_engine, db, db_app, buyers=1)
    async with tab(db_app) as owner:
        await demo(owner, "owner")
        res = await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
        assert res.status_code == 403 and res.json()["error"]["code"] == "demo_read_only"
    assert gateway.refunds == []
    async with tab(db_app) as owner:  # a real owner cancels; the email lands in the outbox
        await orbit_owner(db_app, owner, db)
        await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
    async with tab(db_app) as staff:
        await demo(staff, "staff")
        # A real customer's email isn't for the demo staff (the same wall as Support).
        seen = (await staff.get("/staff/outbox")).json()
        assert all(m["to"].endswith("frontrow.demo") for m in seen)  # seeded bookers at most
    async with tab(db_app) as staff:
        boss = User(email="ops@frontrow.example", name="Ops", is_staff=True)
        db.add(boss)
        await db.commit()
        await code_sign_in(db_app, staff, boss.email, door="staff", name=None)
        mail = [m for m in (await staff.get("/staff/outbox")).json() if m["status"] == "sent"]
        assert mail[0]["to"] == "buyer0@example.com"


async def test_razorpay_refund_adopts_a_refund_it_already_made() -> None:
    """The refund went through at Razorpay but our call timed out: the retry finds it and
    doesn't refund again."""
    refunds: list[dict] = []
    lose_answer = True

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal lose_answer
        if request.method == "GET" and request.url.path.endswith("/refunds"):
            return httpx.Response(200, json={"items": refunds})
        if request.url.path.endswith("/refund"):
            refunds.append({"id": f"rfnd_{len(refunds) + 1}", "status": "processed",
                            "amount": json.loads(request.content)["amount"]})  # fmt: skip
            if lose_answer:
                lose_answer = False
                raise httpx.ReadTimeout("lost answer")
            return httpx.Response(200, json=refunds[-1])
        return httpx.Response(404)

    gw = RazorpayGateway("rzp_test_x", "secret", transport=httpx.MockTransport(handler))
    assert await gw.refund("pay_1", 49000) is None  # timed out: "refund in progress"
    assert await gw.refund("pay_1", 49000) == "rfnd_1"  # adopted, not refunded again
    assert len(refunds) == 1


async def test_a_scanned_buyer_is_left_to_the_owner_and_never_stalls_the_cancel(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    found, gateway, orders = await setup(db_engine, db, db_app, buyers=3)
    scanned = uuid.UUID(orders[0])
    await db.execute(
        update(Ticket).where(Ticket.order_id == scanned).values(checked_in_at=datetime.now(UTC))
    )
    await db.commit()
    url = f"/owner/shows/{found.show.id}/cancel"
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        first = (await owner.post(url, json={"reason": REASON})).json()
        again = (await owner.post(url, json={"reason": REASON})).json()
    assert first["admitted"] == again["admitted"] == 1
    assert again["remaining"] == 0 and len(gateway.refunds) == 2
    kept = await db.get(Order, scanned, populate_existing=True)
    assert kept is not None and kept.status == OrderStatus.PAID


async def test_every_refunded_buyer_is_emailed_once_even_after_a_crash(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """A call that died after refunding (before queuing the email), and a buyer whose payment
    landed after the cancel: the next cancel call emails both, once."""
    found, gateway, orders = await setup(db_engine, db, db_app, buyers=2)
    url = f"/owner/shows/{found.show.id}/cancel"
    seat = found.all_free[5]
    async with signed_in(db_app, "late") as late, tab(db_app) as owner:
        await late.post(f"/shows/{found.show.id}/holds", json={"seat_ids": [seat]})
        made = await late.post("/orders", json={"show_id": str(found.show.id), "seat_ids": [seat]})
        await orbit_owner(db_app, owner, db)
        await owner.post(url, json={"reason": REASON})
        await db.execute(delete(EmailOutbox))  # as if the first call died before queuing
        await db.commit()
        paid = (await late.post(f"/orders/{made.json()['id']}/demo-pay")).json()
        assert paid["refund_reason"] == "show_cancelled"
        await asyncio.gather(*(owner.post(url, json={"reason": REASON}) for _ in range(3)))
    to = list(
        await db.scalars(select(EmailOutbox.to_email).where(EmailOutbox.kind == "show_cancelled"))
    )
    ours = sorted(t for t in to if t.endswith("@example.com"))
    assert ours == ["buyer0@example.com", "buyer1@example.com", "late@example.com"]


async def test_razorpay_tops_up_a_partial_refund() -> None:
    posted: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            assert request.url.params["count"] == "100"
            return httpx.Response(
                200, json={"items": [{"id": "rfnd_a", "status": "processed", "amount": 10000}]}
            )
        posted.append(json.loads(request.content)["amount"])
        return httpx.Response(200, json={"id": "rfnd_b"})

    gw = RazorpayGateway("rzp_test_x", "secret", transport=httpx.MockTransport(handler))
    assert await gw.refund("pay_2", 49000) == "rfnd_b"
    assert posted == [39000]


async def test_a_scan_landing_mid_cancel_leaves_that_order_and_the_rest_refunded(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The door scans a ticket after cancel picked its order but before the refund: that
    order is left paid (`admitted`), the others are refunded and emailed."""
    found, gateway, orders = await setup(db_engine, db, db_app, buyers=2)
    scanned = uuid.UUID(orders[0])
    real = boxoffice.order_svc.refund_order

    async def scan_first(session: AsyncSession, gw, order_id: uuid.UUID, reason: str):  # type: ignore[no-untyped-def]
        if order_id == scanned:
            await db.execute(
                update(Ticket)
                .where(Ticket.order_id == scanned)
                .values(checked_in_at=datetime.now(UTC))
            )
            await db.commit()
        return await real(session, gw, order_id, reason)

    monkeypatch.setattr(boxoffice.order_svc, "refund_order", scan_first)
    async with tab(db_app) as owner:
        await orbit_owner(db_app, owner, db)
        res = await owner.post(f"/owner/shows/{found.show.id}/cancel", json={"reason": REASON})
    assert res.status_code == 200, res.text
    assert res.json()["admitted"] == 1 and res.json()["emails"].get("sent") == 1
    kept = await db.get(Order, scanned, populate_existing=True)
    assert kept is not None and kept.status == OrderStatus.PAID
    assert (
        await db.scalar(select(func.count()).select_from(Ticket).where(Ticket.order_id == scanned))
        == 1
    )
