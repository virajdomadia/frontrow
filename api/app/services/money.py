"""The owner's money side (v3): sales reports (A3), the weekly payout ledger (A4) and the seat
heatmap (A5).

**Sales** are ticket sales before Frontrow's fee (`orders.subtotal_paise`), online and at the
counter, the same number as the Today board and the staff marketplace. Paid orders only: a
refund takes its order back out. A sale belongs to the IST day it was paid.

**Payouts** are a ledger only (no money moves). A week is Monday to Sunday, IST, by when the
order was paid. Frontrow collected the online orders, so the statement is: collected online
(`total_paise`, what customers paid) minus Frontrow's fee (`fee_paise`) = owed to the cinema,
to the paisa. Counter sales are shown beside it: that cash is already at the box office. Staff
mark a closed week paid; the statement is frozen into `payouts` at that moment.

A refund after its week was paid is clawed back: it comes off the statement of the week the
refund was made (always still open then) as its own line, "Refund after payout, week of ...".
A closed week that ends up short (more clawed back than it earned) is `carried`: the shortfall
is a line on the next week. So everything ever marked paid adds up to what the cinema kept.
shortcut: a shortfall is carried within the six weeks shown; one older than that (six straight
weeks of refunds beyond sales) is dropped. Carry it in `payouts` if that can ever happen.

**Heatmap**: for every seat of a screen, how early it sells across the shows that played in
the last 30 days: each sale's place in its show's order of sales (by `paid_at`, 0 = first, 1 =
last), and a seat's heat is the average of (1 − place) over all those shows, unsold counting 0.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import (
    Business,
    Cinema,
    Film,
    Order,
    OrderSeat,
    Payout,
    Screen,
    Show,
    StaffAction,
    Ticket,
    User,
)
from app.models.enums import BusinessStatus, OrderChannel, OrderStatus, ShowStatus
from app.schemas.v3 import (
    Heatmap,
    HeatSeat,
    OwnerWeek,
    PayoutLine,
    ReportRow,
    SalesReport,
    StaffPayoutRow,
    StaffPayouts,
)
from app.services.owner import csv_safe
from app.services.schedules import IST, at_ist, ist_today

MAX_DAYS = 92
FIRST_DAY = date(2020, 1, 1)  # long before any sale, and far from date overflow (a 500)
WEEKS = 6
HEAT_DAYS = 30


def _ist_day():  # type: ignore[no-untyped-def]
    return cast(func.timezone("Asia/Kolkata", Order.paid_at), Date)


def _seats():  # type: ignore[no-untyped-def]
    return (
        select(func.count())
        .select_from(OrderSeat)
        .where(OrderSeat.order_id == Order.id)
        .correlate(Order)
        .scalar_subquery()
    )


# --- A3: sales reports ----------------------------------------------------------------------------


async def report(
    db: AsyncSession, business: Business, *, start: date | None, end: date | None, by: str,
    now: datetime,
) -> SalesReport:  # fmt: skip
    today = ist_today(now)
    end = end or today
    start = start or end - timedelta(days=6)
    problem = (
        ("from", f"Pick a start on or after {FIRST_DAY.day} {FIRST_DAY:%b %Y}")
        if start < FIRST_DAY
        else ("to", "The end date can't be after today") if end > today + timedelta(days=1)
        else ("to", "The end date is before the start date") if start > end
        else ("from", f"Pick a range of up to {MAX_DAYS} days")
        if (end - start).days >= MAX_DAYS
        else None
    )  # fmt: skip
    if problem:
        raise ApiError("validation", problem[1], details={"fields": {problem[0]: problem[1]}})
    day = _ist_day()
    key = {
        "film": (Film.id, Film.title),
        "show": (Show.id, Film.title, Show.starts_at, Screen.name, Cinema.name),
        "day": (day,),
    }[by]
    rows = await db.execute(
        select(
            *key,
            func.count(Order.id),
            func.coalesce(func.sum(_seats()), 0),
            func.coalesce(func.sum(Order.subtotal_paise), 0),
            func.coalesce(func.sum(Order.fee_paise), 0),
            func.coalesce(
                func.sum(Order.subtotal_paise).filter(Order.channel == OrderChannel.COUNTER), 0
            ),
        )
        .select_from(Order)
        .join(Show, Show.id == Order.show_id)
        .join(Film, Film.id == Show.film_id)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .where(
            Cinema.business_id == business.id,
            Order.status == OrderStatus.PAID,
            Order.paid_at >= at_ist(start, time.min),
            Order.paid_at < at_ist(end + timedelta(days=1), time.min),
        )
        .group_by(*key)
    )
    out: list[ReportRow] = []
    for r in rows.tuples():
        *k, orders, tickets, sales, fee, counter = r
        if by == "film":
            label, sort = k[1], k[1]
        elif by == "show":
            starts = k[2].astimezone(IST)
            label = f"{k[1]} · {starts:%a %d %b, %I:%M %p} · {k[4]} · {k[3]}".replace(" 0", " ")
            sort = k[2].isoformat()
        else:
            label, sort = f"{k[0]:%a %d %b %Y}", k[0].isoformat()
        out.append(
            ReportRow(
                key=str(k[0]), label=label, orders=orders, tickets=int(tickets),
                sales_paise=int(sales), fee_paise=int(fee), counter_paise=int(counter), sort=sort,
            )
        )  # fmt: skip
    out.sort(key=lambda r: (-r.sales_paise, r.label) if by == "film" else (r.sort,))
    return SalesReport(
        by=by,  # type: ignore[arg-type]
        start=start,
        end=end,
        rows=out,
        orders=sum(r.orders for r in out),
        tickets=sum(r.tickets for r in out),
        sales_paise=sum(r.sales_paise for r in out),
        fee_paise=sum(r.fee_paise for r in out),
        counter_paise=sum(r.counter_paise for r in out),
    )


def report_csv(data: SalesReport) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([data.by, "orders", "tickets", "sales_inr", "counter_inr", "frontrow_fee_inr"])
    for r in data.rows:
        w.writerow(
            [csv_safe(r.label), r.orders, r.tickets, f"{r.sales_paise / 100:.2f}",
             f"{r.counter_paise / 100:.2f}", f"{r.fee_paise / 100:.2f}"]
        )  # fmt: skip
    w.writerow(
        ["Total", data.orders, data.tickets, f"{data.sales_paise / 100:.2f}",
         f"{data.counter_paise / 100:.2f}", f"{data.fee_paise / 100:.2f}"]
    )  # fmt: skip
    return out.getvalue()


# --- A4: payouts ----------------------------------------------------------------------------------


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


async def _weeks(
    db: AsyncSession, business_ids: list[uuid.UUID] | None, first: date, last: date
) -> dict[tuple[uuid.UUID, date], tuple[int, int, int, int, int]]:
    """(business, week) → (online orders, online tickets, collected online, Frontrow fee,
    counter sales)."""
    week = _week(Order.paid_at)
    online = Order.channel == OrderChannel.ONLINE
    # Refunded after its week was paid out: still part of that week (it's clawed back later).
    paid_out = (
        select(Payout.id)
        .where(
            Payout.business_id == Cinema.business_id,
            Payout.week_start == week,
            Payout.paid_at < Order.refunded_at,
        )
        .exists()
    )
    query = (
        select(
            Cinema.business_id,
            week,
            func.count(Order.id).filter(online),
            func.coalesce(func.sum(_seats()).filter(online), 0),
            func.coalesce(func.sum(Order.total_paise).filter(online), 0),
            func.coalesce(func.sum(Order.fee_paise).filter(online), 0),
            func.coalesce(func.sum(Order.subtotal_paise).filter(~online), 0),
        )
        .select_from(Order)
        .join(Show, Show.id == Order.show_id)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .where(
            (Order.status == OrderStatus.PAID)
            | ((Order.status == OrderStatus.REFUNDED) & online & paid_out),
            Order.paid_at >= at_ist(first, time.min),
            Order.paid_at < at_ist(last + timedelta(days=7), time.min),
        )
        .group_by(Cinema.business_id, week)
    )
    if business_ids is not None:
        query = query.where(Cinema.business_id.in_(business_ids))
    return {
        (b, w): (int(n), int(t), int(s), int(f), int(c))
        for b, w, n, t, s, f, c in (await db.execute(query)).tuples()
    }


def _week(at):  # type: ignore[no-untyped-def]
    """The IST Monday of a timestamp column."""
    return cast(func.date_trunc("week", func.timezone("Asia/Kolkata", at)), Date)


def _week_of(d: date) -> str:
    return f"week of {d.day} {d:%b}"


async def _clawbacks(
    db: AsyncSession, business_ids: list[uuid.UUID] | None, first: date, last: date
) -> dict[tuple[uuid.UUID, date], list[PayoutLine]]:
    """(business, week of the refund) -> a line per paid week refunded from: online orders
    refunded after their week was marked paid, at what the cinema was paid for them."""
    refund_week = _week(Order.refunded_at)
    query = (
        select(
            Payout.business_id, refund_week, Payout.week_start,
            func.sum(Order.total_paise - Order.fee_paise),
        )
        .select_from(Order)
        .join(Show, Show.id == Order.show_id)
        .join(Screen, Screen.id == Show.screen_id)
        .join(Cinema, Cinema.id == Screen.cinema_id)
        .join(
            Payout,
            (Payout.business_id == Cinema.business_id)
            & (Payout.week_start == _week(Order.paid_at)),
        )
        .where(
            Order.status == OrderStatus.REFUNDED,
            Order.channel == OrderChannel.ONLINE,
            Order.refunded_at > Payout.paid_at,
            Order.refunded_at >= at_ist(first, time.min),
            Order.refunded_at < at_ist(last + timedelta(days=7), time.min),
        )
        .group_by(Payout.business_id, refund_week, Payout.week_start)
        .order_by(Payout.week_start)
    )  # fmt: skip
    if business_ids is not None:
        query = query.where(Payout.business_id.in_(business_ids))
    out: dict[tuple[uuid.UUID, date], list[PayoutLine]] = {}
    for b, w, paid_week, paise in (await db.execute(query)).tuples():
        line = PayoutLine(label=f"Refund after payout, {_week_of(paid_week)}", paise=-int(paise))
        out.setdefault((b, w), []).append(line)
    return out


async def statements(
    db: AsyncSession, business_ids: list[uuid.UUID] | None, first: date, this: date
) -> dict[tuple[uuid.UUID, date], OwnerWeek]:
    """Every (business, week) from `first` to `this` (the open week) with anything in it:
    sales, fee, the lines taken off (clawbacks, a shortfall carried in) and what's owed."""
    sums = await _weeks(db, business_ids, first, this)
    claws = await _clawbacks(db, business_ids, first, this)
    paid_q = select(Payout).where(Payout.week_start >= first, Payout.week_start <= this)
    if business_ids is not None:
        paid_q = paid_q.where(Payout.business_id.in_(business_ids))
    paid = {(p.business_id, p.week_start): p for p in await db.scalars(paid_q)}
    out: dict[tuple[uuid.UUID, date], OwnerWeek] = {}
    for b in sorted({k[0] for k in (*sums, *claws, *paid)}):
        carry: PayoutLine | None = None  # a closed week's shortfall, for the next week
        w = first
        while w <= this:
            n, t, sales, fee, counter = sums.get((b, w), (0, 0, 0, 0, 0))
            lines = claws.get((b, w), []) + ([carry] if carry else [])
            clawback = -sum(x.paise for x in lines)
            p = paid.get((b, w))
            if p is not None:  # frozen when staff marked it paid
                sales, fee, clawback = p.sales_paise, p.fee_paise, p.clawback_paise
            owed = sales - fee - clawback
            status = (
                "paid" if p else "in_progress" if w == this else "due" if owed > 0
                else "carried" if owed < 0 else "nothing"
            )  # fmt: skip
            carry = (
                PayoutLine(label=f"Carried over from the {_week_of(w)}", paise=owed)
                if status == "carried"
                else None
            )
            if n or counter or lines or p:
                out[(b, w)] = OwnerWeek(
                    week_start=w, week_end=w + timedelta(days=6), orders=n, tickets=t,
                    sales_paise=sales, fee_paise=fee, clawback_paise=clawback, lines=lines,
                    owed_paise=owed, counter_paise=counter, status=status,
                    paid_at=p.paid_at if p else None,
                )  # fmt: skip
            w += timedelta(weeks=1)
    return out


