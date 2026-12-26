"""Feature 18: Room Permissions and Password tests."""
import asyncio
import json
from unittest.mock import AsyncMock, patch

import fakeredis.aioredis
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.controllers import (
    access_controller,
    collab_controller,
    invite_join_controller,
    join_request_controller,
    room_controller,
)
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_access import RoomAccess
from app.models.user import User
from app.services import access_service
from app.services.collab_service import Client, hub
from app.services.room_doc import RoomDoc


def _run(coro):
    return asyncio.run(coro)


async def _make_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        owner = User(name="Mim", email="mim@example.com", password_hash="x")
        u1 = User(name="Zabin", email="zabin@example.com", password_hash="x")
        u2 = User(name="Dania", email="dania@example.com", password_hash="x")
        u3 = User(name="Sadia", email="sadia@example.com", password_hash="x")
        db.add_all([owner, u1, u2, u3])
        await db.commit()
        for u in (owner, u1, u2, u3):
            await db.refresh(u)

    app = FastAPI()
    app.include_router(room_controller.router)
    app.include_router(invite_join_controller.router)
    app.include_router(access_controller.router)
    app.include_router(join_request_controller.router)

    current = {"user": owner}

    async def override_db():
        async with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return app, Session, engine, owner, u1, u2, u3, current, fake_redis


def test_roles_from_links_promotion_no_downgrade_and_legacy_editor():
    async def scenario():
        app, Session, engine, owner, u1, u2, u3, current, fake_redis = await _make_env()
        try:
            with patch("app.services.access_service.get_redis", return_value=fake_redis):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    # Owner creates room -> RoomAccess is created
                    r = await client.post("/api/rooms", json={"name": "Perm Room", "language": "python"})
                    assert r.status_code == 201
                    slug = r.json()["slug"]
                    room_id = r.json()["id"]

                    # Pre-Feature 18 existing member (RoomMember with no RoomRole row)
                    async with Session() as db:
                        db.add(RoomMember(room_id=room_id, user_id=u3.id))
                        await db.commit()

                    # Owner gets edit and view codes
                    r = await client.get(f"/api/rooms/{slug}/access")
                    assert r.status_code == 200
                    acc = r.json()
                    assert "password_hash" not in acc
                    assert acc["has_password"] is False
                    edit_code = acc["edit_code"]
                    view_code = acc["view_code"]

                    # Non-owner cannot view access info
                    current["user"] = u1
                    assert (await client.get(f"/api/rooms/{slug}/access")).status_code == 403

                    # A new member needs the key and owner approval.
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})
                    assert r.status_code == 202
                    current["user"] = owner
                    request_id = (await client.get(f"/api/rooms/{slug}/join-requests")).json()[0]["id"]
                    assert (await client.post(f"/api/rooms/{slug}/join-requests/{request_id}/accept")).status_code == 200
                    current["user"] = u1
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})
                    assert r.status_code == 200
                    assert r.json()["role"] == "viewer"

                    # u1 rejoins with edit link -> promoted to editor
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": edit_code})
                    assert r.status_code == 200
                    assert r.json()["role"] == "editor"

                    # u1 rejoins with view link -> never downgraded!
                    r = await client.post(
                        "/api/rooms/join-invite",
                        json={"invite_link": f"http://localhost:5173/room/{slug}?invite={view_code}"},
                    )
                    assert r.status_code == 200
                    assert r.json()["role"] == "editor"

                    # u2 joins with view link -> viewer
                    current["user"] = u2
                    r = await client.post(
                        "/api/rooms/join-invite",
                        json={"invite_link": f"http://localhost:5173/room/{slug}?invite={view_code}"},
                    )
                    assert r.status_code == 202
                    current["user"] = owner
                    request_id = (await client.get(f"/api/rooms/{slug}/join-requests")).json()[0]["id"]
                    assert (await client.post(f"/api/rooms/{slug}/join-requests/{request_id}/accept")).status_code == 200
                    current["user"] = u2
                    r = await client.post(
                        "/api/rooms/join-invite",
                        json={"invite_link": f"http://localhost:5173/room/{slug}?invite={view_code}"},
                    )
                    assert r.status_code == 200
                    assert r.json()["role"] == "viewer"

                    # u3 (pre-Feature 18 member) stays editor
                    current["user"] = u3
                    r = await client.post(f"/api/rooms/{slug}/join")
                    assert r.status_code == 200
                    assert r.json()["role"] == "editor"
        finally:
            await fake_redis.aclose()
            await engine.dispose()

    _run(scenario())


