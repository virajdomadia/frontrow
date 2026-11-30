"""Set up a door rehearsal on a LOCAL database: a real (non-demo) usher at the seeded Orbit Cinemas,
a bearer token for them, and a few counter tickets for Orbit's next show. Writes it all to a JSON
file for `mobile/scripts/two-scanners.ts` (or for scanning the QR tokens with real phones).

    uv run python -m scripts.rehearsal --api http://localhost:8000 --out ../rehearsal.json

Refuses any database that isn't on this machine: it adds an account and sells seats. Needs the
api running (`uv run uvicorn app.main:app`) and the seed (`uv run python -m app.seed`).
"""

import argparse
import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import asyncpg_url
from app.models import Business, BusinessMember, Cinema, Screen, Seat, Show, Ticket, User
from app.models.enums import SessionKind, ShowStatus
from app.services.auth import create_session

USHER = "usher@rehearsal.example"


async def main(api: str, out: Path, count: int) -> None:
    settings = get_settings()
    url = asyncpg_url(settings.database_url.get_secret_value()) if settings.database_url else ""
    if urlparse(url.replace("+asyncpg", "")).hostname not in ("localhost", "127.0.0.1"):
        sys.exit("Refusing: DATABASE_URL isn't a local database.")
    engine = create_async_engine(url)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        orbit = await db.scalar(select(Business).where(Business.slug == "orbit-cinemas"))
        if orbit is None:
            sys.exit("Seed first: uv run python -m app.seed")
        user = await db.scalar(select(User).where(User.email == USHER))
        if user is None:
            user = User(email=USHER, name="Rehearsal Usher")
            db.add(user)
            await db.flush()
            db.add(BusinessMember(business_id=orbit.id, user_id=user.id, role="owner"))
            await db.commit()
        token, _ = await create_session(
            db, settings, user, kind=SessionKind.MOBILE, sid=None, now=datetime.now(UTC)
        )
        sold = select(func.count()).select_from(Ticket).where(Ticket.show_id == Show.id)
        show = await db.scalar(
            select(Show)
            .join(Screen, Screen.id == Show.screen_id)
            .join(Cinema, Cinema.id == Screen.cinema_id)
            .where(
                Cinema.business_id == orbit.id,
                Show.status == ShowStatus.SCHEDULED,
                Show.starts_at > datetime.now(UTC),
                sold.scalar_subquery() < 100,
            )
            .order_by(Show.starts_at)
            .limit(1)
        )
        if show is None:
            sys.exit("No upcoming Orbit show with free seats.")
        taken = select(Ticket.seat_id).where(Ticket.show_id == show.id)
        seats = await db.scalars(
            select(Seat.id)
            .where(Seat.screen_id == show.screen_id, Seat.id.not_in(taken))
            .order_by(Seat.y.desc(), Seat.x)
            .limit(count)
        )
        seat_ids = [str(s) for s in seats]
    await engine.dispose()

    res = httpx.post(
        f"{api}/owner/shows/{show.id}/counter-orders",
        json={"seat_ids": seat_ids, "idempotency_key": uuid.uuid4().hex},
        headers={"authorization": f"Bearer {token}"},
        timeout=30,
    )
    res.raise_for_status()
    bought = res.json()["tickets"]
    tickets = [{"id": t["id"], "seat": t["label"], "qr_token": t["qr_token"]} for t in bought]
    setup = {"api": api, "token": token, "show_id": str(show.id), "tickets": tickets}
    out.write_text(json.dumps(setup, indent=2))
    print(f"{len(tickets)} tickets for show {show.id}, saved to {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--out", type=Path, default=Path("rehearsal.json"))
    p.add_argument("--count", type=int, default=4)
    a = p.parse_args()
    asyncio.run(main(a.api.rstrip("/"), a.out, a.count))
