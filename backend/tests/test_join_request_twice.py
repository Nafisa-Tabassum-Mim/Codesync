"""Two join calls from the same person at the same moment.

In `npm run dev` React runs the room page's join twice, so two requests race
to create the same join request. The second one hits the unique
(room_id, user_id) index; it must answer with the request the first one made,
not crash with a 500.
"""
import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401  (registers tables)
from app.core.database import Base
from app.models.room import Room
from app.models.room_join_request import RoomJoinRequest
from app.models.user import User
from app.services import join_request_service


def test_second_join_request_at_once_returns_the_first_one(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)

        async with Session() as db:
            owner = User(name="Owner", email="owner@example.com", password_hash="x")
            asker = User(name="Asker", email="asker@example.com", password_hash="x")
            db.add_all([owner, asker])
            await db.flush()
            room = Room(slug="twice-room", name="Twice", owner_id=owner.id)
            db.add(room)
            await db.flush()
            first = RoomJoinRequest(
                room_id=room.id, user_id=asker.id, invite_type="edit",
                requested_role="editor", status="pending",
            )
            db.add(first)
            await db.commit()
            first_id, room_id, asker_id = first.id, room.id, asker.id

        # the race: this call looked before the other request's row was saved
        real_get_request = join_request_service.get_request
        calls = {"n": 0}

        async def get_request_racing(db, room_id, user_id):
            calls["n"] += 1
            if calls["n"] == 1:
                return None
            return await real_get_request(db, room_id, user_id)

        monkeypatch.setattr(join_request_service, "get_request", get_request_racing)

        try:
            async with Session() as db:
                room = await db.get(Room, room_id)
                asker = await db.get(User, asker_id)
                request = await join_request_service.create_or_get_pending(
                    db, room, asker, invite_type="edit", requested_role="editor",
                )
                assert request.id == first_id
                assert request.status == "pending"
                # room and user are still usable afterwards (the caller reads them)
                assert room.slug == "twice-room"
                assert asker.name == "Asker"
        finally:
            await engine.dispose()

    asyncio.run(scenario())
