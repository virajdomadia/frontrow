"""Three weeks of the past for the demo marketplace (v3): shows that already played at every
verified seeded cinema, sold the way a hall fills (good seats first), mostly scanned in at the
door, the fictional bookers' reviews of what they watched, and a payout ledger with every closed
week but the last marked paid. The owner's reports, payouts
and seat heatmap, the staff's payout ledger and the movie pages' ratings read from them.

Made once per schedule (a schedule with past shows is skipped), so re-running the seed adds
nothing; `materialise` never cleans these orders up (their `sid` starts `hist-`).
"""

from __future__ import annotations

import hashlib
import random
import uuid
from datetime import datetime, time, timedelta

from sqlalchemy import func, insert, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Business,
    Cinema,
    Film,
    Order,
    Payout,
    Review,
    Screen,
    Show,
    ShowPrice,
    ShowSchedule,
    Ticket,
)
from app.models.enums import BusinessStatus, OrderChannel, ShowStatus
from app.services.schedules import (
    IST,
    at_ist,
    booker_ids,
    ends,
    ist_today,
    sell_scattered,
)

DAYS = 21
NO_SHOW = 0.08  # bought a ticket, never came: not scanned in, can't review
COUNTER = 0.07  # walk-ins paying cash at the box office

# Short, generic, our own words: nothing claimed about the real films' plots.
WORDS = {
    5: [
        "Goosebumps in the interval block. Watch it on the biggest screen you can.",
        "Went with my parents and all three of us loved it. Worth every rupee.",
        "The background score in Dolby Atmos is something else. Going again this weekend.",
        "Paisa vasool. The whole hall clapped at the end.",
        "Best film I've seen in a theatre this year.",
        "Took the whole family, even my grandmother stayed awake for all of it.",
        "Booked the recliners for my birthday. No regrets at all.",
        "Watched it twice in one week. Second time was even better.",
    ],
    4: [
        "Really good, a little long in the second half but the ending makes up for it.",
        "Solid performances all round. The recliners helped with the runtime!",
        "Enjoyed it a lot. Would have been a 5 with a tighter edit.",
        "Great first half, songs are already on repeat.",
        "Very well made. The interval point is the best part.",
        "Good watch on a Friday night. The hall was packed.",
        "Liked it, though the climax felt a bit rushed.",
        "Strong cast, worth it for the big screen alone.",
    ],
    3: [
        "Good in parts. Worth a watch once, maybe not twice.",
        "Visuals are great, story felt stretched.",
        "Decent weekend watch with friends.",
    ],
    2: [
        "Expected more after all the hype. Too slow for me.",
        "The interval came as a relief, honestly.",
    ],
    1: ["Not for me. Walked out tired."],
}
# Weights of 1..5 stars: most films land around 4.
STARS = [1, 2, 3, 4, 5]
WEIGHTS = [0.04, 0.07, 0.17, 0.37, 0.35]


