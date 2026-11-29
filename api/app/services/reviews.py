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

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import Film, Order, Review, Show, StaffAction, Ticket, User
from app.models.enums import OrderChannel
from app.schemas.v3 import FilmReviews, MyReview, Rating, ReviewIn, ReviewOut, StaffReview
from app.services.auth import DEMO_DOMAIN, mask_email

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


# --- A6: moderation -------------------------------------------------------------------------------

STAFF_PAGE = 20


def _staff_out(review: Review, user: User, film: Film, *, demo: bool) -> StaffReview:
    # The demo staff login is public: what staff took down (abuse, phone numbers) stays hidden.
    hidden = demo and review.removed_at is not None
    return StaffReview(
        id=review.id, film_title=film.title, film_slug=film.slug, rating=review.rating,
        body=None if hidden else review.body,
        author=author(user.name) if demo else (user.name or "No name"),
        email=mask_email(user.email) if demo else user.email, created_at=review.created_at,
        removed_reason=None if hidden else review.removed_reason, removed_at=review.removed_at,
    )  # fmt: skip


async def staff_list(
    db: AsyncSession, *, removed: bool, q: str | None, demo: bool, offset: int = 0
) -> list[StaffReview]:
    """The latest reviews (or the removed ones), newest first, a page at a time; `q` searches
    the words, the film and the author. The demo staff don't see the demo customer's own
    reviews (what earlier anonymous visitors typed)."""
    query = (
        select(Review, User, Film)
        .join(User, User.id == Review.user_id)
        .join(Film, Film.id == Review.film_id)
        .where(Review.removed_at.is_not(None) if removed else Review.removed_at.is_(None))
        .order_by(Review.created_at.desc(), Review.id)
        .offset(offset)
        .limit(STAFF_PAGE)
    )
    if demo:
        query = query.where(User.email.not_like(f"%{DEMO_DOMAIN}"))
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(Review.body.ilike(like), Film.title.ilike(like), User.name.ilike(like))
        )
    rows = await db.execute(query)
    return [_staff_out(r, u, f, demo=demo) for r, u, f in rows.tuples()]


def _review_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as e:
        raise ApiError("not_found", "No such review") from e


async def remove(
    db: AsyncSession, staff: User, review_id: str, reason: str, now: datetime
) -> StaffReview:
    """Take a review off the movie page with a reason (kept, shown to its author). Once."""
    review = await db.scalar(
        select(Review)
        .where(Review.id == _review_id(review_id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if review is None:
        raise ApiError("not_found", "No such review")
    if review.removed_at is not None:
        await db.rollback()
        raise ApiError("conflict", "This review was already removed", status=409)
    review.removed_reason, review.removed_by, review.removed_at = reason, staff.id, now
    db.add(
        StaffAction(staff_id=staff.id, action="remove_review", note=f"Review {review.id}: {reason}")
    )
    await db.commit()
    user, film = await db.get(User, review.user_id), await db.get(Film, review.film_id)
    assert user is not None and film is not None
    return _staff_out(review, user, film, demo=False)
