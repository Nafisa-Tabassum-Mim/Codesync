import asyncio

from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models
from app.core.database import Base
from app.models.room import Room
from app.models.room_snapshot import RoomSnapshot
from app.models.user import User
from app.services.room_versions import (
    get_room_version,
    list_room_versions,
    save_room_version,
)


async def setup_database():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add(User(id=1, name="Owner", email="versions@test.com", password_hash="hash"))
        await db.commit()
        db.add_all([
            Room(id=1, slug="room-one", name="One", owner_id=1),
            Room(id=2, slug="room-two", name="Two", owner_id=1),
        ])
        await db.commit()
    return engine, sessions


def test_save_list_and_load_versions_by_room():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                first = await save_room_version(db, 1, b"yjs-state-1")
                await db.commit()
                second = await save_room_version(db, 1, b"yjs-state-2")
                await db.commit()
                await save_room_version(db, 2, b"other-room")
                await db.commit()

                items = await list_room_versions(db, 1)
                assert [item.state for item in items] == [b"yjs-state-2", b"yjs-state-1"]
                assert (await get_room_version(db, 1, first.id)).state == b"yjs-state-1"
                assert await get_room_version(db, 2, second.id) is None
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_duplicate_state_is_not_saved_twice():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                assert await save_room_version(db, 1, b"same") is not None
                await db.commit()
                assert await save_room_version(db, 1, b"same") is None
                assert len(await list_room_versions(db, 1)) == 1
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_version_limit_preserves_recent_history():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                for i in range(5):
                    await save_room_version(db, 1, f"state-{i}".encode(), keep_latest=3)
                    await db.commit()
                assert [x.state for x in await list_room_versions(db, 1)] == [
                    b"state-4", b"state-3", b"state-2"
                ]
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_version_record_does_not_change_live_snapshot():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add(RoomSnapshot(room_id=1, state=b"live-code"))
                await db.commit()
                await save_room_version(db, 1, b"old-code")
                await db.commit()
                live = await db.get(RoomSnapshot, 1)
                assert live.state == b"live-code"
        finally:
            await engine.dispose()
    asyncio.run(run())
