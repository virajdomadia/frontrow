"""v4 M5b: offline door scans. A phone downloads a signed scan list before the doors open, accepts
scans with no network, and syncs them later. The server decides in commit order: the first scan
of a ticket to reach it is `confirmed`, any later one `duplicate_flagged`, and the ticket is
counted once. Re-sending a batch changes nothing. Online scans (`POST /checkin`) and offline ones
reconcile the same way."""

import asyncio
import base64
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Checkin, Ticket
from app.seed import seed
from app.services import scanlist
from tests.helpers import code_sign_in, demo, orbit_owner, tab
from tests.settings import make_settings
from tests.test_boxoffice import orbit_show

pytestmark = [pytest.mark.db, pytest.mark.redis]


def b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def scan(ticket_id: str, show_id: str, at: datetime) -> dict:
    return {
        "client_scan_id": str(uuid.uuid4()),
        "ticket_id": ticket_id,
        "show_id": show_id,
        "scanned_at": at.isoformat(),
    }


async def sync(c: AsyncClient, device: str, scans: list[dict]) -> dict:
    res = await c.post("/checkins/sync", json={"device": device, "scans": scans})
    assert res.status_code == 200, res.text
    return res.json()


async def admitted(db: AsyncSession, show_id: str) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(Ticket)
            .where(Ticket.show_id == uuid.UUID(show_id), Ticket.checked_in_at.is_not(None))
        )
        or 0
    )


async def door(db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI, owner: AsyncClient):
    """A real Orbit owner signed in, and four counter tickets for an upcoming show."""
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    await orbit_owner(db_app, owner, db)
    res = await owner.post(
        f"/owner/shows/{found.show.id}/counter-orders",
        json={"seat_ids": found.all_free[:4], "idempotency_key": uuid.uuid4().hex},
    )
    assert res.status_code == 201, res.text
    return str(found.show.id), res.json()["tickets"]


