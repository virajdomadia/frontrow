"""v4: the demo door, so a recruiter can try the scanner. The demo owner (view-only everywhere
else) scans and syncs demo tickets for a demo show in a sandbox: its own hidden business, made
on first use, that resets itself, and is walled off from real cinemas, tickets and money."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Business, Checkin, Show, Ticket
from app.models.enums import BusinessStatus
from app.seed import seed
from app.services import demo_door
from tests.helpers import code_sign_in, orbit_owner, signed_in, tab
from tests.test_boxoffice import orbit_show
from tests.test_orders import hold_and_order

pytestmark = [pytest.mark.db, pytest.mark.redis]
STAFF = "ops@frontrow.example"


async def demo_owner(c: AsyncClient) -> dict[str, str]:
    token = (await c.post("/auth/demo/token", json={"as": "owner"})).json()["token"]
    return {"authorization": f"Bearer {token}"}


async def real_ticket(db_app: FastAPI, db: AsyncSession) -> tuple[str, str, str]:
    """A real customer's paid ticket at Orbit (the demo owner's real cinema): (show, QR, id)."""
    found = await orbit_show(db)
    async with signed_in(db_app, "meera") as c:
        order = await hold_and_order(c, found.show, found.free["classic"][:1])
        assert (await c.post(f"/orders/{order['id']}/demo-pay")).json()["status"] == "paid"
        ticket = (await c.get(f"/tickets/{order['id']}")).json()["tickets"][0]
    return str(found.show.id), ticket["qr_token"], ticket["id"]


async def test_the_demo_owner_scans_demo_tickets_and_sync_works(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        h = await demo_owner(phone)
        door = (await phone.post("/demo/door", headers=h)).json()
        show, tickets = door["show"]["id"], door["tickets"]
        assert len(tickets) == demo_door.TICKETS and door["show"]["film"]
        first = {"token": tickets[0]["qr_token"], "show_id": show}
        assert (await phone.post("/checkin", json=first, headers=h)).json()["result"] == "valid"
        assert (await phone.post("/checkin", json=first, headers=h)).json()["result"] == "used"

        # offline: the signed scan list, then a sync of a second ticket from two phones
        listed = await phone.get(f"/owner/shows/{show}/scan-list", headers=h)
        assert listed.status_code == 200, listed.text
        tid = str(
            (
                await db.scalars(
                    select(Ticket.id).where(
                        Ticket.show_id == uuid.UUID(show), Ticket.checked_in_at.is_(None)
                    )
                )
            ).first()
        )

        def scan() -> dict[str, str]:
            return {
                "client_scan_id": str(uuid.uuid4()),
                "show_id": show,
                "ticket_id": tid,
                "scanned_at": datetime.now(UTC).isoformat(),
            }

        a = (
            await phone.post(
                "/checkins/sync", json={"device": "phone-a", "scans": [scan()]}, headers=h
            )
        ).json()
        b = (
            await phone.post(
                "/checkins/sync", json={"device": "phone-b", "scans": [scan()]}, headers=h
            )
        ).json()
        assert [a["results"][0]["status"], b["results"][0]["status"]] == [
            "confirmed",
            "duplicate_flagged",
        ]
        flagged = (await phone.get(f"/owner/shows/{show}/flagged", headers=h)).json()
        assert flagged["admitted"] == 2 and len(flagged["flagged"]) == 1

        # a second visitor gets the same sandbox; Reset clears it for the next one
        again = (await phone.post("/demo/door", headers=h)).json()
        assert again["show"]["id"] == show and again["scanned"] == 2
        reset = (await phone.post("/demo/door?reset=true", headers=h)).json()
        assert reset["show"]["id"] == show and reset["scanned"] == 0
        assert await db.scalar(select(func.count()).select_from(Checkin)) == 0


async def test_the_demo_door_is_walled_off_from_real_cinemas_tickets_and_money(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    real_show, real_qr, real_tid = await real_ticket(
        db_app, db
    )  # a real (non-seeded) customer's ticket
    async with (
        tab(db_app) as phone,
        tab(db_app) as owner,
        tab(db_app) as staff,
        tab(db_app) as guest,
    ):
        await orbit_owner(db_app, owner, db)  # a real member of Orbit
        await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
        h = await demo_owner(phone)
        door = (await phone.post("/demo/door", headers=h)).json()
        sandbox = door["show"]["id"]

        # the demo owner can't scan, list, flag or sync a real ticket or show
        wrong = await phone.post(
            "/checkin", json={"token": real_qr, "show_id": real_show}, headers=h
        )
        assert wrong.status_code == 404
        cross = await phone.post("/checkin", json={"token": real_qr, "show_id": sandbox}, headers=h)
        assert (
            cross.json()["result"] in ("wrong_show", "invalid") and cross.json().get("name") is None
        )
        assert (
            await phone.get(f"/owner/shows/{real_show}/scan-list", headers=h)
        ).status_code == 404
        assert (await phone.get(f"/owner/shows/{real_show}/flagged", headers=h)).status_code == 404
        sync = {
            "device": "x",
            "scans": [
                {
                    "client_scan_id": str(uuid.uuid4()),
                    "show_id": real_show,
                    "ticket_id": real_tid,
                    "scanned_at": datetime.now(UTC).isoformat(),
                }
            ],
        }
        synced = (await phone.post("/checkins/sync", json=sync, headers=h)).json()
        assert synced["results"][0]["status"] == "rejected"
        real = await db.get(Ticket, uuid.UUID(real_tid))
        assert real is not None and real.checked_in_at is None

        # and is still view-only everywhere else
        block = await phone.post(
            f"/owner/shows/{real_show}/blocks",
            json={"seat_ids": [str(uuid.uuid4())], "reason": "broken"},
            headers=h,
        )
        assert block.status_code == 403
        sell = await phone.post(
            f"/owner/shows/{sandbox}/counter-orders",
            json={"seat_ids": [str(uuid.uuid4())], "idempotency_key": "abcdefgh12"},
            headers=h,
        )
        assert sell.status_code == 403

        # a real owner can't reach the sandbox either
        assert (await owner.get(f"/owner/shows/{sandbox}/scan-list")).status_code == 404

        # no money, no public listing, no approvals: it's never a real business
        assert (await guest.get(f"/shows/{sandbox}")).status_code == 404
        home = (await guest.get("/home")).text
        assert demo_door.NAME not in home
        market = (await staff.get("/staff/marketplace?period=month")).json()
        assert all(c["name"] != demo_door.CINEMA for c in market["cinemas"])
        payouts = (await staff.get("/staff/payouts")).json()
        assert all(r["business"] != demo_door.NAME for r in payouts["rows"])
        pending = (await staff.get("/staff/businesses?status=pending")).json()
        assert all(b["name"] != demo_door.NAME for b in pending)
        biz = await db.scalar(select(Business).where(Business.slug == demo_door.SLUG))
        assert biz is not None and biz.status == BusinessStatus.REJECTED
        approve = await staff.patch(f"/staff/businesses/{biz.id}", json={"action": "approve"})
        assert approve.status_code == 409

        # the real ticket still scans for its real cinema, once
        assert (await owner.post("/checkin", json={"token": real_qr, "show_id": real_show})).json()[
            "result"
        ] == "valid"
        # and a sandbox reset leaves it alone
        await phone.post("/demo/door?reset=true", headers=h)
        await db.refresh(real)
        assert real.checked_in_at is not None


async def test_only_the_demo_owner_opens_the_demo_door(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as c, tab(db_app) as owner:
        assert (await c.post("/demo/door")).status_code == 401
        await orbit_owner(db_app, owner, db)
        assert (await owner.post("/demo/door")).status_code == 403  # real owners scan their own


async def test_the_sandbox_rolls_over_to_a_new_show(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """Once its show is (nearly) over, a fresh show with fresh tickets; the old one goes."""
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        h = await demo_owner(phone)
        old = uuid.UUID((await phone.post("/demo/door", headers=h)).json()["show"]["id"])
        past = datetime.now(UTC) - timedelta(hours=30)
        await db.execute(
            update(Show)
            .where(Show.id == old)
            .values(starts_at=past, ends_at=past + timedelta(hours=3))
        )
        await db.commit()
        new = (await phone.post("/demo/door", headers=h)).json()
        assert new["show"]["id"] != str(old) and new["scanned"] == 0
        db.expire_all()
        assert await db.get(Show, old) is None