async def history(db: AsyncSession, *, now: datetime) -> dict[str, int]:
    bookers = await booker_ids(db)
    if not bookers:
        return {"past_shows": 0, "reviews": 0}
    today = ist_today(now)
    rows = await db.execute(
        select(ShowSchedule, Screen, Film)
        .join(Screen, Screen.id == ShowSchedule.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .join(Business, Business.id == Cinema.business_id)
        .join(Film, Film.id == ShowSchedule.film_id)
        .where(
            Business.status == BusinessStatus.VERIFIED,
            ShowSchedule.seed_fill.is_not(None),
            Film.release_date < today,
        )
        .order_by(ShowSchedule.id)
    )
    first_day = datetime.combine(today, datetime.min.time(), IST)
    made = 0
    for schedule, screen, film in rows.tuples():
        if await db.scalar(
            select(Show.id)
            .where(Show.schedule_id == schedule.id, Show.starts_at < first_day)
            .limit(1)
        ):
            continue  # this schedule's past is already there
        for back in range(DAYS, 0, -1):
            day = today - timedelta(days=back)
            if day < film.release_date or day.weekday() not in schedule.days_of_week:
                continue
            for t in schedule.times:
                made += await _past_show(db, schedule, screen, film, at_ist(day, t), bookers)
        await db.commit()
    reviews = await _reviews(db, now)
    await db.commit()
    return {"past_shows": made, "reviews": reviews, "payouts": await ledger(db, now)}


async def ledger(db: AsyncSession, now: datetime) -> int:
    """Staff have paid every closed week but the last one, so the ledger shows both paid
    weeks and one still due. Only weeks not in the ledger yet are added, and only for the
    seeded businesses: a real cinema's weeks are paid by staff, never by a reseed."""
    from app.seed.content import BUSINESSES
    from app.services.money import WEEKS, _weeks, monday

    last = monday(ist_today(now)) - timedelta(weeks=1)
    first = last - timedelta(weeks=WEEKS - 2)
    seeded = list(
        await db.scalars(select(Business.id).where(Business.slug.in_([b.slug for b in BUSINESSES])))
    )
    rows = [
        {
            "id": uuid.uuid4(),
            "business_id": business,
            "week_start": week,
            "sales_paise": sales,
            "fee_paise": fee,
            "owed_paise": sales - fee,
            "paid_at": at_ist(week + timedelta(days=9), time(11, 30)),
        }  # fmt: skip
        for (business, week), (_, _, sales, fee, _) in (
            await _weeks(db, seeded, first, last - timedelta(weeks=1))
        ).items()
        if sales > fee
    ]
    if not rows:
        return 0
    made = await db.execute(
        pg_insert(Payout).values(rows).on_conflict_do_nothing().returning(Payout.id)
    )
    await db.commit()
    return len(made.all())


async def _past_show(
    db: AsyncSession,
    schedule: ShowSchedule,
    screen: Screen,
    film: Film,
    starts: datetime,
    bookers: list[uuid.UUID],
) -> int:
    rng = random.Random(hashlib.sha256(f"hist{screen.id}{starts}".encode()).digest())
    show = Show(
        id=uuid.uuid4(),
        schedule_id=schedule.id,
        screen_id=screen.id,
        film_id=film.id,
        language=schedule.language,
        format=schedule.format,
        starts_at=starts,
        ends_at=ends(starts, film.runtime_min),
        status=ShowStatus.SCHEDULED,
    )
    db.add(show)
    await db.flush()
    await db.execute(
        insert(ShowPrice),
        [
            {"show_id": show.id, "tier_key": k, "price_paise": int(p)}
            for k, p in schedule.prices.items()
        ],
    )
    weekend = 1.25 if starts.astimezone(IST).weekday() >= 4 else 1.0
    opening = 1.3 if (starts.astimezone(IST).date() - film.release_date).days < 4 else 1.0
    fill = min((schedule.seed_fill or 0.4) * 1.4 * weekend * opening * rng.uniform(0.75, 1.2), 0.96)
    await sell_scattered(
        db, show.id, screen, schedule.prices, fill, bookers, rng,
        now=starts - timedelta(minutes=20), sid="hist",
    )  # fmt: skip
    # Scanned in at the door, a few minutes before the start, except the odd no-show order.
    orders = list(await db.scalars(select(Order.id).where(Order.show_id == show.id)))
    walk_ins = [o for o in orders if rng.random() < COUNTER]
    if walk_ins:  # bought at the box office: cash, no fee
        await db.execute(
            update(Order)
            .where(Order.id.in_(walk_ins))
            .values(
                channel=OrderChannel.COUNTER, fee_paise=0, total_paise=Order.subtotal_paise,
                payment_method="Cash at the counter",
            )
        )  # fmt: skip
    came = [o for o in orders if rng.random() > NO_SHOW]
    if came:
        await db.execute(
            update(Ticket)
            .where(Ticket.order_id.in_(came))
            .values(
                checked_in_at=literal(starts)
                - func.make_interval(0, 0, 0, 0, 0, 0, 120 + func.random() * 1980)
            )
        )
    return 1


async def _reviews(db: AsyncSession, now: datetime) -> int:
    """About a third of the bookers who watched a film (scanned in) review it, once, after one
    of their visits."""
    seen = await db.execute(
        select(Show.film_id, Ticket.user_id, Ticket.id, Ticket.checked_in_at)
        .join(Show, Show.id == Ticket.show_id)
        .join(Order, Order.id == Ticket.order_id)
        .where(
            Order.sid.like("hist-%"),
            Order.channel == OrderChannel.ONLINE,
            Ticket.checked_in_at.is_not(None),
        )
        .order_by(Ticket.checked_in_at, Ticket.id)
    )
    first: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[uuid.UUID, datetime]]] = {}
    for film_id, user_id, ticket_id, at in seen.tuples():
        first.setdefault((film_id, user_id), []).append((ticket_id, at or now))
    done = {(f, u) for f, u in (await db.execute(select(Review.film_id, Review.user_id))).tuples()}
    rows = []
    for (film_id, user_id), watched in sorted(first.items()):
        if (film_id, user_id) in done:
            continue
        rng = random.Random(f"{film_id}{user_id}")
        ticket_id, at = rng.choice(watched)  # any visit, so reviews spread over the weeks
        if rng.random() > 0.35:
            continue
        stars = rng.choices(STARS, WEIGHTS)[0]
        rows.append(
            {
                "id": uuid.uuid4(),
                "film_id": film_id,
                "user_id": user_id,
                "ticket_id": ticket_id,
                "rating": stars,
                "body": rng.choice(WORDS[stars]) if rng.random() < 0.8 else None,
                "created_at": min(at + timedelta(hours=rng.randint(3, 30)), now),
            }
        )
    if rows:
        await db.execute(insert(Review), rows)
    return len(rows)
