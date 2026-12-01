"""The waitlist for sold-out shows (A2, flow 6).

A customer joins a show whose every free seat is sold, blocked or held, asking for N seats.
When N seats free up, the first in line gets them as an **offer**: a real hold in Redis under
the holder `wl:{entry}`, exclusive for the hold time (10 minutes), so nobody browsing can take
them. The customer **claims** it (the hold moves to their own `fr_sid`, keeping its deadline)
and checks out as usual; an offer nobody claims lapses with its hold and the seats go to the
next in line.

No cron: `offer_next` runs whenever seats may have come free or someone looks — a release, a
refund, an unblock, a read of the seat map, a hold attempt, the waitlist reads. It lapses
offers past their deadline, then offers in strict queue order while seats fit, under the
per-show lock (`shows.show_lock`), so two calls never offer one entry twice; the hold script
is all-or-none, so two offers never share a seat. Seats in an order still being paid for are
never offered (that payment may still land on them).

The offer shows in the app first (the seat map and My tickets); an email goes through the
outbox too, and is recorded as `not_sent` where SMTP is off. So an offer's 10 minutes start when
its customer first sees it (`offer_seen_at`): until then the seats wait for them, held, for up
to `offer_wait_seconds` (2 hours, never past the start), then go to the next in line. A seat map
open on the live stream lets the line in when a hold lapses, so it never shows such a seat free.

A cancelled show closes its line (`cancelled`): offers end, Claim is refused, and everyone in
line sees it on My tickets (and gets an email where SMTP is on).

shortcut: an offer is made on the next request that touches the show; with nobody looking, a
lapsed hold waits for the next visitor. Upgrade with a scheduled sweep if waits matter.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import session_factory
from app.errors import ApiError
from app.models import (
    Business,
    Cinema,
    Film,
    Order,
    OrderSeat,
    Screen,
    Seat,
    Show,
    ShowPrice,
    User,
    WaitlistEntry,
)
from app.models.enums import BusinessStatus, FilmStatus, OrderStatus, ShowStatus
from app.schemas.v3 import Claimed, ShowWaitlist, WaitlistOut
from app.services import holds, outbox, push
from app.services.auth import is_demo
from app.services.demo import DEMO_BUSINESS, centre_pair
from app.services.mail import Mailer, mailer_for
from app.services.orders import PAY_WINDOW, seat_label, show_out
from app.services.schedules import IST, _Batch, booker_ids
from app.services.shows import load, parse_id, show_lock, taken_seats

log = logging.getLogger(__name__)

LIVE = ("waiting", "offered")


def holder(entry_id: uuid.UUID) -> str:
    return f"wl:{entry_id}"


async def _gone(db: AsyncSession, redis: Redis | None, show: Show, now: datetime) -> set[str]:
    """Seats nobody new can have: sold, blocked, held, or in an order still being paid."""
    sold, blocked = await taken_seats(db, show.id)
    live = await holds.snapshot(redis, show.id, None, now=now)
    paying = await db.scalars(
        select(OrderSeat.seat_id)
        .join(Order, Order.id == OrderSeat.order_id)
        .where(
            Order.show_id == show.id,
            Order.status == OrderStatus.PENDING,
            Order.created_at > now - PAY_WINDOW,
        )
    )
    return set(sold) | set(blocked) | {h.seat_id for h in live.others} | {str(s) for s in paying}


def _pick(screen: Screen, tiers: list[str], gone: set[str], n: int) -> list[str] | None:
    """`n` seats side by side in the cheapest tier that has them, else any `n` free seats."""
    for tier in tiers:
        if run := centre_pair(screen, tier, gone, n):
            return run
    free = [
        s["id"]
        for section in screen.layout["sections"]
        if section["tier"] in tiers
        for row in section["rows"]
        for s in row["seats"]
        if s["id"] not in gone
    ]
    return free[:n] if len(free) >= n else None


async def _lapse(db: AsyncSession, show_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        update(WaitlistEntry)
        .where(
            WaitlistEntry.show_id == show_id,
            WaitlistEntry.status == "offered",
            WaitlistEntry.offered_until <= now,
        )
        .values(status="lapsed")
    )


async def offer_next(
    app: FastAPI, db: AsyncSession, redis: Redis | None, show_id: uuid.UUID, *, now: datetime
) -> list[WaitlistEntry]:
    """Lapse stale offers, then offer freed seats in queue order. Returns the new offers."""
    if redis is None:
        return []
    if not await db.scalar(
        select(exists().where(WaitlistEntry.show_id == show_id, WaitlistEntry.status.in_(LIVE)))
    ):
        return []
    show, _, screen, _ = await load(db, show_id, now)  # open shows only
    await show_lock(db, show.id)
    await _lapse(db, show.id, now)
    queue = list(
        await db.scalars(
            select(WaitlistEntry)
            .where(WaitlistEntry.show_id == show.id, WaitlistEntry.status == "waiting")
            .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
            .execution_options(populate_existing=True)
        )
    )
    offered: list[WaitlistEntry] = []
    if queue:
        on_sale = set(
            await db.scalars(select(ShowPrice.tier_key).where(ShowPrice.show_id == show.id))
        )
        tiers = [t["key"] for t in screen.tiers if t["key"] in on_sale]
        gone = await _gone(db, redis, show, now)
        settings = app.state.settings
        until_start = int((show.starts_at - now).total_seconds())
        wait = max(settings.hold_ttl_seconds, min(settings.offer_wait_seconds, until_start))
        for entry in queue:  # strict order: whoever doesn't fit waits, and everyone after
            seats = _pick(screen, tiers, gone, entry.seats)
            if seats is None:
                break
            try:
                granted = await holds.acquire(
                    redis, show.id, holder(entry.id), seats, ttl_seconds=wait, now=datetime.now(UTC)
                )  # the clock at the hold, so `offered_until` never runs ahead of Redis
            except ApiError:
                break  # a seat went in between: the next call tries again
            entry.status, entry.offered_until, entry.offered_seats, entry.offer_seen_at = (
                "offered", granted.expires_at, seats, None,
            )  # fmt: skip
            gone |= set(seats)
            offered.append(entry)
    await db.commit()
    if offered:
        await _mail_offers(app, db, offered, now)
    return offered


async def nudge(
    app: FastAPI, db: AsyncSession, redis: Redis | None, show_id: uuid.UUID | str, *,
    now: datetime,
) -> None:  # fmt: skip
    """`offer_next` for callers whose own work is done (or not started): never fails them, and
    runs in a session of its own, so the caller's session and objects are untouched. The cheap
    "anyone in line?" read is the only thing it does on the caller's session."""
    try:
        sid = parse_id(show_id)
    except ApiError:
        return
    live = exists().where(WaitlistEntry.show_id == sid, WaitlistEntry.status.in_(LIVE))
    if redis is None or not await db.scalar(select(live)):
        return
    factory = getattr(app.state, "session_factory", None) or session_factory(app.state.settings)
    async with factory() as own:
        try:
            await offer_next(app, own, redis, sid, now=now)
        except ApiError:
            pass  # the show closed or Redis is down: no offers to make
        except Exception:
            log.exception("waitlist offers failed for show %s", sid)