async def test_scan_list_is_signed_and_holds_no_tokens(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    async with tab(db_app) as owner:
        show_id, tickets = await door(db_engine, db, db_app, owner)
        first = tickets[0]
        assert (
            await owner.post("/checkin", json={"token": first["qr_token"], "show_id": show_id})
        ).json()["result"] == "valid"

        res = await owner.get(f"/owner/shows/{show_id}/scan-list")
        assert res.status_code == 200, res.text
        assert res.headers["cache-control"] == "no-store"
        signed = res.json()
        key = scanlist.public_key(make_settings())
        assert signed["key_id"] == scanlist.key_id(make_settings())
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(
            base64.b64decode(signed["signature"]), signed["payload"].encode()
        )  # raises on a bad signature

        payload = json.loads(signed["payload"])
        assert payload["v"] == 1 and payload["show"]["id"] == show_id
        assert payload["sold"] >= 4
        by_id = {t["id"]: t for t in payload["tickets"]}
        for t in tickets:
            row = by_id[t["id"]]
            digest = hashlib.sha512(t["qr_token"].encode()).digest()[:16]
            assert b64d(row["h"]) == digest and row["seat"] == t["label"]
            assert t["qr_token"] not in signed["payload"]  # a copied list opens no doors
        assert by_id[first["id"]]["in_at"] is not None
        assert by_id[tickets[1]["id"]]["in_at"] is None

        # The key the app pins is served too, for a dev build that needs it.
        assert (await owner.get("/scan-list/key")).json() == {
            "key": key,
            "key_id": signed["key_id"],
        }


@pytest.mark.parametrize("first", ["A", "B"])
async def test_two_offline_scanners_one_ticket(
    first: str, db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """The required test: two phones scan one ticket offline, synced in either order → one
    `confirmed`, one `duplicate_flagged`, counted once; re-sending a batch changes nothing."""
    async with tab(db_app) as owner:
        show_id, tickets = await door(db_engine, db, db_app, owner)
        t = tickets[0]["id"]
        now = datetime.now(UTC)
        a = [scan(t, show_id, now - timedelta(minutes=3)), scan(tickets[1]["id"], show_id, now)]
        b = [scan(t, show_id, now - timedelta(minutes=2))]
        batches = {"A": ("phone-a", a), "B": ("phone-b", b)}
        second = "B" if first == "A" else "A"

        one = await sync(owner, *batches[first])
        two = await sync(owner, *batches[second])
        status = {r["client_scan_id"]: r["status"] for r in one["results"] + two["results"]}
        winner, loser = batches[first][1][0], batches[second][1][0]
        assert status[winner["client_scan_id"]] == "confirmed"
        assert status[loser["client_scan_id"]] == "duplicate_flagged"
        assert status[a[1]["client_scan_id"]] == "confirmed"
        flagged = next(r for r in two["results"] + one["results"] if r["status"] != "confirmed")
        assert flagged["first_in_at"] is not None and flagged["seat"] == tickets[0]["label"]
        assert await admitted(db, show_id) == 2  # ticket 0 counted once, ticket 1 once
        assert two["shows"] == [
            {"show_id": show_id, "admitted": 2, "sold": one["shows"][0]["sold"]}
        ]

        # The confirmed scan's time is when the door let them in, not when the phone synced.
        stamped = await db.scalar(select(Ticket.checked_in_at).where(Ticket.id == uuid.UUID(t)))
        assert stamped == datetime.fromisoformat(winner["scanned_at"])

        # Re-sending both batches (a lost answer) changes nothing.
        rows = await db.scalar(select(func.count()).select_from(Checkin))
        again = await sync(owner, *batches[second])
        again_first = await sync(owner, *batches[first])
        assert again["results"] == two["results"] and again_first["results"] == one["results"]
        assert await db.scalar(select(func.count()).select_from(Checkin)) == rows == 3
        assert await admitted(db, show_id) == 2

        listed = (await owner.get(f"/owner/shows/{show_id}/flagged")).json()
        assert [f["client_scan_id"] for f in listed["flagged"]] == [loser["client_scan_id"]]
        assert listed["flagged"][0]["device"] == batches[second][0]
        assert listed["admitted"] == 2


async def test_online_and_offline_scans_reconcile(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    async with tab(db_app) as owner:
        show_id, tickets = await door(db_engine, db, db_app, owner)
        online_first, offline_first = tickets[0], tickets[1]
        now = datetime.now(UTC)

        # Online scan at one door, then a phone that was offline syncs the same ticket.
        door_scan = await owner.post(
            "/checkin", json={"token": online_first["qr_token"], "show_id": show_id}
        )
        assert door_scan.json()["result"] == "valid"
        late = await sync(owner, "phone-b", [scan(online_first["id"], show_id, now)])
        assert late["results"][0]["status"] == "duplicate_flagged"

        # Offline scan synced first, then someone scans the same ticket online: refused.
        early = await sync(owner, "phone-a", [scan(offline_first["id"], show_id, now)])
        assert early["results"][0]["status"] == "confirmed"
        online = await owner.post(
            "/checkin", json={"token": offline_first["qr_token"], "show_id": show_id}
        )
        assert online.json()["result"] == "used"
        assert online.json()["admitted"] == await admitted(db, show_id) == 2


async def test_simultaneous_syncs_admit_once(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    async with tab(db_app) as owner, tab(db_app) as phone_b:
        show_id, tickets = await door(db_engine, db, db_app, owner)
        phone_b.cookies = owner.cookies
        t, now = tickets[2]["id"], datetime.now(UTC)
        same = scan(t, show_id, now)
        results = await asyncio.gather(
            sync(owner, "phone-a", [scan(t, show_id, now)]),
            sync(phone_b, "phone-b", [scan(t, show_id, now)]),
            sync(owner, "phone-a", [same]),
            sync(phone_b, "phone-a", [same]),  # the same scan sent twice at once
        )
        statuses = [r["results"][0]["status"] for r in results]
        assert statuses.count("confirmed") in (1, 2)  # the twin sends agree with each other
        assert results[2]["results"] == results[3]["results"]
        assert await admitted(db, show_id) == 1
        assert await db.scalar(select(func.count()).select_from(Checkin)) == 3


async def test_unknown_or_voided_tickets_are_flagged_and_strangers_refused(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    async with tab(db_app) as owner:
        show_id, tickets = await door(db_engine, db, db_app, owner)
        now = datetime.now(UTC)
        gone = await sync(owner, "phone-a", [scan(str(uuid.uuid4()), show_id, now)])
        assert gone["results"][0]["status"] == "rejected"  # refunded after the list was made

        # A scan "from the future" is stamped no later than when the server saw it.
        future = await sync(
            owner, "phone-a", [scan(tickets[3]["id"], show_id, now + timedelta(days=1))]
        )
        assert future["results"][0]["status"] == "confirmed"
        stamped = await db.scalar(
            select(Ticket.checked_in_at).where(Ticket.id == uuid.UUID(tickets[3]["id"]))
        )
        assert stamped is not None and stamped <= datetime.now(UTC)

        bad = await owner.post(
            "/checkins/sync", json={"device": "x", "scans": [{"client_scan_id": "nope"}]}
        )
        assert bad.status_code == 422

    async with tab(db_app) as stranger, tab(db_app) as demo_owner:
        await code_sign_in(db_app, stranger, "x@other.example", door="business", name="X",
                           business={"name": "Other Cinemas", "phone": "9845012345"})  # fmt: skip
        theirs = await stranger.post(
            "/checkins/sync",
            json={"device": "x", "scans": [scan(tickets[0]["id"], show_id, now)]},
        )
        assert theirs.json()["results"][0]["status"] == "rejected"  # another cinema's show
        assert theirs.json()["shows"] == []
        assert (await stranger.get(f"/owner/shows/{show_id}/scan-list")).status_code == 404
        await demo(demo_owner, "owner")  # the demo door's sandbox only (test_demo_door)
        assert (await demo_owner.get(f"/owner/shows/{show_id}/scan-list")).status_code == 404
        demo_sync = await demo_owner.post(
            "/checkins/sync",
            json={"device": "x", "scans": [scan(tickets[0]["id"], show_id, now)]},
        )
        assert demo_sync.json()["results"][0]["status"] == "rejected"
    assert await admitted(db, show_id) == 1  # only tickets[3]


def test_signing_key_from_env_and_refused_on_a_deployment(monkeypatch: pytest.MonkeyPatch) -> None:
    seed_hex = "11" * 32
    configured = make_settings(scan_list_signing_key=seed_hex)
    assert scanlist.public_key(configured) != scanlist.public_key(make_settings())
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(Exception) as refused:
        scanlist.sign(make_settings(), "{}")  # no key on a deployment: never the dev fallback
    assert getattr(refused.value, "code", None) == "scan_list_unavailable"
    assert scanlist.sign(configured, "{}")["key_id"] == scanlist.key_id(configured)
