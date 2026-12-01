"""v4: the demo door. Recruiters can't scan real tickets (the demo owner is view-only, and Orbit's
tickets belong to real people), so the demo owner scans demo tickets in a sandbox instead.

The sandbox is its own business, made on first use (no seed change): status `rejected`, so it is
never public, never in the marketplace numbers or payouts, never in the approvals queue, and
staff can't approve it. One small hall, one upcoming show, eight free demo tickets held by a demo
guest account (never emailed). The door's routes (scan, scan list, sync, flagged) let the demo
owner act for this business only, so the business wall that keeps every cinema to its own shows
keeps the demo owner off real ones. Everyone shares it: a visit resets it once it has been idle
for 15 minutes (or on Reset), and an old show rolls over to a fresh one.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import ApiError
from app.models import (
    Business,
    Checkin,
    Cinema,
    Film,
    Order,
    Screen,
    Seat,
    Show,
    ShowPrice,
    Ticket,
    User,
)
from app.models.enums import BusinessStatus, FilmStatus, ShowStatus
from app.schemas.layouts import GridKnobs, TierBand
from app.services import tickets as tokens
from app.services.orders import seat_label
from app.services.schedules import IST, _Batch, ends
from app.services.screens import create_screen

NAME = "Frontrow demo door"
# Found by a fixed id, never by slug: anyone could register a business whose slug matches.
SANDBOX_ID = uuid.UUID("00000000-0000-4000-8000-00000000d00e")
SLUG = "frontrow-demo-door~sandbox"  # `~` is outside slugify's alphabet: no registrant gets it
RESERVED_SLUGS = ("frontrow-demo-door",)  # registration skips these (unique_business_slug)
LOCK = 0x46524F4E54  # pg_advisory_xact_lock key: first use and rollover, one visitor at a time
CINEMA = "Demo Door"
GUEST = "door-guest@frontrow.demo"  # @frontrow.demo: a demo account, never emailed
TICKETS = 8
IDLE = timedelta(minutes=15)
PAID_AT = datetime(2026, 1, 1, tzinfo=UTC)  # long before any report window: never "today's sales"


@dataclass
class DoorTicket:
    seat: str
    qr_token: str


@dataclass
class Door:
    show: Show
    film: str
    tickets: list[DoorTicket]
    scanned: int


async def business(db: AsyncSession) -> Business:
    """The sandbox business (made once, then found by its fixed id)."""
    found = await db.get(Business, SANDBOX_ID)
    if found is not None:
        return found
    await db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": LOCK})
    found = await db.get(Business, SANDBOX_ID, populate_existing=True)
    if found is not None:  # another visitor made it while we waited
        return found
    found = Business(
        id=SANDBOX_ID, name=NAME, slug=SLUG, phone="+91 00000 00000",
        status=BusinessStatus.REJECTED,
        review_note="The demo door's sandbox. Never approve it.",
    )  # fmt: skip
    db.add(found)
    await db.flush()
    cinema = Cinema(
        business_id=found.id, name=CINEMA, area="Demo", address="Demo only", facilities=[]
    )
    db.add(cinema)
    await db.flush()
    tiers = [
        TierBand(key="classic", label="Classic", rows=5),
        TierBand(key="prime", label="Prime", rows=3),
    ]
    knobs = GridKnobs(rows=8, seats_per_row=10, aisle_after=5, tiers=tiers)
    await create_screen(db, cinema.id, name="Screen 1", formats=["2D"], knobs=knobs)
    await db.flush()
    return found


async def _screen(db: AsyncSession, biz: Business) -> Screen:
    screen = await db.scalar(select(Screen).join(Cinema).where(Cinema.business_id == biz.id))
    if screen is None:  # fail safe: a 503, never another business's screen
        raise ApiError("unavailable", "The demo door isn't available right now", status=503)
    return screen


async def _guest(db: AsyncSession) -> User:
    guest = await db.scalar(select(User).where(User.email == GUEST))
    if guest is None:
        guest = User(email=GUEST, name="Demo guest")
        db.add(guest)
        await db.flush()
    return guest


async def _new_show(db: AsyncSession, screen: Screen, now: datetime) -> Show:
    """A show an hour or two from now with TICKETS free demo tickets; older sandbox shows go
    (their orders, tickets and scans with them)."""
    await db.execute(delete(Show).where(Show.screen_id == screen.id))
    film = await db.scalar(
        select(Film).where(Film.status == FilmStatus.NOW_SHOWING).order_by(Film.release_date.desc())
    )
    assert film is not None, "the catalogue is seeded"
    local = (now + timedelta(hours=2)).astimezone(IST)
    starts = datetime.combine(local.date(), time(local.hour), IST)
    show = Show(
        id=uuid.uuid4(), screen_id=screen.id, film_id=film.id, language=film.languages[0],
        format="2D", starts_at=starts, ends_at=ends(starts, film.runtime_min),
        status=ShowStatus.SCHEDULED,
    )  # fmt: skip
    db.add(show)
    db.add_all(ShowPrice(show_id=show.id, tier_key=t["key"], price_paise=0) for t in screen.tiers)
    await db.flush()
    seats = list(
        await db.scalars(
            select(Seat).where(Seat.screen_id == screen.id).order_by(Seat.y, Seat.x).limit(TICKETS)
        )
    )
    guest = await _guest(db)
    batch = _Batch(show.id, "demo-door")
    for seat in seats:
        batch.order([str(seat.id)], seat.tier_key, 0, guest.id, PAID_AT, method="Demo")
    await batch.insert(db)
    await db.execute(
        update(Order).where(Order.show_id == show.id).values(fee_paise=0, total_paise=0)
    )
    return show


async def open_door(db: AsyncSession, settings: Settings, now: datetime, *, reset: bool) -> Door:
    await db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": LOCK})
    biz = await business(db)
    screen = await _screen(db, biz)
    show = await db.scalar(
        select(Show).where(Show.screen_id == screen.id, Show.ends_at > now + timedelta(minutes=20))
    )
    if show is None:
        show = await _new_show(db, screen, now)
    else:
        last = await db.scalar(
            select(func.max(Ticket.checked_in_at)).where(Ticket.show_id == show.id)
        )
        if reset or (last is not None and last < now - IDLE):
            await db.execute(
                update(Ticket).where(Ticket.show_id == show.id).values(checked_in_at=None)
            )
            await db.execute(delete(Checkin).where(Checkin.show_id == show.id))
    await db.commit()
    rows = (
        await db.execute(
            select(Ticket, Seat)
            .join(Seat, Seat.id == Ticket.seat_id)
            .where(Ticket.show_id == show.id)
            .order_by(Seat.y, Seat.x)
        )
    ).tuples()
    exp = tokens.expiry_for(show.ends_at)
    door = [
        DoorTicket(seat_label(s.row_label, s.number), tokens.sign(settings, t.id, show.id, exp))
        for t, s in rows
    ]
    film = await db.get(Film, show.film_id)
    scanned = await db.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(Ticket.show_id == show.id, Ticket.checked_in_at.is_not(None))
    )
    return Door(show=show, film=film.title if film else "", tickets=door, scanned=int(scanned or 0))
