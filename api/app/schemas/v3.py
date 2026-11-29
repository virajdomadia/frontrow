"""v3 contract: reviews (A1, A6) and the waitlist (A2)."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas import ApiModel
from app.schemas.catalog import FilmReviews, Rating, ReviewOut
from app.schemas.orders import MyReview, OrderShow

__all__ = ["FilmReviews", "MyReview", "Rating", "ReviewOut"]

WaitlistStatus = Literal["waiting", "offered", "claimed", "lapsed", "left", "cancelled"]


class ReviewIn(ApiModel):
    rating: int = Field(ge=1, le=5)
    body: str | None = Field(default=None, max_length=1000)


class JoinWaitlist(ApiModel):
    seats: int = Field(ge=1, le=10)


class WaitlistOut(ApiModel):
    id: UUID
    show: OrderShow
    seats: int
    status: WaitlistStatus
    position: int | None = Field(description="1 = next in line; null unless waiting.")
    offered_until: datetime | None
    offered_seats: list[str] = Field(description='Seat labels on offer ("G9"), while offered.')
    offered_seat_ids: list[str] = Field(description="The same seats' ids, for the seat map.")


class ShowWaitlist(ApiModel):
    can_join: bool = Field(description="Every free seat is sold, blocked or held right now.")
    waiting: int
    mine: WaitlistOut | None


class Claimed(ApiModel):
    show_id: UUID
    seat_ids: list[str]
    expires_at: datetime


# --- v3 L2: the owner's money side ----------------------------------------------------------------

ReportBy = Literal["film", "show", "day"]


class ReportRow(ApiModel):
    key: str
    label: str
    orders: int
    tickets: int
    sales_paise: int = Field(description="Ticket sales before Frontrow's fee, online + counter.")
    fee_paise: int = Field(description="Frontrow's fee on the online orders.")
    counter_paise: int = Field(description="The part of sales paid in cash at the counter.")
    sort: str = Field(description="Order key (ISO day or start time; title for films).")


class SalesReport(ApiModel):
    by: ReportBy
    start: date
    end: date
    rows: list[ReportRow]
    orders: int
    tickets: int
    sales_paise: int
    fee_paise: int
    counter_paise: int


class PayoutLine(ApiModel):
    label: str = Field(description='"Refund after payout, week of 9 Nov", or a shortfall carried.')
    paise: int = Field(description="Negative: taken off what's owed.")


class OwnerWeek(ApiModel):
    week_start: date
    week_end: date
    orders: int = Field(description="Online bookings (counter sales are in `counter_paise`).")
    tickets: int = Field(description="Online tickets.")
    sales_paise: int = Field(description="Collected online by Frontrow (incl. its fee).")
    fee_paise: int
    clawback_paise: int = Field(description="Taken off: the `lines`, as a positive sum.")
    lines: list[PayoutLine]
    owed_paise: int = Field(description="sales − fee − clawback, to the paisa.")
    counter_paise: int = Field(description="Cash taken at the counter: already the cinema's.")
    status: Literal["in_progress", "due", "paid", "nothing", "carried"] = Field(
        description="`nothing`: a closed week with no online sales, so nothing to pay. "
        "`carried`: refunds after payout came to more than it earned; the rest comes off the "
        "next week."
    )
    paid_at: datetime | None


class StaffPayoutRow(ApiModel):
    business_id: UUID
    business: str
    suspended: bool
    week_start: date
    week_end: date
    tickets: int
    sales_paise: int
    fee_paise: int
    clawback_paise: int
    lines: list[PayoutLine]
    owed_paise: int
    paid_at: datetime | None


class StaffPayouts(ApiModel):
    rows: list[StaffPayoutRow]
    due_paise: int
    due_weeks: int
    as_of: datetime


class MarkPaid(ApiModel):
    business_id: UUID
    week_start: date


class HeatSeat(ApiModel):
    seat_id: str
    sold: int = Field(description="Shows this seat sold at.")
    heat: float = Field(description="0–1: 1 = sold first at every show.")


class Heatmap(ApiModel):
    screen_id: UUID
    days: int
    shows: int = Field(description="Shows that played on the screen in the window.")
    seats: list[HeatSeat] = Field(description="Seats that sold at least once.")


# --- v3 L3: review moderation ---------------------------------------------------------------------


class StaffReview(ApiModel):
    id: UUID
    film_title: str
    film_slug: str
    rating: int
    body: str | None
    author: str
    email: str = Field(description="Masked for the demo staff account.")
    created_at: datetime
    removed_reason: str | None
    removed_at: datetime | None


class RemoveReview(ApiModel):
    reason: str = Field(
        min_length=3, max_length=300, description="Why: kept with the review and in the audit log."
    )
