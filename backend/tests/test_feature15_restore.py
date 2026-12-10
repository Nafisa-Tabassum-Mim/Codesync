import asyncio
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models
from app.controllers.room_controller import router
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_snapshot import RoomSnapshot
from app.models.user import User
from app.services.collab_service import RoomState, hub
from app.services.room_doc import RoomDoc
from app.services.room_versions import get_room_version, list_room_versions, save_room_version


def yjs_state(text):
    doc = RoomDoc()
    doc.seed("python", text)
    return doc.full_state()


async def setup():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    old_state = yjs_state("print('before')")
    current_state = yjs_state("print('current')")

    async with sessions() as db:
        db.add_all([
            User(id=1, name="Owner", email="restore-owner@test.com", password_hash="hash"),
            User(id=2, name="Member", email="restore-member@test.com", password_hash="hash"),
            User(id=3, name="Other", email="restore-other@test.com", password_hash="hash"),
        ])
        await db.commit()
        db.add_all([
            Room(id=1, slug="restore-room", name="Restore Room", owner_id=1),
            Room(id=2, slug="another-room", name="Other Room", owner_id=3),
        ])
        await db.commit()
        db.add(RoomMember(room_id=1, user_id=2))
        db.add(RoomSnapshot(room_id=1, state=current_state))
        version = await save_room_version(db, 1, old_state)
        await db.commit()
        old_version_id = version.id

    app = FastAPI()
    app.include_router(router)
    current_user = {"id": 1}

    async def override_db():
        async with sessions() as db:
            yield db

    async def override_user():
        if current_user["id"] is None:
            raise HTTPException(status_code=401)
        async with sessions() as db:
            return await db.get(User, current_user["id"])

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return engine, sessions, app, current_user, old_version_id, old_state, current_state


def test_owner_restores_offline_version_and_keeps_previous_state():
    async def run():
        engine, sessions, app, user, version_id, old_state, current_state = await setup()
        try:
            with patch.dict(hub._rooms, {}, clear=True):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{version_id}/restore")
                    assert response.status_code == 200
                    assert response.json()["restored"] is True
                    async with sessions() as db:
                        snapshot = await db.get(RoomSnapshot, 1)
                        assert snapshot.state == old_state
                        restored = RoomDoc()
                        restored.apply(snapshot.state)
                        assert restored.content == "print('before')"
                        versions = await list_room_versions(db, 1)
                        assert len(versions) == 2
                        assert versions[0].state == current_state
                        backup_id = versions[0].id
                    assert response.json()["backup_version_id"] == backup_id

                    repeat = await client.post(f"/api/rooms/1/versions/{version_id}/restore")
                    assert repeat.status_code == 200
                    assert repeat.json()["restored"] is False
                    async with sessions() as db:
                        assert len(await list_room_versions(db, 1)) == 2
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_owner_restores_loaded_room_without_merging_old_yjs_state():
    async def run():
        engine, sessions, app, user, version_id, old_state, current_state = await setup()
        try:
            live_doc = RoomDoc()
            live_doc.apply(current_state)
            live_room = RoomState(doc=live_doc, room_id=1)
            with patch.dict(hub._rooms, {"restore-room": live_room}, clear=True):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{version_id}/restore")
                    assert response.status_code == 200
                    assert response.json()["restored"] is True
                    assert hub._rooms["restore-room"] is not live_room
                    assert hub._rooms["restore-room"].doc.content == "print('before')"
                    assert hub._rooms["restore-room"].generation != live_room.generation
                    assert hub._rooms["restore-room"].clients == []
                    assert live_room.restoring is True
                    async with sessions() as db:
                        assert (await db.get(RoomSnapshot, 1)).state == old_state
                        versions = await list_room_versions(db, 1)
                        assert len(versions) == 2
                        assert versions[0].state == current_state
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_only_owner_can_restore_and_version_must_be_from_same_room():
    async def run():
        engine, sessions, app, user, version_id, old_state, current_state = await setup()
        try:
            with patch.dict(hub._rooms, {}, clear=True):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    user["id"] = 2
                    assert (await client.post(f"/api/rooms/1/versions/{version_id}/restore")).status_code == 403
                    user["id"] = 3
                    assert (await client.post(f"/api/rooms/1/versions/{version_id}/restore")).status_code == 404
                    user["id"] = None
                    assert (await client.post(f"/api/rooms/1/versions/{version_id}/restore")).status_code == 401
                    user["id"] = 1
                    assert (await client.post("/api/rooms/1/versions/99999/restore")).status_code == 404
                    assert (await client.post(f"/api/rooms/2/versions/{version_id}/restore")).status_code == 404
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_invalid_history_blob_cannot_replace_room_snapshot():
    async def run():
        engine, sessions, app, user, version_id, old_state, current_state = await setup()
        try:
            with patch.dict(hub._rooms, {}, clear=True):
                async with sessions() as db:
                    invalid = await save_room_version(db, 1, b"not-yjs")
                    await db.commit()
                    bad_id = invalid.id
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{bad_id}/restore")
                    assert response.status_code == 422
                async with sessions() as db:
                    assert (await db.get(RoomSnapshot, 1)).state == current_state
        finally:
            await engine.dispose()
    asyncio.run(run())