async def owner_payouts(db: AsyncSession, business: Business, now: datetime) -> list[OwnerWeek]:
    this = monday(ist_today(now))
    weeks = await statements(db, [business.id], this - timedelta(weeks=WEEKS - 1), this)
    out = []
    for i in range(WEEKS):
        w = this - timedelta(weeks=i)
        empty = OwnerWeek(
            week_start=w, week_end=w + timedelta(days=6), orders=0, tickets=0, sales_paise=0,
            fee_paise=0, clawback_paise=0, lines=[], owed_paise=0, counter_paise=0,
            status="in_progress" if w == this else "nothing", paid_at=None,
        )  # fmt: skip
        out.append(weeks.get((business.id, w), empty))
    return out


async def staff_payouts(db: AsyncSession, now: datetime) -> StaffPayouts:
    """Every closed week of the last few with money owed or paid, per business."""
    this = monday(ist_today(now))
    weeks = await statements(db, None, this - timedelta(weeks=WEEKS - 1), this)
    names = {
        b.id: b
        for b in await db.scalars(
            select(Business).where(
                Business.status.in_([BusinessStatus.VERIFIED, BusinessStatus.SUSPENDED])
            )
        )
    }
    rows: list[StaffPayoutRow] = []
    for key in sorted(weeks, key=lambda k: (k[1], k[0]), reverse=True):
        business, week = names.get(key[0]), weeks[key]
        if business is None or week.status not in ("due", "paid"):
            continue
        rows.append(
            StaffPayoutRow(
                business_id=business.id, business=business.name,
                suspended=business.status == BusinessStatus.SUSPENDED,
                week_start=week.week_start, week_end=week.week_end, tickets=week.tickets,
                sales_paise=week.sales_paise, fee_paise=week.fee_paise,
                clawback_paise=week.clawback_paise, lines=week.lines, owed_paise=week.owed_paise,
                paid_at=week.paid_at,
            )
        )  # fmt: skip
    due = [r for r in rows if r.paid_at is None]
    return StaffPayouts(
        rows=rows, due_paise=sum(r.owed_paise for r in due), due_weeks=len(due), as_of=now
    )


