"""Feature 24: Member Management tests."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.controllers import (
    access_controller,
    invite_join_controller,
    join_request_controller,
    member_controller,
    room_controller,
)
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_access import RoomAccess
from app.models.user import User
from app.services.collab_service import Client, hub


def _run(coro):
    return asyncio.run(coro)


async def _make_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        owner = User(name="Mim", email="mim@example.com", password_hash="x")
        member = User(name="Zabin", email="zabin@example.com", password_hash="x")
        other = User(name="Dania", email="dania@example.com", password_hash="x")
        db.add_all([owner, member, other])
        await db.flush()

        room = Room(slug="team-room", name="Team Room", language="python", owner_id=owner.id)
        db.add(room)
        await db.flush()
        db.add(RoomMember(room_id=room.id, user_id=member.id))
        db.add(
            RoomAccess(
                room_id=room.id,
                edit_code="edit-secret",
                view_code="view-secret",
                require_approval=True,
            )
        )
        await db.commit()
        await db.refresh(owner)
        await db.refresh(member)
        await db.refresh(other)
        await db.refresh(room)

    app = FastAPI()
    app.include_router(room_controller.router)
    app.include_router(invite_join_controller.router)
    app.include_router(member_controller.router)
    app.include_router(access_controller.router)
    app.include_router(join_request_controller.router)

    current = {"user": owner}

    async def override_db():
        async with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return app, engine, owner, member, other, room, current


def test_list_leave_and_rejoin():
    async def scenario():
        app, engine, owner, member, _, room, current = await _make_env()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                current["user"] = member
                r = await client.get(f"/api/rooms/{room.slug}/members")
                assert r.status_code == 200
                assert [m["name"] for m in r.json()["members"]] == ["Mim", "Zabin"]
                assert r.json()["is_owner"] is False

                # Member leaves
                r = await client.post(f"/api/rooms/{room.slug}/leave")
                assert r.status_code == 204

                # Shared rooms no longer includes it
                r = await client.get("/api/rooms/shared")
                assert r.json() == []

                # Leaving ends membership; a new request needs a key and approval.
                r = await client.post(
                    f"/api/rooms/{room.slug}/join",
                    json={"invite": "view-secret"},
                )
                assert r.status_code == 202
                current["user"] = owner
                request_id = (await client.get(f"/api/rooms/{room.slug}/join-requests")).json()[0]["id"]
                assert (await client.post(f"/api/rooms/{room.slug}/join-requests/{request_id}/accept")).status_code == 200
                current["user"] = member
                r = await client.post(f"/api/rooms/{room.slug}/join", json={"invite": "view-secret"})
                assert r.status_code == 200
                assert "Zabin" in r.json()["members"]

                # Owner cannot leave
                current["user"] = owner
                r = await client.post(f"/api/rooms/{room.slug}/leave")
                assert r.status_code == 400
        finally:
            await engine.dispose()

    _run(scenario())


def test_remove_kicks_tabs_blocks_rejoin_and_allow_back():
    async def scenario():
        app, engine, owner, member, other, room, current = await _make_env()
        hub._rooms.pop(room.slug, None)
        ws1 = AsyncMock()
        ws2 = AsyncMock()
        c1 = Client(ws=ws1, user_id=member.id, name=member.name)
        c2 = Client(ws=ws2, user_id=member.id, name=member.name)
        hub.join(room.slug, c1)
        hub.join(room.slug, c2)

        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Non-owner cannot remove or view removed
                current["user"] = member
                assert (await client.delete(f"/api/rooms/{room.slug}/members/{owner.id}")).status_code == 403
                assert (await client.get(f"/api/rooms/{room.slug}/removed")).status_code == 403
                assert (await client.delete(f"/api/rooms/{room.slug}/removed/{other.id}")).status_code == 403

                # Owner cannot be removed
                current["user"] = owner
                assert (await client.delete(f"/api/rooms/{room.slug}/members/{owner.id}")).status_code == 403

                # Removing non-member -> 404
                assert (await client.delete(f"/api/rooms/{room.slug}/members/{other.id}")).status_code == 404

                # Owner removes member -> 204 and kicks open tabs with 4403
                r = await client.delete(f"/api/rooms/{room.slug}/members/{member.id}")
                assert r.status_code == 204
                ws1.close.assert_awaited_once_with(code=4403)
                ws2.close.assert_awaited_once_with(code=4403)
                assert c1 not in hub._rooms[room.slug].clients
                assert c2 not in hub._rooms[room.slug].clients

                # Removed list shows member
                r = await client.get(f"/api/rooms/{room.slug}/removed")
                assert r.status_code == 200
                assert [x["user_id"] for x in r.json()] == [member.id]

                # Removed member cannot rejoin via either path (403)
                current["user"] = member
                r1 = await client.post(f"/api/rooms/{room.slug}/join")
                assert r1.status_code == 403
                assert "removed from this room" in r1.json()["detail"].lower()

                r2 = await client.post(
                    "/api/rooms/join-invite",
                    json={"invite_link": f"http://localhost:5173/room/{room.slug}?invite=view-secret"},
                )
                assert r2.status_code == 403
                assert "removed from this room" in r2.json()["detail"].lower()

                # Owner allows back
                current["user"] = owner
                r = await client.delete(f"/api/rooms/{room.slug}/removed/{member.id}")
                assert r.status_code == 204
                assert (await client.get(f"/api/rooms/{room.slug}/removed")).json() == []

                # Member can rejoin now
                current["user"] = member
                r = await client.post(
                    f"/api/rooms/{room.slug}/join",
                    json={"invite": "view-secret"},
                )
                assert r.status_code == 202
                current["user"] = owner
                request_id = (await client.get(f"/api/rooms/{room.slug}/join-requests")).json()[0]["id"]
                assert (await client.post(f"/api/rooms/{room.slug}/join-requests/{request_id}/accept")).status_code == 200
                current["user"] = member
                assert (await client.post(f"/api/rooms/{room.slug}/join", json={"invite": "view-secret"})).status_code == 200
        finally:
            hub._rooms.pop(room.slug, None)
            await engine.dispose()

    _run(scenario())
