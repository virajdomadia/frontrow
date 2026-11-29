"""Reviews and ratings (A1) and their moderation (A6).

Only a customer with a ticket for the film that was scanned in at the door can rate it, once
per film. The movie page shows the average, the share who liked it (4 or 5 stars) and the
latest reviews. Removed reviews (staff, with a reason) and the shared demo customer's reviews
never reach the public page: anyone can sign in as the demo, so its words are only its own.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import Film, Order, Review, Show, Ticket, User
from app.models.enums import OrderChannel
from app.schemas.v3 import FilmReviews, MyReview, Rating, ReviewIn, ReviewOut
from app.services.auth import DEMO_DOMAIN

LATEST = 6


def author(name: str | None) -> str:
    """ "Ananya Iyer" → "Ananya I." (never a full name or an email on a public page)."""
    words = re.findall(r"[^\W\d_]+", re.sub(r"\(.*?\)", " ", name or ""))
    if not words:
        return "A Frontrow customer"
    return words[0] + (f" {words[-1][0]}." if len(words) > 1 else "")


def review_out(review: Review, user: User) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        body=review.body,
        author=author(user.name),
        created_at=review.created_at,
    )


def public():  # type: ignore[no-untyped-def]
    return (Review.removed_at.is_(None), User.email.not_like(f"%{DEMO_DOMAIN}"))


async def film_reviews(db: AsyncSession, film_id: uuid.UUID) -> FilmReviews:
    count, average, liked = (
        await db.execute(
            select(func.count(), func.avg(Review.rating), func.count().filter(Review.rating >= 4))
            .join(User, User.id == Review.user_id)
            .where(Review.film_id == film_id, *public())
        )
    ).one()
    latest = await db.execute(
        select(Review, User)
        .join(User, User.id == Review.user_id)
        .where(Review.film_id == film_id, *public())
        .order_by(Review.created_at.desc(), Review.id)
        .limit(LATEST)
    )
    return FilmReviews(
        rating=Rating(
            count=count, average=round(float(average), 1), liked_pct=round(100 * liked / count)
        )
        if count
        else None,
        reviews=[review_out(r, u) for r, u in latest.tuples()],
    )


def _admitted(film_id: uuid.UUID, user: User):  # type: ignore[no-untyped-def]
    """The user's scanned-in tickets for this film, bought online (a counter sale's tickets are
    on the cashier's account, not the viewer's)."""
    return (
        select(Ticket.id)
        .join(Show, Show.id == Ticket.show_id)
        .join(Order, Order.id == Ticket.order_id)
        .where(
            Show.film_id == film_id,
            Ticket.user_id == user.id,
            Ticket.checked_in_at.is_not(None),
            Order.channel == OrderChannel.ONLINE,
        )
        .order_by(Ticket.checked_in_at)
    )


async def post(db: AsyncSession, slug: str, user: User, body: ReviewIn, now: datetime) -> ReviewOut:
    film = await db.scalar(select(Film).where(Film.slug == slug))
    if film is None:
        raise ApiError("not_found", "No such film")
    ticket = await db.scalar(_admitted(film.id, user).limit(1))
    if ticket is None:
        raise ApiError(
            "not_admitted",
            "Reviews are for people who watched it here: your ticket has to be scanned in at "
            "the door first.",
            status=403,
        )
    text = (body.body or "").strip() or None
    review = Review(
        film_id=film.id, user_id=user.id, ticket_id=ticket, rating=body.rating, body=text
    )
    db.add(review)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise ApiError("already_reviewed", "You've already reviewed this film", status=409) from e
    await db.refresh(review)
    return review_out(review, user)


async def mine(db: AsyncSession, film_slug: str, user: User, order_id: uuid.UUID) -> MyReview:
    """For the ticket page: may this customer review the film now, and what they said."""
    film_id = await db.scalar(select(Film.id).where(Film.slug == film_slug))
    review = await db.scalar(
        select(Review).where(Review.film_id == film_id, Review.user_id == user.id)
    )
    if review is not None:
        return MyReview(
            can_review=False, mine=review_out(review, user), removed_reason=review.removed_reason
        )
    scanned = await db.scalar(_admitted(film_id, user).where(Ticket.order_id == order_id).limit(1))  # type: ignore[arg-type]
    return MyReview(can_review=scanned is not None, mine=None)