async def _mail_offers(
    app: FastAPI, db: AsyncSession, offered: list[WaitlistEntry], now: datetime
) -> None:
    web_url = app.state.settings.web_url.rstrip("/")
    minutes = app.state.settings.hold_ttl_seconds // 60
    rows = []
    for entry in offered:
        user = await db.get(User, entry.user_id)
        show, _ = await show_out(db, entry.show_id)
        if user is None:
            continue
        when = show.starts_at.astimezone(IST).strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
        n = entry.seats
        rows.append(
            outbox.queue(
                db,
                to=user.email,
                kind="waitlist_offer",
                order_id=None,
                subject=f"Seats came free for {show.film.title}",
                text=(
                    f"{n} {'seat' if n == 1 else 'seats'} came free for {show.film.title} at "
                    f"{show.cinema.name} on {when}, and they're held for you alone. Open the "
                    f"link and you have {minutes} minutes from then to claim them:\n\n"
                    f"{web_url}/book/{entry.show_id}\n\n"
                    "If you don't open it in time, they go to the next person in line."
                ),
            )  # fmt: skip
        )
    await db.commit()
    for entry in offered:  # v4 M4: the phone first, it's quicker than email
        show, _ = await show_out(db, entry.show_id)
        await push.notify(
            app, db, [entry.user_id], title=f"Seats came free for {show.film.title}",
            body=f"{entry.seats} {'seat' if entry.seats == 1 else 'seats'} held for you. "
            "Open to claim before they go to the next person.",
            path=f"/book/{entry.show_id}",
        )  # fmt: skip
    await outbox.deliver(db, mailer_for(app), [r.id for r in rows], now=now)


