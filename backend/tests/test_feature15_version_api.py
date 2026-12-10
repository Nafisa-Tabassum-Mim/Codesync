import asyncio
import base64

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models
from app.controllers.room_controller import router
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.user import User
from app.services.room_versions import save_room_version


async def prepare():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all([
            User(id=1, name="Owner", email="owner-api@test.com", password_hash="hash"),
            User(id=2, name="Member", email="member-api@test.com", password_hash="hash"),
            User(id=3, name="Other", email="other-api@test.com", password_hash="hash"),
        ])
        await db.commit()
        db.add_all([
            Room(id=1, slug="api-one", name="Room One", owner_id=1),
            Room(id=2, slug="api-two", name="Room Two", owner_id=3),
        ])
        await db.commit()
        db.add(RoomMember(room_id=1, user_id=2))
        await save_room_version(db, 1, b"first-version")
        await save_room_version(db, 1, b"second-version")
        await save_room_version(db, 2, b"private-version")
        await db.commit()

    app = FastAPI()
    app.include_router(router)
    current_user = {"id": 1}

    async def override_db():
        async with sessions() as db:
            yield db

    async def override_user():
        if current_user["id"] is None:
            raise HTTPException(401, "Not authenticated")
        async with sessions() as db:
            return await db.get(User, current_user["id"])

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return engine, app, current_user


def test_owner_can_list_and_read_versions():
    async def run():
        engine, app, current_user = await prepare()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.get("/api/rooms/1/versions")
                assert response.status_code == 200
                versions = response.json()
                assert len(versions) == 2
                assert versions[0]["id"] > versions[1]["id"]
                assert "state_base64" not in versions[0]
                detail = await client.get(f"/api/rooms/1/versions/{versions[0]['id']}")
                assert detail.status_code == 200
                assert base64.b64decode(detail.json()["state_base64"]) == b"second-version"
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_member_can_read_but_other_user_cannot():
    async def run():
        engine, app, current_user = await prepare()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                current_user["id"] = 2
                assert (await client.get("/api/rooms/1/versions")).status_code == 200
                assert (await client.get("/api/rooms/2/versions")).status_code == 404
                current_user["id"] = 3
                assert (await client.get("/api/rooms/1/versions")).status_code == 404
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_missing_versions_and_invalid_limit():
    async def run():
        engine, app, current_user = await prepare()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                assert (await client.get("/api/rooms/1/versions/9999")).status_code == 404
                assert (await client.get("/api/rooms/1/versions?limit=0")).status_code == 422
                assert (await client.get("/api/rooms/9999/versions")).status_code == 404
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_login_is_required():
    async def run():
        engine, app, current_user = await prepare()
        try:
            current_user["id"] = None
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                assert (await client.get("/api/rooms/1/versions")).status_code == 401
        finally:
            await engine.dispose()
    asyncio.run(run())
