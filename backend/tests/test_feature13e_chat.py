"""Feature 13e: Room Chat tests."""
import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.controllers import chat_controller
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_activity import RoomActivity
from app.models.room_message import RoomMessage
from app.models.user import User
from app.services import chat_service
from app.services.room_expiration import cleanup_inactive_rooms


def _run(coro):
    return asyncio.run(coro)


async def _make_env():
    chat_service.reset_rate_limits()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        owner = User(name="Mim", email="mim@example.com", password_hash="x")
        member = User(name="Zabin", email="zabin@example.com", password_hash="x")
        outsider = User(name="Outsider", email="out@example.com", password_hash="x")
        db.add_all([owner, member, outsider])
        await db.flush()

        room = Room(slug="chat-room", name="Chat Room", language="python", owner_id=owner.id)
        db.add(room)
        await db.flush()

        db.add(RoomMember(room_id=room.id, user_id=member.id))
        await db.commit()
        await db.refresh(owner)
        await db.refresh(member)
        await db.refresh(outsider)
        await db.refresh(room)

    app = FastAPI()
    app.include_router(chat_controller.router)

    current = {"user": owner}

    async def override_db():
        async with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    return app, Session, engine, owner, member, outsider, room, current


def test_text_cleaning_and_validation():
    assert chat_service.clean_text("  hello world  ") == "hello world"
    with pytest.raises(chat_service.ChatValidationError):
        chat_service.clean_text("   ")
    with pytest.raises(chat_service.ChatValidationError):
        chat_service.clean_text("a" * 1001)
    assert chat_service.clean_text("a" * 1000) == "a" * 1000


def test_rate_limit_5_per_5_seconds():
    chat_service.reset_rate_limits()
    for i in range(5):
        chat_service.check_rate_limit(42, now=100.0 + i * 0.5)
    with pytest.raises(chat_service.ChatRateLimited):
        chat_service.check_rate_limit(42, now=103.0)
    # After 5 seconds from first message, sending succeeds again
    chat_service.check_rate_limit(42, now=105.1)


def test_message_order_pagination_and_outsider_404():
    async def scenario():
        app, Session, engine, owner, member, outsider, room, current = await _make_env()
        try:
            async with Session() as db:
                for i in range(60):
                    db.add(
                        RoomMessage(
                            room_id=room.id,
                            user_id=member.id if i % 2 else owner.id,
                            user_name=member.name if i % 2 else owner.name,
                            text=f"msg-{i}",
                        )
                    )
                await db.commit()

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Member can list latest 50 in chronological order
                current["user"] = member
                r = await client.get(f"/api/rooms/{room.slug}/messages")
                assert r.status_code == 200
                data = r.json()
                assert data["has_more"] is True
                assert len(data["items"]) == 50
                assert [m["text"] for m in data["items"]] == [f"msg-{i}" for i in range(10, 60)]

                # Pagination with before=
                oldest_id = data["items"][0]["id"]
                r2 = await client.get(f"/api/rooms/{room.slug}/messages", params={"before": oldest_id})
                assert r2.status_code == 200
                data2 = r2.json()
                assert data2["has_more"] is False
                assert [m["text"] for m in data2["items"]] == [f"msg-{i}" for i in range(0, 10)]

                # Outsider gets 404
                current["user"] = outsider
                r3 = await client.get(f"/api/rooms/{room.slug}/messages")
                assert r3.status_code == 404
        finally:
            await engine.dispose()

    _run(scenario())


def test_post_message_validation_and_removed_member():
    async def scenario():
        from app.models.room_removed_member import RoomRemovedMember

        app, Session, engine, owner, member, outsider, room, current = await _make_env()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Member can post via HTTP fallback
                current["user"] = member
                r = await client.post(f"/api/rooms/{room.slug}/messages", json={"text": "  hello via http  "})
                assert r.status_code == 201
                body = r.json()
                assert body["text"] == "hello via http"
                assert body["user_name"] == member.name
                assert body["created_at"].endswith("Z")

                # Blank message is 400
                r_bad = await client.post(f"/api/rooms/{room.slug}/messages", json={"text": "   "})
                assert r_bad.status_code == 400

                # Outsider is 404
                current["user"] = outsider
                r_out = await client.post(f"/api/rooms/{room.slug}/messages", json={"text": "nope"})
                assert r_out.status_code == 404

                # Removed member cannot read or post
                async with Session() as db:
                    db.add(RoomRemovedMember(room_id=room.id, user_id=member.id))
                    await db.commit()
                current["user"] = member
                assert (await client.get(f"/api/rooms/{room.slug}/messages")).status_code == 404
                assert (await client.post(f"/api/rooms/{room.slug}/messages", json={"text": "hi"})).status_code == 404
        finally:
            await engine.dispose()

    _run(scenario())


def test_500_message_cap_and_expiration_cleanup():
    async def scenario():
        app, Session, engine, owner, _, _, room, _ = await _make_env()
        try:
            async with Session() as db:
                for i in range(505):
                    chat_service.reset_rate_limits()
                    await chat_service.save_message(
                        db, room.id, owner.id, f"m-{i}", user_name=owner.name
                    )

                total = await db.scalar(
                    select(func.count(RoomMessage.id)).where(RoomMessage.room_id == room.id)
                )
                assert total == 500
                oldest = await db.scalar(
                    select(RoomMessage.text)
                    .where(RoomMessage.room_id == room.id)
                    .order_by(RoomMessage.id.asc())
                    .limit(1)
                )
                assert oldest == "m-5"

                # Mark room inactive 100 days ago and run expiration cleanup
                old_time = datetime(2026, 1, 1, 0, 0, 0)
                db.add(RoomActivity(room_id=room.id, last_active_at=old_time))
                await db.commit()

                removed = await cleanup_inactive_rooms(
                    db,
                    inactive_days=90,
                    now=old_time + timedelta(days=100),
                    apply=True,
                    only_slug=room.slug,
                )
                assert len(removed) == 1
                remaining = await db.scalar(
                    select(func.count(RoomMessage.id)).where(RoomMessage.room_id == room.id)
                )
                assert remaining == 0
        finally:
            await engine.dispose()

    _run(scenario())
