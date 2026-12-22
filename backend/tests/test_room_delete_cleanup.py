"""Deleting a room removes everything that belongs to it, on SQLite too.

SQLite only runs ON DELETE CASCADE when foreign keys are switched on for the
connection. Without that, a deleted room's members and activity stayed in the
database, and the next new room could get the same id and inherit them.
"""
import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.core.database import Base, enable_sqlite_foreign_keys
from app.models.ai_explanation import AiExplanation
from app.models.room import Room, RoomMember
from app.models.room_activity import RoomActivity
from app.models.room_comment import RoomComment
from app.models.room_event import RoomEvent
from app.models.room_generation import RoomGeneration
from app.models.room_note import RoomNote
from app.models.room_snapshot import RoomSnapshot
from app.models.room_version import RoomVersion
from app.models.user import User
from app.services import room_service

CHILDREN = [RoomMember, RoomEvent, RoomActivity, RoomSnapshot, RoomVersion, RoomNote, RoomGeneration, AiExplanation, RoomComment]


async def make_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    enable_sqlite_foreign_keys(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add_all([
            User(id=1, name="Owner", email="o@test.com", password_hash="x"),
            User(id=2, name="Friend", email="f@test.com", password_hash="x"),
        ])
        await db.commit()
        db.add(Room(id=1, slug="old-room", name="Old", owner_id=1))
        await db.commit()
        db.add_all([
            RoomMember(room_id=1, user_id=2),
            RoomEvent(room_id=1, user_id=2, kind="run", detail={}),
            RoomActivity(room_id=1),
            RoomSnapshot(room_id=1, state=b"x"),
            RoomVersion(room_id=1, state=b"x"),
            RoomNote(room_id=1, description="notes"),
            RoomGeneration(room_id=1, generation="g1"),
            AiExplanation(room_id=1, user_id=2, language="python", status="ok"),
            RoomComment(room_id=1, file_id="main", line=1, anchor="a", line_text="x", author_id=2, text="hi"),
        ])
        await db.commit()
    return engine, sessions


async def rows_left(sessions, room_id):
    async with sessions() as db:
        return {
            model.__tablename__: await db.scalar(
                select(func.count()).select_from(model).where(model.room_id == room_id))
            for model in CHILDREN
        }


def test_deleting_a_room_removes_everything_that_belongs_to_it():
    async def go():
        engine, sessions = await make_db()
        assert set((await rows_left(sessions, 1)).values()) == {1}
        async with sessions() as db:
            owner = await db.get(User, 1)
            await room_service.delete_room(db, owner, 1)
        assert set((await rows_left(sessions, 1)).values()) == {0}
        await engine.dispose()
    asyncio.run(go())


def test_a_new_room_with_a_reused_id_starts_empty():
    async def go():
        engine, sessions = await make_db()
        async with sessions() as db:
            owner = await db.get(User, 1)
            await room_service.delete_room(db, owner, 1)
            db.add(Room(slug="new-room", name="New", owner_id=1))
            await db.commit()
            new = await db.scalar(select(Room).where(Room.slug == "new-room"))
        assert new.id == 1  # SQLite gives the freed id out again
        async with sessions() as db:  # ... but nothing of the old room comes with it
            assert await db.scalar(
                select(func.count()).select_from(RoomMember).where(RoomMember.room_id == new.id)) == 0
            assert await db.scalar(
                select(func.count()).select_from(RoomEvent).where(RoomEvent.room_id == new.id)) == 0
        await engine.dispose()
    asyncio.run(go())