async def close_line(db: AsyncSession, show: Show) -> list[WaitlistEntry]:
    """The cinema cancelled `show` (called under its lock, before the cancel commits): everyone
    in line is `cancelled`. Returns them, for `told_cancelled` once the cancel has committed."""
    closed = list(
        await db.scalars(
            select(WaitlistEntry).where(
                WaitlistEntry.show_id == show.id, WaitlistEntry.status.in_(LIVE)
            )
        )
    )
    for entry in closed:
        entry.status = "cancelled"
    return closed


async def told_cancelled(
    db: AsyncSession, redis: Redis | None, mailer: Mailer | None, closed: list[WaitlistEntry],
    *, web_url: str, now: datetime,
) -> None:  # fmt: skip
    """Release the closed offers' seats and email everyone who was in line."""
    if not closed:
        return
    for entry in closed:
        if redis is not None and entry.offered_seats:
            await holds.release(redis, entry.show_id, holder(entry.id), entry.offered_seats)
    show, _ = await show_out(db, closed[0].show_id)
    when = show.starts_at.astimezone(IST).strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
    rows = []
    for entry in closed:
        user = await db.get(User, entry.user_id)
        if user is None:
            continue
        rows.append(
            outbox.queue(
                db,
                to=user.email,
                kind="waitlist_cancelled",
                order_id=None,
                subject=f"{show.film.title} on {when} was cancelled",
                text=(
                    f"{show.cinema.name} cancelled {show.film.title} on {when}, so the waitlist "
                    "for it has closed. You weren't charged anything.\n\n"
                    f"Other showtimes: {web_url.rstrip('/')}/movies/{show.film.slug}/shows"
                ),
            )  # fmt: skip
        )
    await db.commit()
    await outbox.deliver(db, mailer, [r.id for r in rows], now=now)


# --- the customer's side --------------------------------------------------------------------------


async def _free_count(
    db: AsyncSession, redis: Redis | None, show: Show, now: datetime, holder: str | None = None
) -> tuple[int, int]:
    """(seats nobody holds or bought, seats `holder` holds right now)."""
    on_sale = select(ShowPrice.tier_key).where(ShowPrice.show_id == show.id)
    seats = {
        str(s)
        for s in await db.scalars(
            select(Seat.id).where(Seat.screen_id == show.screen_id, Seat.tier_key.in_(on_sale))
        )
    }
    sold, blocked = await taken_seats(db, show.id)
    live = await holds.snapshot(redis, show.id, holder, now=now)
    held = {h.seat_id for h in live.others} | set(live.mine)
    return len(seats - set(sold) - set(blocked) - held), len(live.mine)


async def entry_out(db: AsyncSession, entry: WaitlistEntry) -> WaitlistOut:
    show, _ = await show_out(db, entry.show_id)
    position = None
    if entry.status == "waiting":
        position = 1 + (
            await db.scalar(
                select(func.count())
                .select_from(WaitlistEntry)
                .where(
                    WaitlistEntry.show_id == entry.show_id,
                    WaitlistEntry.status == "waiting",
                    WaitlistEntry.created_at < entry.created_at,
                )
            )
            or 0
        )
    labels: list[str] = []
    if entry.status == "offered" and entry.offered_seats:
        rows = await db.execute(
            select(Seat.row_label, Seat.number)
            .where(Seat.id.in_([uuid.UUID(s) for s in entry.offered_seats]))
            .order_by(Seat.row_label, Seat.number)
        )
        labels = [seat_label(r, n) for r, n in rows.tuples()]
    return WaitlistOut(
        id=entry.id,
        show=show,
        seats=entry.seats,
        status=entry.status,  # type: ignore[arg-type]
        position=position,
        offered_until=entry.offered_until if entry.status == "offered" else None,
        offered_seats=labels,
        offered_seat_ids=list(entry.offered_seats or []) if entry.status == "offered" else [],
    )


