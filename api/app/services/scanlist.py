"""v4 M5b: offline door scanning (docs/07-plan.md M5b).

Before the doors open a phone downloads the show's scan list, signed with Ed25519, and keeps it
in SQLite. Offline it accepts a scan when the QR's hash is on the list and this phone hasn't
scanned it, and queues it. When the network is back it syncs the queue here.

The server decides in commit order: each scan is one transaction that stamps the ticket with
`UPDATE ... WHERE checked_in_at IS NULL`, the same atomic step as the online door
(`owner.check_in`). The first scan of a ticket to commit is `confirmed`, any later one
`duplicate_flagged`, whatever the phones' clocks say, so a ticket is counted once.
`client_scan_id` is unique: a resent batch returns the first answers and changes nothing.

    uv run python -m app.services.scanlist   # prints the public key for SCAN_LIST_SIGNING_KEY
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import ApiError
from app.models import Business, Checkin, Cinema, Screen, Seat, Show, Ticket, User
from app.schemas.v4 import (
    Flagged,
    FlaggedScan,
    OfflineScan,
    ShowCount,
    SignedScanList,
    SyncOut,
    SyncResult,
)
from app.services import tickets as tokens
from app.services.orders import seat_label
from app.services.owner import own_show

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

log = logging.getLogger(__name__)

EARLIEST = timedelta(hours=6)  # the doors never open sooner than this before the show
LATE = timedelta(days=1)  # a scan up to a day old always keeps its time, whatever the show
_DEV_SEED = hashlib.sha256(b"frontrow-dev-scan-list-key").digest()
_warned = False


def _private(settings: Settings) -> Ed25519PrivateKey:
    # Imported here: cryptography is ~0.8 s of a cold start, and only the scan-list routes sign.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    global _warned
    if settings.scan_list_signing_key is not None:
        return Ed25519PrivateKey.from_private_bytes(
            bytes.fromhex(settings.scan_list_signing_key.get_secret_value().strip())
        )
    if os.environ.get("VERCEL"):  # the dev key is public in this repo
        raise ApiError(
            "scan_list_unavailable",
            "Offline scanning isn't set up on this site yet. Scan online.",
            status=503,
        )
    if not _warned:
        log.warning("SCAN_LIST_SIGNING_KEY is not set; using a development-only key")
        _warned = True
    return Ed25519PrivateKey.from_private_bytes(_DEV_SEED)


def _public_raw(settings: Settings) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return _private(settings).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def public_key(settings: Settings) -> str:
    return base64.b64encode(_public_raw(settings)).decode()


def key_id(settings: Settings) -> str:
    return hashlib.sha256(_public_raw(settings)).hexdigest()[:16]


def sign(settings: Settings, payload: str) -> dict[str, str]:
    signature = _private(settings).sign(payload.encode())
    return {
        "payload": payload,
        "signature": base64.b64encode(signature).decode(),
        "key_id": key_id(settings),
    }


def token_hash(token: str) -> str:
    """What the list holds per ticket. The phone hashes the QR it reads the same way
    (`mobile/src/scan/core.ts`), so the list opens no doors if it's copied."""
    digest = hashlib.sha512(token.encode()).digest()[:16]
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _short(name: str) -> str:
    """ "Ananya Krishnan" → "Ananya K.": enough for the usher, less to keep on a phone."""
    words = name.split()
    return " ".join(words[:1] + [f"{w[0]}." for w in words[1:2]]) if words else ""


def _iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


async def scan_list(
    db: AsyncSession, settings: Settings, business: Business, show_id: str, now: datetime
) -> SignedScanList:
    show = await own_show(db, business, show_id, now)
    exp = tokens.expiry_for(show.ends_at)
    rows = await db.execute(
        select(Ticket.id, Ticket.checked_in_at, Seat.row_label, Seat.number, User.name)
        .join(Seat, Seat.id == Ticket.seat_id)
        .join(User, User.id == Ticket.user_id)
        .where(Ticket.show_id == show.id)
        .order_by(Seat.row_label, Seat.number)
    )
    tickets = [
        {
            "id": str(tid),
            "h": token_hash(tokens.sign(settings, tid, show.id, exp)),
            "seat": seat_label(row, n),
            "name": _short(name),
            "in_at": _iso(at) if at else None,
        }
        for tid, at, row, n, name in rows.tuples()
    ]
    payload = {
        "v": 1,
        "show": {
            "id": str(show.id),
            "film": show.film.title,
            "starts_at": _iso(show.starts_at),
            "screen": show.screen_name,
            "cinema": show.cinema_name,
        },
        "issued_at": _iso(now),
        "valid_until": _iso(exp),  # the QR tokens expire then too
        "sold": len(tickets),
        "tickets": tickets,
    }
    return SignedScanList(**sign(settings, json.dumps(payload, separators=(",", ":"))))


async def _count(db: AsyncSession, show_id: uuid.UUID) -> ShowCount:
    sold, admitted = (
        await db.execute(
            select(func.count(), func.count(Ticket.checked_in_at)).where(Ticket.show_id == show_id)
        )
    ).one()
    return ShowCount(show_id=show_id, admitted=admitted, sold=sold)


