import asyncio
from datetime import timedelta

from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models.room import Room, RoomMember
from app.models.room_activity import RoomActivity, utcnow
from app.models.room_snapshot import RoomSnapshot
from app.models.user import User
from app.services.room_expiration import cleanup_inactive_rooms


async def setup_database():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def test_preview_does_not_remove_rooms():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add(User(id=1, name="Test", email="a@test.com", password_hash="hash"))
                await db.flush()
                db.add_all([
                    Room(id=1, slug="old", name="Old", owner_id=1),
                    Room(id=2, slug="current", name="Current", owner_id=1),
                ])
                await db.commit()
                db.add_all([
                    RoomActivity(room_id=1, last_active_at=utcnow() - timedelta(days=100)),
                    RoomActivity(room_id=2, last_active_at=utcnow()),
                ])
                await db.commit()
                rooms = await cleanup_inactive_rooms(db)
                assert [r[1] for r in rooms] == ["old"]
                assert await db.get(Room, 1) is not None
                assert await db.get(Room, 2) is not None
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_delete_expired_room_keeps_recent_room():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                db.add_all([
                    User(id=1, name="Owner", email="a@test.com", password_hash="hash"),
                    User(id=2, name="Editor", email="b@test.com", password_hash="hash"),
                ])
                await db.flush()
                db.add_all([
                    Room(id=1, slug="old", name="Old", owner_id=1),
                    Room(id=2, slug="current", name="Current", owner_id=1),
                ])
                await db.commit()
                db.add(RoomMember(room_id=1, user_id=2))
                db.add_all([
                    RoomActivity(room_id=1, last_active_at=utcnow() - timedelta(days=100)),
                    RoomActivity(room_id=2, last_active_at=utcnow()),
                ])
                db.add(RoomSnapshot(room_id=1, state=b"saved-code"))
                await db.commit()

                removed = await cleanup_inactive_rooms(db, apply=True, only_slug="old")
                assert len(removed) == 1
                assert await db.get(Room, 1) is None
                assert await db.get(RoomActivity, 1) is None
                assert await db.get(RoomSnapshot, 1) is None
                assert await db.get(Room, 2) is not None
                assert await db.get(User, 1) is not None
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_cleanup_rejects_unsafe_delete():
    async def run():
        engine, sessions = await setup_database()
        try:
            async with sessions() as db:
                try:
                    await cleanup_inactive_rooms(db, inactive_days=1, apply=True, only_slug="x")
                    assert False
                except ValueError:
                    pass
                try:
                    await cleanup_inactive_rooms(db, apply=True)
                    assert False
                except ValueError:
                    pass
        finally:
            await engine.dispose()
    asyncio.run(run())
