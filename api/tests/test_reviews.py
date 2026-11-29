"""A1: reviews and ratings, only after being scanned in at the door; the movie page shows the
rating. The shared demo customer's reviews stay off the public page."""

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Film
from app.seed import seed
from tests.helpers import code_sign_in, demo, orbit_owner, signed_in, tab
from tests.test_boxoffice import orbit_show

pytestmark = [pytest.mark.db, pytest.mark.redis]


async def test_only_a_scanned_in_customer_can_review(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    await seed(db_engine, now=datetime.now(UTC))
    found = await orbit_show(db)
    show_id = str(found.show.id)
    slug = await db.scalar(select(Film.slug).where(Film.id == found.show.film_id))
    seat = found.all_free[0]
    review = {"rating": 4, "body": "  Loved the second half.  "}
    async with signed_in(db_app, "riya") as riya, signed_in(db_app, "sam") as sam:
        before = (await riya.get(f"/films/{slug}")).json()["reviews"]
        assert (await sam.post(f"/films/{slug}/reviews", json=review)).status_code == 403

        await riya.post(f"/shows/{show_id}/holds", json={"seat_ids": [seat]})
        order = (await riya.post("/orders", json={"show_id": show_id, "seat_ids": [seat]})).json()
        await riya.post(f"/orders/{order['id']}/demo-pay")
        bundle = (await riya.get(f"/tickets/{order['id']}")).json()
        assert bundle["review"] == {"can_review": False, "mine": None, "removed_reason": None}
        refused = await riya.post(f"/films/{slug}/reviews", json=review)
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_admitted"

        async with tab(db_app) as usher:
            await orbit_owner(db_app, usher, db)
            token = bundle["tickets"][0]["qr_token"]
            door = await usher.post("/checkin", json={"token": token, "show_id": show_id})
            assert door.json()["result"] == "valid"
            # The cashier's own tickets (counter sales) are not a way to review.
            assert (await usher.post(f"/films/{slug}/reviews", json=review)).status_code == 403

        assert (await riya.get(f"/tickets/{order['id']}")).json()["review"]["can_review"] is True
        bad = await riya.post(f"/films/{slug}/reviews", json={"rating": 6})
        assert bad.status_code == 422
        made = await riya.post(f"/films/{slug}/reviews", json=review)
        assert made.status_code == 201, made.text
        assert made.json()["body"] == "Loved the second half." and made.json()["author"] == "Riya"
        again = await riya.post(f"/films/{slug}/reviews", json={"rating": 1})
        assert again.status_code == 409 and again.json()["error"]["code"] == "already_reviewed"

        after = (await sam.get(f"/films/{slug}")).json()["reviews"]
        assert after["rating"]["count"] == (before["rating"] or {"count": 0})["count"] + 1
        assert after["reviews"][0]["id"] == made.json()["id"]
        mine = (await riya.get(f"/tickets/{order['id']}")).json()["review"]
        assert mine["can_review"] is False and mine["mine"]["rating"] == 4


async def test_rating_maths_and_the_demo_customer_stays_private(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    from app.services.reviews import author

    assert author("Ananya Iyer") == "Ananya I." and author("Aarav (demo customer)") == "Aarav"
    await seed(db_engine, now=datetime.now(UTC))
    # The seeded past booking: the demo customer was scanned in for it.
    async with signed_in(db_app) as demo:
        past = (await demo.get("/my/tickets")).json()["past"][0]
        slug = past["show"]["film"]["slug"]
        public = (await demo.get(f"/films/{slug}")).json()["reviews"]
        made = await demo.post(f"/films/{slug}/reviews", json={"rating": 1, "body": "spam"})
        assert made.status_code in (201, 409)  # 409: the seed already wrote the demo's review
        mine = (await demo.get(f"/tickets/{past['order_id']}")).json()["review"]
        assert mine["mine"] is not None  # they see their own
        assert (await demo.get(f"/films/{slug}")).json()["reviews"] == public  # nobody else does


async def test_seeded_past_has_ratings(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """The seed's three weeks of past shows: scanned-in bookers reviewed what they watched."""
    report = await seed(db_engine, now=datetime.now(UTC), past=True)
    assert report["past_shows"] > 0 and report["reviews"] > 0
    again = await seed(db_engine, now=datetime.now(UTC), past=True)
    assert again["past_shows"] == 0 and again["reviews"] == 0  # made once
    async with tab(db_app) as c:
        home = (await c.get("/home")).json()
        rated = [
            (await c.get(f"/films/{f['slug']}")).json()["reviews"] for f in home["now_showing"]
        ]
        assert any(r["rating"] and r["rating"]["count"] >= 3 for r in rated)
        assert all(1 <= r["rating"]["average"] <= 5 for r in rated if r["rating"])


async def test_staff_remove_a_review_with_a_reason(
    db_engine: AsyncEngine, db: AsyncSession, db_app: FastAPI
) -> None:
    """A6: a removed review disappears from the movie page; its author still sees why."""
    await seed(db_engine, now=datetime.now(UTC), staff="mod@frontrow.example", past=True)
    async with tab(db_app) as staff, tab(db_app) as demo_staff, tab(db_app) as visitor:
        await code_sign_in(db_app, staff, "mod@frontrow.example", door="staff", name=None)
        await demo(demo_staff, "staff")
        live = (await staff.get("/staff/reviews")).json()
        target = next(r for r in live if r["body"])
        slug = target["film_slug"]
        assert "@" in target["email"]
        masked = (await demo_staff.get("/staff/reviews")).json()
        assert all("•" in r["email"] or "*" in r["email"] for r in masked)
        url = f"/staff/reviews/{target['id']}"
        assert (await demo_staff.patch(url, json={"reason": "Abusive"})).status_code == 403
        assert (await staff.patch(url, json={"reason": ""})).status_code == 422
        before = (await visitor.get(f"/films/{slug}")).json()["reviews"]
        done = await staff.patch(url, json={"reason": "Abusive language"})
        assert done.status_code == 200, done.text
        assert done.json()["removed_reason"] == "Abusive language"
        assert (await staff.patch(url, json={"reason": "again"})).status_code == 409
        after = (await visitor.get(f"/films/{slug}")).json()["reviews"]
        assert target["id"] not in [r["id"] for r in after["reviews"]]
        assert after["rating"]["count"] == before["rating"]["count"] - 1
        removed = (await staff.get("/staff/reviews", params={"status": "removed"})).json()
        assert [r["id"] for r in removed] == [target["id"]]
