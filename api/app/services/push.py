"""v4 M4: server push to the phone app through Expo's push API, sent when something happens (a
booking confirmed, a waitlist offer, a cinema to approve), never on a timer.

Off unless `PUSH_ENABLED`: nothing is sent and nothing else changes. A push never blocks or
fails the event that caused it: it runs after the event's commit, in its own session (never the
caller's, so nothing the caller loaded is expired or rolled back), and a failure is logged. Demo
accounts are shared by everyone who taps the demo button, so their pushes go only to the phone
whose app session (`sid`) caused the event, and staff alerts skip them.
"""

import logging
import uuid

from fastapi import FastAPI
from sqlalchemy import delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import session_factory
from app.models import Business, DeviceToken, Session, User
from app.services.auth import DEMO_DOMAIN, is_demo

log = logging.getLogger(__name__)

EXPO_PUSH = "https://exp.host/--/api/v2/push/send"


async def register(
    db: AsyncSession, user: User, sid: str | None, token: str, platform: str
) -> None:
    """This phone's token now belongs to `user` (a phone has one signed-in account at a time).
    It moves from another account only once that account's session there has ended (signing out
    revokes it, and `auth.revoke` drops its tokens), so knowing a token isn't enough to take it."""
    live = (
        exists()
        .where(Session.sid == DeviceToken.sid, Session.expires_at > func.now())
        .correlate(DeviceToken)
    )
    await db.execute(
        pg_insert(DeviceToken)
        .values(id=uuid.uuid4(), token=token, user_id=user.id, sid=sid, platform=platform)
        .on_conflict_do_update(
            index_elements=["token"],
            set_={"user_id": user.id, "sid": sid, "platform": platform},
            where=(DeviceToken.user_id == user.id) | ~live,
        )
    )
    await db.commit()


async def forget(db: AsyncSession, user: User, token: str) -> None:
    await db.execute(
        delete(DeviceToken).where(DeviceToken.token == token, DeviceToken.user_id == user.id)
    )
    await db.commit()


async def notify(
    app: FastAPI,
    user_ids: list[uuid.UUID],
    *,
    title: str,
    body: str,
    path: str,
    sid: str | None = None,
) -> int:
    """Push to every phone of `user_ids` (a demo account's: only the phone with `sid`). Returns
    how many messages Expo accepted."""
    settings = app.state.settings
    if not settings.push_enabled or not user_ids:
        return 0
    factory = getattr(app.state, "session_factory", None) or session_factory(settings)
    try:
        async with factory() as db:
            rows = (
                await db.execute(
                    select(DeviceToken.token, DeviceToken.sid, User.email)
                    .join(User, User.id == DeviceToken.user_id)
                    .where(DeviceToken.user_id.in_(user_ids))
                )
            ).tuples()
            tokens = [
                t for t, s, email in rows if not email.endswith(DEMO_DOMAIN) or (sid and s == sid)
            ]
            if not tokens:
                return 0
            messages = [
                {"to": t, "title": title, "body": body, "data": {"path": path}, "sound": "default"}
                for t in tokens
            ]
            headers = {"accept": "application/json"}
            if settings.expo_access_token:
                headers["authorization"] = f"Bearer {settings.expo_access_token.get_secret_value()}"
            transport = getattr(app.state, "push_transport", None)  # tests: an in-process Expo
            import httpx  # lazily: most cold starts send no push

            async with httpx.AsyncClient(transport=transport, timeout=5) as client:
                res = await client.post(EXPO_PUSH, json=messages, headers=headers)
            res.raise_for_status()
            tickets = res.json().get("data", [])
            dead = [
                m["to"]
                for m, t in zip(messages, tickets, strict=False)
                if t.get("status") == "error"
                and (t.get("details") or {}).get("error") == "DeviceNotRegistered"
            ]
            if dead:  # the app was uninstalled: stop sending there
                await db.execute(delete(DeviceToken).where(DeviceToken.token.in_(dead)))
                await db.commit()
            return sum(1 for t in tickets if t.get("status") == "ok")
    except Exception:
        log.exception("push failed: %s", title)
        return 0


async def staff_ids(db: AsyncSession) -> list[uuid.UUID]:
    """Real Frontrow staff (the demo staff account only looks)."""
    users = await db.scalars(select(User).where(User.is_staff.is_(True)))
    return [u.id for u in users if not is_demo(u)]


async def new_business(app: FastAPI, db: AsyncSession, business: Business) -> None:
    """A cinema registered and waits for approval: tell real staff."""
    await notify(
        app, await staff_ids(db), title="A cinema to approve",
        body=f"{business.name} registered and is waiting for approval.", path="/staff/approvals",
    )  # fmt: skip
