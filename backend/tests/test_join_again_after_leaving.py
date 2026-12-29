"""Joining again after leaving a room, or after being removed and allowed back.

Someone who was approved once and is no longer a member asks again, and the
owner decides again (a new pending request). Someone who was denied gets a
clear 403 on both join paths, never a 500.
"""
import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.controllers import (
    invite_join_controller,
    join_request_controller,
    member_controller,
    room_controller,
)
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room
from app.models.room_access import RoomAccess
from app.models.user import User

SLUG = "again-room"
LINK = f"http://localhost:5173/room/{SLUG}?invite=edit-code"


def _run(coro):
    return asyncio.run(coro)


async def _setup():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        owner = User(name="Owner", email="owner@example.com", password_hash="x")
        asker = User(name="Asker", email="asker@example.com", password_hash="x")
        db.add_all([owner, asker])
        await db.flush()
        room = Room(slug=SLUG, name="Again", owner_id=owner.id)
        db.add(room)
        await db.flush()
        db.add(RoomAccess(room_id=room.id, edit_code="edit-code", view_code="view-code"))
        await db.commit()

    app = FastAPI()
    for module in (room_controller, invite_join_controller, join_request_controller, member_controller):
        app.include_router(module.router)
    current = {"user": owner}

    async def override_db():
        async with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return engine, app, current, owner, asker


async def _ask_and_admit(client, current, owner, asker):
    """Asker asks with the edit link, the owner admits; returns the request id."""
    current["user"] = asker
    asked = await client.post(f"/api/rooms/{SLUG}/join", json={"invite": "edit-code"})
    assert asked.status_code == 202, asked.text
    request_id = asked.json()["request"]["id"]
    current["user"] = owner
    admitted = await client.post(f"/api/rooms/{SLUG}/join-requests/{request_id}/accept")
    assert admitted.status_code == 200, admitted.text
    current["user"] = asker
    entered = await client.post(f"/api/rooms/{SLUG}/join")
    assert entered.status_code == 200, entered.text
    return request_id


def test_removed_then_allowed_back_asks_again_on_both_join_paths():
    async def scenario():
        engine, app, current, owner, asker = await _setup()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                first_id = await _ask_and_admit(client, current, owner, asker)

                current["user"] = owner
                removed = await client.delete(f"/api/rooms/{SLUG}/members/{asker.id}")
                assert removed.status_code == 204
                allowed = await client.delete(f"/api/rooms/{SLUG}/removed/{asker.id}")
                assert allowed.status_code == 204

                # the dashboard Join box (this was a 500 before)
                current["user"] = asker
                via_box = await client.post("/api/rooms/join-invite", json={"invite_link": LINK})
                assert via_box.status_code == 202, via_box.text
                new_id = via_box.json()["request"]["id"]
                assert new_id != first_id

                # the room link gives the same new request, not a second one
                via_link = await client.post(f"/api/rooms/{SLUG}/join", json={"invite": "edit-code"})
                assert via_link.status_code == 202, via_link.text
                assert via_link.json()["request"]["id"] == new_id

                status = await client.get(f"/api/rooms/{SLUG}/join-request")
                assert status.json()["status"] == "pending"

                # the owner sees it again and admits again
                current["user"] = owner
                pending = await client.get(f"/api/rooms/{SLUG}/join-requests")
                assert [item["id"] for item in pending.json()] == [new_id]
                admitted = await client.post(f"/api/rooms/{SLUG}/join-requests/{new_id}/accept")
                assert admitted.status_code == 200

                current["user"] = asker
                back_in = await client.post(f"/api/rooms/{SLUG}/join")
                assert back_in.status_code == 200
                assert back_in.json()["role"] == "editor"
        finally:
            await engine.dispose()

    _run(scenario())


def test_left_the_room_then_asks_again():
    async def scenario():
        engine, app, current, owner, asker = await _setup()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                await _ask_and_admit(client, current, owner, asker)

                left = await client.post(f"/api/rooms/{SLUG}/leave")
                assert left.status_code == 204

                again = await client.post(f"/api/rooms/{SLUG}/join", json={"invite": "view-code"})
                assert again.status_code == 202, again.text
                assert again.json()["request"]["requested_role"] == "viewer"
        finally:
            await engine.dispose()

    _run(scenario())


def test_denied_person_gets_403_not_500_on_both_join_paths():
    async def scenario():
        engine, app, current, owner, asker = await _setup()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                current["user"] = asker
                asked = await client.post(f"/api/rooms/{SLUG}/join", json={"invite": "view-code"})
                request_id = asked.json()["request"]["id"]

                current["user"] = owner
                denied = await client.post(f"/api/rooms/{SLUG}/join-requests/{request_id}/reject")
                assert denied.status_code == 200

                current["user"] = asker
                via_link = await client.post(f"/api/rooms/{SLUG}/join", json={"invite": "view-code"})
                assert via_link.status_code == 403
                assert "rejected" in via_link.json()["detail"]

                via_box = await client.post("/api/rooms/join-invite", json={"invite_link": LINK})
                assert via_box.status_code == 403
                assert "rejected" in via_box.json()["detail"]
        finally:
            await engine.dispose()

    _run(scenario())