async def mark_paid(
    db: AsyncSession, staff: User, business_id: uuid.UUID, week_start: date, now: datetime
) -> StaffPayoutRow:
    """Freeze a closed week's statement as paid, once (a second call is a 409)."""
    business = await db.get(Business, business_id)
    if business is None or business.status not in (
        BusinessStatus.VERIFIED,
        BusinessStatus.SUSPENDED,
    ):
        raise ApiError("not_found", "No such business")
    if week_start != monday(week_start):
        raise ApiError(
            "validation", "A payout week starts on a Monday",
            details={"fields": {"week_start": "monday"}},
        )  # fmt: skip
    if week_start + timedelta(days=7) > ist_today(now):
        raise ApiError("week_open", "This week isn't over yet: pay it after Sunday", status=409)
    first = week_start - timedelta(weeks=WEEKS - 1)  # far enough back for a carried shortfall
    week = (await statements(db, [business.id], first, monday(ist_today(now)))).get(
        (business.id, week_start)
    )
    if week is not None and week.status == "paid":
        raise ApiError("already_paid", "That week is already marked paid", status=409)
    if week is None or week.status != "due":
        raise ApiError("nothing_owed", "Nothing is owed for that week", status=409)
    made = await db.scalar(
        insert(Payout)
        .values(
            id=uuid.uuid4(), business_id=business.id, week_start=week_start,
            sales_paise=week.sales_paise, fee_paise=week.fee_paise,
            clawback_paise=week.clawback_paise, owed_paise=week.owed_paise, paid_at=now,
            paid_by=staff.id,
        )
        .on_conflict_do_nothing()
        .returning(Payout.id)
    )  # fmt: skip
    if made is None:
        await db.rollback()
        raise ApiError("already_paid", "That week is already marked paid", status=409)
    db.add(
        StaffAction(
            staff_id=staff.id, action="payout", business_id=business.id,
            note=f"Week of {week_start:%d %b %Y}: Rs {week.owed_paise / 100:,.2f} marked paid",
        )
    )  # fmt: skip
    await db.commit()
    return StaffPayoutRow(
        business_id=business.id, business=business.name,
        suspended=business.status == BusinessStatus.SUSPENDED, week_start=week_start,
        week_end=week.week_end, tickets=week.tickets, sales_paise=week.sales_paise,
        fee_paise=week.fee_paise, clawback_paise=week.clawback_paise, lines=week.lines,
        owed_paise=week.owed_paise, paid_at=now,
    )  # fmt: skip