def test_password_new_joiners_only_hashed_and_redis_lockout():
    async def scenario():
        app, Session, engine, owner, u1, u2, _, current, fake_redis = await _make_env()
        try:
            with patch("app.services.access_service.get_redis", return_value=fake_redis):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r = await client.post("/api/rooms", json={"name": "Locked Room", "language": "python"})
                    slug = r.json()["slug"]
                    room_id = r.json()["id"]
                    current["user"] = owner
                    access = (await client.get(f"/api/rooms/{slug}/access")).json()
                    view_code = access["view_code"]

                    # u1 requests access before password is set, then is approved.
                    current["user"] = u1
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})
                    assert r.status_code == 202
                    current["user"] = owner
                    request_id = (await client.get(f"/api/rooms/{slug}/join-requests")).json()[0]["id"]
                    assert (await client.post(f"/api/rooms/{slug}/join-requests/{request_id}/accept")).status_code == 200

                    # Non-owner cannot set password
                    current["user"] = u1
                    assert (
                        await client.put(f"/api/rooms/{slug}/access/password", json={"password": "secret"})
                    ).status_code == 403

                    # Owner sets password (4-64 chars)
                    current["user"] = owner
                    assert (
                        await client.put(f"/api/rooms/{slug}/access/password", json={"password": "abc"})
                    ).status_code == 422

                    r = await client.put(f"/api/rooms/{slug}/access/password", json={"password": "secret123"})
                    assert r.status_code == 200
                    assert r.json()["has_password"] is True
                    assert "password" not in r.json()
                    assert "password_hash" not in r.json()

                    # Verify stored hashed in DB
                    async with Session() as db:
                        acc = await db.scalar(select(RoomAccess).where(RoomAccess.room_id == room_id))
                        assert acc.password_hash != "secret123"
                        assert acc.password_hash.startswith("$argon2")

                    # Existing member u1 is NOT asked for password
                    current["user"] = u1
                    assert (await client.post(f"/api/rooms/{slug}/join")).status_code == 200

                    # New person u2 without password -> 403 "Password required"
                    current["user"] = u2
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})
                    assert r.status_code == 403
                    assert r.json()["detail"] == "Password required"

                    # 5 wrong tries -> 403 "Wrong password", 6th try -> 429 lockout
                    for _ in range(5):
                        r = await client.post(
                            f"/api/rooms/{slug}/join",
                            json={"invite": view_code, "password": "wrong"},
                        )
                        assert r.status_code == 403
                        assert r.json()["detail"] == "Wrong password"

                    r = await client.post(
                        f"/api/rooms/{slug}/join",
                        json={"invite": view_code, "password": "secret123"},
                    )
                    assert r.status_code == 429

                    # Owner removes password -> u2 can join without password
                    current["user"] = owner
                    r = await client.put(f"/api/rooms/{slug}/access/password", json={"password": ""})
                    assert r.status_code == 200
                    assert r.json()["has_password"] is False

                    current["user"] = u2
                    r = await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})
                    assert r.status_code == 202
                    current["user"] = owner
                    request_id = (await client.get(f"/api/rooms/{slug}/join-requests")).json()[0]["id"]
                    assert (await client.post(f"/api/rooms/{slug}/join-requests/{request_id}/accept")).status_code == 200
                    current["user"] = u2
                    assert (await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})).status_code == 200
        finally:
            await fake_redis.aclose()
            await engine.dispose()

    _run(scenario())


