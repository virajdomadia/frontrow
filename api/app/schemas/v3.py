"""v3 contract: reviews (A1, A6) and the waitlist (A2)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas import ApiModel
from app.schemas.catalog import FilmReviews, Rating, ReviewOut
from app.schemas.orders import MyReview, OrderShow

__all__ = ["FilmReviews", "MyReview", "Rating", "ReviewOut"]

WaitlistStatus = Literal["waiting", "offered", "claimed", "lapsed", "left"]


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


class ShowWaitlist(ApiModel):
    can_join: bool = Field(description="Every free seat is sold, blocked or held right now.")
    waiting: int
    mine: WaitlistOut | None


class Claimed(ApiModel):
    show_id: UUID
    seat_ids: list[str]
    expires_at: datetime