# --- A5: seat heatmap -----------------------------------------------------------------------------


async def heatmap(db: AsyncSession, screen: Screen, now: datetime) -> Heatmap:
    since = now - timedelta(days=HEAT_DAYS)
    played = (
        Show.screen_id == screen.id,
        Show.status == ShowStatus.SCHEDULED,
        Show.starts_at < now,
        Show.starts_at >= since,
    )
    shows = await db.scalar(select(func.count()).select_from(Show).where(*played)) or 0
    place = (
        func.percent_rank()
        .over(partition_by=Ticket.show_id, order_by=(Order.paid_at, Order.id))
        .label("place")
    )
    ranked = (
        select(Ticket.seat_id, place)
        .join(Order, Order.id == Ticket.order_id)
        .join(Show, Show.id == Ticket.show_id)
        .where(*played, Order.status == OrderStatus.PAID)
        .subquery()
    )
    rows = await db.execute(
        select(ranked.c.seat_id, func.count(), func.sum(1 - ranked.c.place)).group_by(
            ranked.c.seat_id
        )
    )
    seats = [
        HeatSeat(seat_id=str(seat), sold=int(n), heat=round(float(early) / shows, 3))
        for seat, n, early in rows.tuples()
    ]
    return Heatmap(screen_id=screen.id, days=HEAT_DAYS, shows=shows, seats=seats)
