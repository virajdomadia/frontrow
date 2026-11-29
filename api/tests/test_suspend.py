"""L6: staff suspend a cinema business. Its shows leave every public list and can't be booked;
tickets already sold still open the door and still show to their holders; reinstating brings
the shows back. Demo staff can't suspend."""

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.seed import seed
from tests.helpers import code_sign_in, demo, orbit_owner, signed_in, tab
from tests.test_boxoffice import orbit_show

pytestmark = [pytest.mark.db, pytest.mark.redis]

STAFF = "boss@frontrow.example"


async def test_suspend_hides_shows_and_keeps_tickets(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC), staff=STAFF)
    found = await orbit_show(db)
    show_id = str(found.show.id)
    seat = found.all_free[0]
    async with signed_in(db_app, "fan") as fan:
        await fan.post(f"/shows/{show_id}/holds", json={"seat_ids": [seat]})
        order = (await fan.post("/orders", json={"show_id": show_id, "seat_ids": [seat]})).json()
        assert (await fan.post(f"/orders/{order['id']}/demo-pay")).json()["status"] == "paid"
        token = (await fan.get(f"/tickets/{order['id']}")).json()["tickets"][0]["qr_token"]

        async with tab(db_app) as staff, tab(db_app) as demo_staff:
            await code_sign_in(db_app, staff, STAFF, door="staff", name=None)
            await demo(demo_staff, "staff")
            orbit = next(
                b
                for b in (await staff.get("/staff/businesses")).json()
                if b["name"] == "Orbit Cinemas"
            )
            url = f"/staff/businesses/{orbit['id']}"
            assert (
                await demo_staff.patch(url, json={"action": "suspend", "note": "x"})
            ).status_code == 403
            assert (await staff.patch(url, json={"action": "suspend"})).status_code == 422
            done = await staff.patch(url, json={"action": "suspend", "note": "Fire safety check"})
            assert done.status_code == 200, done.text
            assert done.json()["status"] == "suspended"
            assert done.json()["review_note"] == "Fire safety check"
            listed = (await staff.get("/staff/businesses", params={"status": "suspended"})).json()
            assert [b["name"] for b in listed] == ["Orbit Cinemas"]
            again = await staff.patch(url, json={"action": "suspend", "note": "again"})
            assert again.status_code == 409  # only a verified business can be suspended

            # Gone for customers: no seat map, no booking.
            assert (await fan.get(f"/shows/{show_id}/seats")).status_code == 404
            other = found.all_free[1]
            assert (
                await fan.post(f"/shows/{show_id}/holds", json={"seat_ids": [other]})
            ).status_code == 404
            # The ticket already sold still shows and still opens the door.
            assert (await fan.get(f"/tickets/{order['id']}")).status_code == 200
            async with tab(db_app) as usher:
                await orbit_owner(db_app, usher, db)
                door = await usher.post("/checkin", json={"token": token, "show_id": show_id})
                assert door.json()["result"] == "valid"
                mine = (await usher.get("/owner/business")).json()
                assert mine["status"] == "suspended" and mine["review_note"] == "Fire safety check"

            back = await staff.patch(url, json={"action": "reinstate"})
            assert back.json()["status"] == "verified" and back.json()["review_note"] is None
            assert (await fan.get(f"/shows/{show_id}/seats")).status_code == 200
