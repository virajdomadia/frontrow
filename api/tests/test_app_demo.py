"""v4 M1: the phone app's one-tap demo sign-in. Bearer tokens for the demo owner and staff only
(M2 adds the demo customer); the demo stays read-only through the token."""

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.seed import seed
from tests.helpers import tab

pytestmark = [pytest.mark.db, pytest.mark.redis]


async def test_demo_token_for_owner_and_staff(db_engine: AsyncEngine, db_app: FastAPI) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    async with tab(db_app) as phone:
        owner = await phone.post("/auth/demo/token", json={"as": "owner"})
        assert owner.status_code == 201, owner.text
        assert "set-cookie" not in owner.headers  # a phone keeps the bearer, not a cookie
        body = owner.json()
        assert body["me"]["is_demo"] and body["me"]["businesses"][0]["slug"] == "orbit-cinemas"
        headers = {"authorization": f"Bearer {body['token']}"}
        assert (await phone.get("/owner/today", headers=headers)).status_code == 200
        door = await phone.post(
            "/checkin", json={"token": "x" * 20, "show_id": body["me"]["id"]}, headers=headers
        )
        assert door.status_code == 404  # the door: the demo door's sandbox shows only

        staff = (await phone.post("/auth/demo/token", json={"as": "staff"})).json()
        assert staff["me"]["is_staff"]

        customer = await phone.post("/auth/demo/token", json={"as": "customer"})
        assert customer.status_code == 201  # M2: customers book in the app too
