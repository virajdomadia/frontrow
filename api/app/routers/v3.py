"""v3 customer routes: reviews after scan-in (A1) and the waitlist for sold-out shows (A2).
Per-user and `no-store`."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.redis import optional_redis, require_redis
from app.schemas.v3 import Claimed, JoinWaitlist, ReviewIn, ReviewOut, ShowWaitlist, WaitlistOut
from app.services import holds, reviews, waitlist
from app.services.auth import Auth, client_ip, holder_of, optional_auth, require_auth
from app.services.shows import net_of

router = APIRouter(tags=["reviews and waitlist"])

Db = Annotated[AsyncSession, Depends(get_session)]
Signed = Annotated[Auth, Depends(require_auth)]
OptRedis = Annotated[Redis | None, Depends(optional_redis)]


async def _limit(redis: Redis | None, auth: Auth) -> None:
    """Join, leave and claim: 20 a minute per account (each writes a row or takes a lock)."""
    if redis is not None:
        await holds.rate_limit(redis, f"waitlist:{auth.user.id}", 20)


def _now(response: Response) -> datetime:
    response.headers["Cache-Control"] = "no-store"
    return datetime.now(UTC)


@router.post(
    "/films/{slug}/reviews",
    response_model=ReviewOut,
    status_code=201,
    responses={403: {"description": "`not_admitted`"}, 409: {"description": "`already_reviewed`"}},
)
async def post_review(
    slug: str, body: ReviewIn, response: Response, db: Db, auth: Signed
) -> ReviewOut:
    """Rate (1–5) and review a film, once — only with a ticket for it scanned in at the door."""
    return await reviews.post(db, slug, auth.user, body, _now(response))


@router.get("/shows/{show_id}/waitlist", response_model=ShowWaitlist)
async def show_waitlist(
    show_id: str,
    request: Request,
    response: Response,
    db: Db,
    redis: OptRedis,
    auth: Annotated[Auth | None, Depends(optional_auth)],
) -> ShowWaitlist:
    """Can this show be waitlisted now, how many wait, and the caller's own place or offer."""
    now = _now(response)
    user = auth.user if auth else None
    holder = holder_of(request, response, auth, create=False)
    return await waitlist.show_waitlist(
        request.app, db, redis, show_id, user, holder=holder, now=now
    )


@router.post(
    "/shows/{show_id}/waitlist",
    response_model=WaitlistOut,
    status_code=201,
    responses={409: {"description": "`seats_available` — book on the map instead"}},
)
async def join_waitlist(
    show_id: str, body: JoinWaitlist, request: Request, response: Response, db: Db,
    redis: OptRedis, auth: Signed,
) -> WaitlistOut:  # fmt: skip
    """Join a sold-out show's waitlist for N seats (the same place again if already in line).
    403 `demo_waitlist`: the demo customer only queues for its own show."""
    now = _now(response)
    await _limit(redis, auth)
    holder = holder_of(request, response, auth, create=False)
    return await waitlist.join(
        request.app, db, redis, show_id, auth.user, body.seats, holder=holder, now=now
    )


@router.post(
    "/waitlist/{entry_id}/claim",
    response_model=Claimed,
    responses={
        409: {"description": "`holding_seats`"},
        410: {"description": "`offer_lapsed`"},
    },
)
async def claim(
    entry_id: str,
    request: Request,
    response: Response,
    db: Db,
    redis: Annotated[Redis, Depends(require_redis)],
    auth: Signed,
) -> Claimed:
    """Take an offer: its seats become this browser's own hold, with the time the offer has left."""
    now = _now(response)
    await _limit(redis, auth)
    to = holder_of(request, response, auth, create=True)
    assert to is not None
    net = net_of(client_ip(request, request.app.state.settings))
    return await waitlist.claim(
        request.app, db, redis, entry_id, auth.user, to=to, net=net, now=now
    )


@router.delete("/waitlist/{entry_id}", status_code=204)
async def leave(
    entry_id: str, request: Request, response: Response, db: Db, redis: OptRedis, auth: Signed
) -> None:
    """Step out of line (an offer's seats go to the next person)."""
    await _limit(redis, auth)
    await waitlist.leave(request.app, db, redis, entry_id, auth.user, now=_now(response))


@router.get("/my/waitlist", response_model=list[WaitlistOut])
async def my_waitlist(
    request: Request, response: Response, db: Db, redis: OptRedis, auth: Signed
) -> list[WaitlistOut]:
    """The caller's places in line for upcoming shows, offers first."""
    now = _now(response)
    return await waitlist.my_waitlist(request.app, db, redis, auth.user, now=now)