async def _result(db: AsyncSession, c: Checkin) -> SyncResult:
    found = (
        await db.execute(
            select(Ticket.checked_in_at, Seat.row_label, Seat.number)
            .join(Seat, Seat.id == Ticket.seat_id)
            .where(Ticket.id == c.ticket_id)
        )
    ).first()
    return SyncResult(
        client_scan_id=c.client_scan_id,
        status=c.status,  # type: ignore[arg-type]
        seat=seat_label(found[1], found[2]) if found else None,
        first_in_at=found[0] if found else None,
    )


async def _one(
    db: AsyncSession, user: User, device: str, scan: OfflineScan, now: datetime, *, floor: datetime
) -> SyncResult:
    async def recorded() -> Checkin | None:
        return await db.scalar(select(Checkin).where(Checkin.client_scan_id == scan.client_scan_id))

    at = min(max(scan.scanned_at, floor), now)  # a phone clock that's wrong isn't believed
    if (c := await recorded()) is not None:  # a resend: the first answer, nothing changes
        if c.show_id != scan.show_id:
            raise ApiError("conflict", "That scan id was used for another show", status=409)
        return await _result(db, c)
    stamped = await db.scalar(
        update(Ticket)
        .where(
            Ticket.id == scan.ticket_id,
            Ticket.show_id == scan.show_id,
            Ticket.checked_in_at.is_(None),
        )
        .values(checked_in_at=at)
        .returning(Ticket.id)
    )
    if stamped is not None:
        status = "confirmed"
    else:
        exists = await db.scalar(
            select(Ticket.id).where(Ticket.id == scan.ticket_id, Ticket.show_id == scan.show_id)
        )
        status = "duplicate_flagged" if exists else "rejected"
    inserted = await db.scalar(
        insert(Checkin)
        .values(
            id=uuid.uuid4(),
            client_scan_id=scan.client_scan_id,
            show_id=scan.show_id,
            ticket_id=scan.ticket_id,
            scanned_by=user.id,
            device=device,
            scanned_at=at,
            status=status,
        )
        .on_conflict_do_nothing(index_elements=["client_scan_id"])
        .returning(Checkin.id)
    )
    if inserted is None:  # the same scan sent twice at once: the other one decided
        await db.rollback()
        c = await recorded()
        assert c is not None
        return await _result(db, c)
    await db.commit()
    c = await recorded()
    assert c is not None
    return await _result(db, c)


async def sync(
    db: AsyncSession, business: Business, user: User, device: str, scans: list[OfflineScan],
    now: datetime,
) -> SyncOut:  # fmt: skip
    """Apply a phone's queue in its order, one commit per scan (so two phones syncing at once
    never deadlock). A scan for a show that isn't this business's (gone, or a previous user's on
    a shared phone) is `rejected` by itself and recorded nowhere, so it never blocks the rest."""
    rows = (
        await db.execute(
            select(Show.id, Show.starts_at)
            .join(Screen, Screen.id == Show.screen_id)
            .join(Cinema, Cinema.id == Screen.cinema_id)
            .where(Show.id.in_({s.show_id for s in scans}), Cinema.business_id == business.id)
        )
    ).tuples()
    starts = {show_id: at for show_id, at in rows}
    results = [
        await _one(db, user, device, s, now, floor=min(starts[s.show_id] - EARLIEST, now - LATE))
        if s.show_id in starts
        else SyncResult(client_scan_id=s.client_scan_id, status="rejected")
        for s in scans
    ]
    return SyncOut(results=results, shows=[await _count(db, sid) for sid in sorted(starts)])


async def flagged(db: AsyncSession, business: Business, show_id: str, now: datetime) -> Flagged:
    """The door's flagged list: scans the server didn't confirm, for a person to look into."""
    show = await own_show(db, business, show_id, now)
    rows = await db.execute(
        select(Checkin, Ticket.checked_in_at, Seat.row_label, Seat.number, User.name)
        .outerjoin(Ticket, Ticket.id == Checkin.ticket_id)
        .outerjoin(Seat, Seat.id == Ticket.seat_id)
        .outerjoin(User, User.id == Ticket.user_id)
        .where(Checkin.show_id == show.id, Checkin.status != "confirmed")
        .order_by(Checkin.created_at)
    )
    count = await _count(db, show.id)
    return Flagged(
        show_id=show.id,
        admitted=count.admitted,
        sold=count.sold,
        flagged=[
            FlaggedScan(
                client_scan_id=c.client_scan_id,
                status=c.status,  # type: ignore[arg-type]
                seat=seat_label(row, n) if row else None,
                name=_short(name) if name else None,
                device=c.device,
                scanned_at=c.scanned_at,
                first_in_at=at,
            )
            for c, at, row, n, name in rows.tuples()
        ],
    )


if __name__ == "__main__":
    from app.config import get_settings

    s = get_settings()
    print(f"EXPO_PUBLIC_SCAN_LIST_KEY={public_key(s)}  (key_id {key_id(s)})")