async def _seen(
    app: FastAPI, db: AsyncSession, redis: Redis | None, entry: WaitlistEntry, now: datetime
) -> WaitlistEntry:
    """The customer is looking at their offer: its 10 minutes start now (once)."""
    if entry.status != "offered" or entry.offer_seen_at is not None or redis is None:
        return entry
    expires = await holds.restart(
        redis, entry.show_id, holder(entry.id), entry.offered_seats or [],
        ttl_seconds=app.state.settings.hold_ttl_seconds, now=datetime.now(UTC),
    )  # fmt: skip
    if expires is None:  # lapsed in between: the next read hands it on
        return entry
    entry.offer_seen_at, entry.offered_until = now, expires
    await db.commit()
    return entry


async def _mine(db: AsyncSession, show_id: uuid.UUID, user_id: uuid.UUID) -> WaitlistEntry | None:
    return await db.scalar(
        select(WaitlistEntry).where(
            WaitlistEntry.show_id == show_id,
            WaitlistEntry.user_id == user_id,
            WaitlistEntry.status.in_(LIVE),
        )
    )


async def show_waitlist(
    app: FastAPI, db: AsyncSession, redis: Redis | None, show_id: str, user: User | None,
    *, holder: str | None, now: datetime,
) -> ShowWaitlist:  # fmt: skip
    show, _, _, _ = await load(db, show_id, now)
    await nudge(app, db, redis, show.id, now=now)
    waiting = await db.scalar(
        select(func.count())
        .select_from(WaitlistEntry)
        .where(WaitlistEntry.show_id == show.id, WaitlistEntry.status == "waiting")
    )
    mine = await _mine(db, show.id, user.id) if user else None
    if mine is not None:
        mine = await _seen(app, db, redis, mine, now)
    free, mine_held = await _free_count(db, redis, show, now, holder)
    return ShowWaitlist(
        can_join=redis is not None and free == 0 and not mine_held,  # holding seats: book them
        waiting=waiting or 0,
        mine=await entry_out(db, mine) if mine else None,
    )


async def join(
    app: FastAPI, db: AsyncSession, redis: Redis | None, show_id: str, user: User, seats: int,
    *, holder: str | None, now: datetime,
) -> WaitlistOut:  # fmt: skip
    """Join, or the place already held (idempotent). 409 `seats_available` while the map has
    enough free seats to just book."""
    show, _, _, _ = await load(db, show_id, now)
    sid, uid = show.id, user.id  # plain values: a rollback below expires the objects
    if (found := await _mine(db, sid, uid)) is not None:
        return await entry_out(db, await _seen(app, db, redis, found, now))
    if is_demo(user) and sid != getattr(await _demo_show(db, now), "id", None):
        # Anyone can be the demo customer: it waits for its own show, never ahead of real people.
        raise ApiError(
            "demo_waitlist",
            "The demo account can only join its own sold-out show's waitlist. Sign in with "
            "your email to join this one.",
            status=403,
        )
    if redis is None:
        raise ApiError("unavailable", "The waitlist is unavailable right now. Try again shortly.")
    free, mine_held = await _free_count(db, redis, show, now, holder)
    if free >= seats or mine_held:
        raise ApiError(
            "seats_available", "There are seats free for this show. Pick them on the map.",
            status=409,
        )  # fmt: skip
    entry = WaitlistEntry(show_id=show.id, user_id=user.id, seats=seats)
    db.add(entry)
    try:
        await db.commit()
    except IntegrityError:  # a double tap: the first one's entry
        await db.rollback()
        entry = await _mine(db, sid, uid)  # type: ignore[assignment]
        assert entry is not None
    await nudge(app, db, redis, show.id, now=now)  # seats may have freed since the read above
    await db.refresh(entry)
    return await entry_out(db, entry)


