import asyncio
from types import SimpleNamespace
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
from app.services.collab_service import hub


async def setup():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all([
            User(id=1, name="Owner", email="checkpoint-owner@test.com", password_hash="hash"),
            User(id=2, name="Member", email="checkpoint-member@test.com", password_hash="hash"),
            User(id=3, name="Outsider", email="checkpoint-other@test.com", password_hash="hash"),
        ])
        await db.commit()
        db.add(Room(id=1, slug="checkpoint-room", name="Checkpoint", owner_id=1))
        await db.commit()
        db.add(RoomMember(room_id=1, user_id=2))
        await db.commit()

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
    return engine, sessions, app, current_user


def test_owner_saves_live_checkpoint_and_duplicate_is_skipped():
    async def run():
        engine, sessions, app, current_user = await setup()
        state = {"data": b"live-one"}
        live = SimpleNamespace(doc=SimpleNamespace(full_state=lambda: state["data"]))
        try:
            with patch.dict(hub._rooms, {"checkpoint-room": live}):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    saved = await client.post("/api/rooms/1/versions")
                    assert saved.status_code == 201
                    assert saved.json()["saved"] is True
                    repeated = await client.post("/api/rooms/1/versions")
                    assert repeated.status_code == 201
                    assert repeated.json()["saved"] is False
                    state["data"] = b"live-two"
                    saved_again = await client.post("/api/rooms/1/versions")
                    assert saved_again.status_code == 201
                    versions = (await client.get("/api/rooms/1/versions")).json()
                    assert len(versions) == 2
                    assert versions[0]["id"] == saved_again.json()["id"]
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_owner_can_save_offline_snapshot():
    async def run():
        engine, sessions, app, current_user = await setup()
        try:
            async with sessions() as db:
                db.add(RoomSnapshot(room_id=1, state=b"stored-snapshot"))
                await db.commit()
            with patch.dict(hub._rooms, {}, clear=True):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post("/api/rooms/1/versions")
                    assert response.status_code == 201
                    assert response.json()["saved"] is True
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_checkpoint_access_and_empty_room():
    async def run():
        engine, sessions, app, current_user = await setup()
        try:
            with patch.dict(hub._rooms, {}, clear=True):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    assert (await client.post("/api/rooms/1/versions")).status_code == 409
                    current_user["id"] = 2
                    assert (await client.post("/api/rooms/1/versions")).status_code == 403
                    current_user["id"] = 3
                    assert (await client.post("/api/rooms/1/versions")).status_code == 404
                    current_user["id"] = None
                    assert (await client.post("/api/rooms/1/versions")).status_code == 401
        finally:
            await engine.dispose()
    asyncio.run(run())
