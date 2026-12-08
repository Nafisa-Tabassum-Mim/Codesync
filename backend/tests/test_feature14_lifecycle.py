import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models.room import Room
from app.models.room_activity import RoomActivity, utcnow
from app.models.user import User
from app.services.room_lifecycle import (
    initialize_room_activity,
    preview_inactive_rooms,
    touch_room_activity,
)
from app.services.room_persistence import save_snapshot


async def setup_database():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory


def test_existing_rooms_receive_activity_without_deletion():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add(User(id=1, name="Test", email="lifecycle@test.com", password_hash="hashed"))
                db.add(Room(id=1, slug="existing", name="Old Room", owner_id=1))
                await db.commit()
                assert await initialize_room_activity(db) == 1
                assert await initialize_room_activity(db) == 0
                assert await db.get(Room, 1) is not None
                assert await db.get(RoomActivity, 1) is not None
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_inactive_room_preview_and_touch():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add(User(id=1, name="Test", email="lifecycle@test.com", password_hash="hashed"))
                db.add(Room(id=1, slug="inactive", name="Dormant Room", owner_id=1))
                await db.commit()
                await initialize_room_activity(db)
                old = (utcnow() - timedelta(days=100))
                activity = await db.get(RoomActivity, 1)
                activity.last_active_at = old
                await db.commit()
                found = await preview_inactive_rooms(db, inactive_days=90)
                assert len(found) == 1
                assert found[0][0] == 1
                await touch_room_activity(db, 1)
                await db.commit()
                assert await preview_inactive_rooms(db, inactive_days=90) == []
                assert await db.get(Room, 1) is not None
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_snapshot_is_preserved_with_activity_row():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add(User(id=1, name="Test", email="lifecycle@test.com", password_hash="hashed"))
                db.add(Room(id=1, slug="snapshot", name="Saved Room", owner_id=1))
                await db.commit()
                await initialize_room_activity(db)
                await save_snapshot(db, 1, b"saved document")
                activity = await db.scalar(select(RoomActivity).where(RoomActivity.room_id == 1))
                assert activity is not None
                assert await db.get(Room, 1) is not None
        finally:
            await engine.dispose()
    asyncio.run(run())