def test_live_role_change_and_server_side_viewer_enforcement():
    async def scenario():
        app, _, engine, owner, u1, _, _, current, fake_redis = await _make_env()
        hub._rooms.pop("ws-perm-room", None)
        try:
            with patch("app.services.access_service.get_redis", return_value=fake_redis):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r = await client.post("/api/rooms", json={"name": "WS Room", "language": "python"})
                    slug = r.json()["slug"]
                    current["user"] = owner
                    view_code = (await client.get(f"/api/rooms/{slug}/access")).json()["view_code"]
                    current["user"] = u1
                    assert (await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})).status_code == 202
                    current["user"] = owner
                    request_id = (await client.get(f"/api/rooms/{slug}/join-requests")).json()[0]["id"]
                    assert (await client.post(f"/api/rooms/{slug}/join-requests/{request_id}/accept")).status_code == 200
                    current["user"] = u1
                    assert (await client.post(f"/api/rooms/{slug}/join", json={"invite": view_code})).status_code == 200

                    # Simulate open WebSocket tab for u1
                    ws = AsyncMock()
                    c = Client(ws=ws, user_id=u1.id, name=u1.name, role="viewer")
                    hub.join(slug, c)

                    # Owner changes u1's role to editor -> hub.set_role updates open tab live
                    current["user"] = owner
                    r = await client.patch(
                        f"/api/rooms/{slug}/members/{u1.id}/role", json={"role": "editor"}
                    )
                    assert r.status_code == 200
                    assert c.role == "editor"
                    ws.send_json.assert_awaited_once_with({"type": "role", "role": "editor"})

                    # Non-owner cannot change roles
                    current["user"] = u1
                    assert (
                        await client.patch(f"/api/rooms/{slug}/members/{owner.id}/role", json={"role": "viewer"})
                    ).status_code == 403
        finally:
            hub._rooms.clear()
            await fake_redis.aclose()
            await engine.dispose()

    _run(scenario())


def test_viewer_edits_and_language_changes_ignored_in_socket_handler():
    """Verify collab_controller ignores binary Yjs edits and language changes from viewers."""
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)

        async with Session() as db:
            owner = User(name="Mim", email="mim@example.com", password_hash="x")
            viewer = User(name="Zabin", email="zabin@example.com", password_hash="x")
            db.add_all([owner, viewer])
            await db.flush()
            room = Room(slug="enforce-room", name="Enforce", language="python", owner_id=owner.id)
            db.add(room)
            await db.flush()
            db.add(RoomMember(room_id=room.id, user_id=viewer.id))
            await db.commit()
            await db.refresh(viewer)
            await db.refresh(room)

        doc = RoomDoc()
        doc.seed("python", "print(1)")
        initial_state = doc.full_state()

        # Prepare a binary Yjs update that would change the doc
        other_doc = RoomDoc()
        other_doc.apply(initial_state)
        other_doc.seed("javascript", "console.log(2)")
        evil_update = other_doc.full_state()

        hub._rooms.clear()
        ws = AsyncMock()
        ws.headers = {"origin": "http://localhost:5173"}
        ws.session = {"user_id": viewer.id}
        ws.receive = AsyncMock(
            side_effect=[
                {"type": "websocket.receive", "bytes": evil_update},
                {"type": "websocket.receive", "text": json.dumps({"type": "language", "language": "javascript", "snippet": "x"})},
                {"type": "websocket.disconnect"},
            ]
        )

        # Ensure viewer role in DB
        async with Session() as db:
            await access_service.set_member_role_record(db, room.id, viewer.id, "viewer")
            await db.commit()

        try:
            with (
                patch("app.controllers.collab_controller.SessionLocal", Session),
                patch("app.services.collab_service.SessionLocal", Session),
                patch("app.services.access_service.get_user_role", AsyncMock(return_value="viewer")),
            ):
                state = await hub.ensure_loaded(room.slug, room.id)
                state.doc.apply(initial_state)
                await collab_controller.room_socket(ws, room.slug)
                assert state.doc.language == "python"
        finally:
            hub._rooms.clear()
            await engine.dispose()

    _run(scenario())
