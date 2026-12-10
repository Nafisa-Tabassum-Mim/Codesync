"""Feature 9: the room's document generation is stored in the database.

A server restart keeps it (so browsers merge their offline edits), and only a
version restore changes it (so browsers drop a copy that predates the restore).
"""
import asyncio
from datetime import timedelta
from unittest.mock import patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.controllers.room_controller import router
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room
from app.models.room_activity import RoomActivity, utcnow
from app.models.room_generation import RoomGeneration
from app.models.room_snapshot import RoomSnapshot
from app.models.user import User
from app.services import collab_service
from app.services.collab_service import CollabHub, hub
from app.services.room_doc import RoomDoc
from app.services.room_expiration import cleanup_inactive_rooms
from app.services.room_versions import save_room_version


def yjs_state(text):
    doc = RoomDoc()
    doc.seed("python", text)
    return doc.full_state()


async def setup():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add(User(id=1, name="Owner", email="gen-owner@test.com", password_hash="hash"))
        await db.commit()
        db.add(Room(id=1, slug="gen-room", name="Gen Room", owner_id=1))
        await db.commit()
        db.add(RoomSnapshot(room_id=1, state=yjs_state("print('current')")))
        version = await save_room_version(db, 1, yjs_state("print('before')"))
        await db.commit()
        version_id = version.id

    app = FastAPI()
    app.include_router(router)

    async def override_db():
        async with sessions() as db:
            yield db

    async def override_user():
        async with sessions() as db:
            return await db.get(User, 1)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return engine, sessions, app, version_id


async def stored_generation(sessions, room_id=1):
    async with sessions() as db:
        row = await db.get(RoomGeneration, room_id)
        return row.generation if row else None


def test_generation_survives_a_server_restart():
    async def run():
        engine, sessions, app, version_id = await setup()
        try:
            with patch.object(collab_service, "SessionLocal", sessions):
                first = await CollabHub().ensure_loaded("gen-room", 1)
                # a new hub is what the server has after a restart
                after_restart = await CollabHub().ensure_loaded("gen-room", 1)
            assert first.generation == after_restart.generation
            assert first.doc.content == after_restart.doc.content == "print('current')"
            assert await stored_generation(sessions) == first.generation
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_restore_of_an_empty_room_changes_the_stored_generation():
    async def run():
        engine, sessions, app, version_id = await setup()
        try:
            with patch.object(collab_service, "SessionLocal", sessions), \
                 patch.dict(hub._rooms, {}, clear=True):
                before = (await CollabHub().ensure_loaded("gen-room", 1)).generation
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{version_id}/restore")
                assert response.status_code == 200 and response.json()["restored"] is True
                # a browser that was offline meets the room again after a restart
                after = await CollabHub().ensure_loaded("gen-room", 1)
            assert after.generation != before
            assert after.generation == await stored_generation(sessions)
            assert after.doc.content == "print('before')"
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_restore_of_an_open_room_uses_the_stored_generation():
    async def run():
        engine, sessions, app, version_id = await setup()
        try:
            with patch.object(collab_service, "SessionLocal", sessions), \
                 patch.dict(hub._rooms, {}, clear=True):
                live = await hub.ensure_loaded("gen-room", 1)
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{version_id}/restore")
                assert response.status_code == 200 and response.json()["restored"] is True
                restored = hub._rooms["gen-room"]
                assert restored is not live
                assert restored.generation != live.generation
                assert restored.generation == await stored_generation(sessions)
                # and a restart afterwards keeps the restored generation
                after_restart = await CollabHub().ensure_loaded("gen-room", 1)
                assert after_restart.generation == restored.generation
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_restoring_the_current_code_keeps_the_generation():
    async def run():
        engine, sessions, app, version_id = await setup()
        try:
            async with sessions() as db:
                current = bytes((await db.get(RoomSnapshot, 1)).state)
                same = await save_room_version(db, 1, current)
                await db.commit()
                same_id = same.id
            with patch.object(collab_service, "SessionLocal", sessions), \
                 patch.dict(hub._rooms, {}, clear=True):
                before = (await CollabHub().ensure_loaded("gen-room", 1)).generation
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(f"/api/rooms/1/versions/{same_id}/restore")
                assert response.json()["restored"] is False
            assert await stored_generation(sessions) == before
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_expired_room_loses_its_generation():
    async def run():
        engine, sessions, app, version_id = await setup()
        try:
            with patch.object(collab_service, "SessionLocal", sessions):
                await CollabHub().ensure_loaded("gen-room", 1)
            async with sessions() as db:
                db.add(RoomActivity(room_id=1, last_active_at=utcnow() - timedelta(days=120)))
                await db.commit()
                removed = await cleanup_inactive_rooms(db, apply=True, only_slug="gen-room")
            assert [r[1] for r in removed] == ["gen-room"]
            assert await stored_generation(sessions) is None
        finally:
            await engine.dispose()
    asyncio.run(run())