async def _own(db: AsyncSession, entry_id: str, user: User) -> WaitlistEntry:
    entry = await db.scalar(
        select(WaitlistEntry)
        .where(WaitlistEntry.id == parse_id(entry_id, "waitlist place"))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if entry is None or entry.user_id != user.id:
        raise ApiError("not_found", "No such waitlist place")
    return entry


async def claim(
    app: FastAPI, db: AsyncSession, redis: Redis, entry_id: str, user: User, *, to: str,
    net: str, now: datetime,
) -> Claimed:  # fmt: skip
    """The offered seats become the customer's own hold (`to`), with the time left on the offer."""
    entry = await _own(db, entry_id, user)
    await load(db, entry.show_id, now)  # 410 once the show has started or was cancelled
    entry = await _seen(app, db, redis, entry, now)  # claimed unseen: the 10 minutes from now
    entry = await _own(db, entry_id, user)  # locked again: `_seen` may have committed
    seats = entry.offered_seats or []
    live = entry.status == "offered" and entry.offered_until and entry.offered_until > now
    moved = (
        await holds.transfer(redis, entry.show_id, holder(entry.id), to, seats, net) if live else 0
    )
    if moved < 0:
        await db.commit()
        raise ApiError(
            "holding_seats", "Let go of the seats you're holding for this show first, then claim.",
            status=409,
        )  # fmt: skip
    if not moved:
        if entry.status == "offered":
            entry.status = "lapsed"
        await db.commit()
        raise ApiError(
            "offer_lapsed", "This offer has ended: the seats went to the next person in line.",
            status=410,
        )  # fmt: skip
    entry.status = "claimed"
    expires = entry.offered_until
    await db.commit()
    assert expires is not None
    return Claimed(show_id=entry.show_id, seat_ids=seats, expires_at=expires)


async def leave(
    app: FastAPI, db: AsyncSession, redis: Redis | None, entry_id: str, user: User,
    *, now: datetime,
) -> None:  # fmt: skip
    entry = await _own(db, entry_id, user)
    if entry.status not in LIVE:
        await db.commit()
        return
    offered = entry.status == "offered"
    entry.status = "left"
    await db.commit()
    if offered and redis is not None and entry.offered_seats:
        await holds.release(redis, entry.show_id, holder(entry.id), entry.offered_seats)
        await nudge(app, db, redis, entry.show_id, now=now)


async def my_waitlist(
    app: FastAPI, db: AsyncSession, redis: Redis | None, user: User, *, now: datetime
) -> list[WaitlistOut]:
    """The customer's live places in line for shows still to come, offers first, and the lines
    a cancelled show closed (so they hear it here)."""
    live = (WaitlistEntry.status.in_(LIVE)) & (Show.status == ShowStatus.SCHEDULED)
    shows = list(
        await db.scalars(
            select(WaitlistEntry.show_id)
            .join(Show, Show.id == WaitlistEntry.show_id)
            .where(WaitlistEntry.user_id == user.id, live, Show.starts_at > now)
            .distinct()
        )
    )
    for show_id in shows:
        await nudge(app, db, redis, show_id, now=now)
    entries = list(
        await db.scalars(
            select(WaitlistEntry)
            .join(Show, Show.id == WaitlistEntry.show_id)
            .where(
                WaitlistEntry.user_id == user.id,
                live | (WaitlistEntry.status == "cancelled"),
                Show.starts_at > now,
            )
            .order_by(Show.starts_at)
            .execution_options(populate_existing=True)
        )
    )
    entries.sort(key=lambda e: e.status != "offered")  # offers first, then by start
    return [await entry_out(db, await _seen(app, db, redis, e, now)) for e in entries]


# --- the demo ---------------------------------------------------------------------------------

DEMO_SEATS = 2


async def _demo_show(db: AsyncSession, now: datetime) -> Show | None:
    """The demo's sold-out show: the next evening show on Orbit's Screen 2, a day or more out."""
    for show in await db.scalars(
        select(Show)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .join(Business, Business.id == Cinema.business_id)
        .join(Film, Film.id == Show.film_id)
        .where(
            Business.slug == DEMO_BUSINESS,
            Business.status == BusinessStatus.VERIFIED,
            Screen.name == "Screen 2",
            Film.status == FilmStatus.NOW_SHOWING,
            Show.status == ShowStatus.SCHEDULED,
            Show.starts_at > now + timedelta(hours=20),
            Show.starts_at < now + timedelta(days=4),
        )
        .order_by(Show.starts_at)
    ):
        if show.starts_at.astimezone(IST).hour >= 17:
            return show
    return None


async def ensure_demo(
    app: FastAPI | None, db: AsyncSession, redis: Redis | None, customer: User, *, now: datetime
) -> None:
    """Keep the one-click demo customer first in line for a sold-out show, with an offer to
    claim each time they sign in: the show is topped up to sold out with fictional bookers, one
    booker's order "cancels" (seeded data only), and the line offers those seats to the demo.
    Seeded bookers wait behind. Touches demo and seeded data only."""
    show = await _demo_show(db, now)
    bookers = await booker_ids(db)
    if show is None or not bookers:
        return
    screen = await db.get(Screen, show.screen_id)
    assert screen is not None
    await show_lock(db, show.id)
    await _lapse(db, show.id, now)  # a visitor's unclaimed offer has ended: offer the next one
    prices = {
        p.tier_key: p.price_paise
        for p in await db.scalars(select(ShowPrice).where(ShowPrice.show_id == show.id))
    }
    gone = await _gone(db, redis, show, now)
    batch = _Batch(show.id)
    for i, (seat, tier) in enumerate(
        (s["id"], sec["tier"])
        for sec in screen.layout["sections"]
        if sec["tier"] in prices
        for row in sec["rows"]
        for s in row["seats"]
        if s["id"] not in gone
    ):
        booker = bookers[i % len(bookers)]
        batch.order([seat], tier, prices[tier], booker, now - timedelta(hours=i % 30 + 1))
    await batch.insert(db)

    entry = await _mine(db, show.id, customer.id)
    if entry is None:
        entry = WaitlistEntry(
            show_id=show.id, user_id=customer.id, seats=DEMO_SEATS, created_at=show.created_at
        )
        db.add(entry)
        line = set(
            await db.scalars(select(WaitlistEntry.user_id).where(WaitlistEntry.show_id == show.id))
        )
        for n, booker in enumerate(b for b in bookers[:3] if b not in line):
            db.add(
                WaitlistEntry(
                    show_id=show.id, user_id=booker, seats=1 + n % 2,
                    created_at=show.created_at + timedelta(minutes=5 * (n + 1)),
                )
            )  # fmt: skip
    await db.commit()
    await holds.clear_sold(redis, show.id, [str(r["seat_id"]) for r in batch.tickets])
    if app is None or redis is None or entry.status != "waiting":
        return
    # Fictional bookers cancel a pair (one order of two, or two of one): the demo, first in
    # line, is offered exactly those seats.
    for size, take in ((DEMO_SEATS, 1), (1, DEMO_SEATS)):
        ids = list(
            await db.scalars(
                select(Order.id)
                .join(OrderSeat, OrderSeat.order_id == Order.id)
                .where(Order.show_id == show.id, Order.status == OrderStatus.PAID)
                .where(Order.sid.like("seed-%"))
                .group_by(Order.id)
                .having(func.count(OrderSeat.seat_id) == size)
                .order_by(Order.id)
                .limit(take)
            )
        )
        if len(ids) == take:
            await show_lock(db, show.id)  # held until offer_next commits: nobody browsing gets them
            await db.execute(delete(Order).where(Order.id.in_(ids)))
            break
    show_id = show.id
    await offer_next(app, db, redis, show_id, now=now)
    await db.commit()
    await holds.announce(redis, show_id, "s")
