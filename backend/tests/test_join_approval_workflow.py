import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.controllers import access_controller, join_request_controller, room_controller
from app.core.database import Base, get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_access import RoomAccess, RoomRole
from app.models.room_join_request import RoomJoinRequest
from app.models.user import User


def _run(coro):
    return asyncio.run(coro)


def test_pending_accept_and_reject_join_requests():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)

        async with Session() as db:
            owner = User(name="Owner", email="owner@example.com", password_hash="x")
            requester = User(name="Requester", email="requester@example.com", password_hash="x")
            other = User(name="Other", email="other@example.com", password_hash="x")
            db.add_all([owner, requester, other])
            await db.flush()
            room = Room(slug="approval-room", name="Approval Room", owner_id=owner.id)
            db.add(room)
            await db.flush()
            db.add(RoomAccess(room_id=room.id, edit_code="edit-code", view_code="view-code", require_approval=False))
            await db.commit()

        app = FastAPI()
        app.include_router(room_controller.router)
        app.include_router(access_controller.router)
        app.include_router(join_request_controller.router)
        current = {"user": owner}

        async def override_db():
            async with Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = lambda: current["user"]

        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                approval_disabled = await client.put(
                    "/api/rooms/approval-room/access/approval",
                    json={"require_approval": False},
                )
                assert approval_disabled.status_code == 422

                current["user"] = requester
                missing_key = await client.post("/api/rooms/approval-room/join")
                assert missing_key.status_code == 404

                invalid_key = await client.post(
                    "/api/rooms/approval-room/join",
                    json={"invite": "wrong-key"},
                )
                assert invalid_key.status_code == 404

                first = await client.post(
                    "/api/rooms/approval-room/join",
                    json={"invite": "edit-code"},
                )
                assert first.status_code == 202
                assert first.json()["status"] == "pending"
                assert first.json()["request"]["requested_role"] == "editor"
                async with Session() as db:
                    access = await db.scalar(
                        select(RoomAccess).where(RoomAccess.room_id == 1)
                    )
                    assert access.require_approval is True

                repeated = await client.post(
                    "/api/rooms/approval-room/join",
                    json={"invite": "edit-code"},
                )
                assert repeated.status_code == 202
                assert repeated.json()["request"]["id"] == first.json()["request"]["id"]

                current["user"] = owner
                dashboard_pending = await client.get("/api/rooms/join-requests/pending")
                assert dashboard_pending.status_code == 200
                assert len(dashboard_pending.json()) == 1
                pending = await client.get("/api/rooms/approval-room/join-requests")
                assert pending.status_code == 200
                assert len(pending.json()) == 1

                request_id = pending.json()[0]["id"]
                accepted = await client.post(
                    f"/api/rooms/approval-room/join-requests/{request_id}/accept"
                )
                assert accepted.status_code == 200
                assert accepted.json()["status"] == "approved"

                async with Session() as db:
                    member = await db.scalar(
                        select(RoomMember).where(
                            RoomMember.room_id == 1,
                            RoomMember.user_id == requester.id,
                        )
                    )
                    assert member is not None
                    role = await db.scalar(
                        select(RoomRole).where(
                            RoomRole.room_id == 1,
                            RoomRole.user_id == requester.id,
                        )
                    )
                    assert role.role == "editor"

                current["user"] = requester
                entered = await client.post(
                    "/api/rooms/approval-room/join",
                    json={"invite": "edit-code"},
                )
                assert entered.status_code == 200
                assert entered.json()["role"] == "editor"

                current["user"] = other
                rejected_request = await client.post(
                    "/api/rooms/approval-room/join",
                    json={"invite": "view-code"},
                )
                assert rejected_request.status_code == 202
                request_id = rejected_request.json()["request"]["id"]

                current["user"] = requester
                unauthorized_review = await client.post(
                    f"/api/rooms/approval-room/join-requests/{request_id}/accept"
                )
                assert unauthorized_review.status_code == 403

                current["user"] = owner
                rejected = await client.post(
                    f"/api/rooms/approval-room/join-requests/{request_id}/reject",
                    json={"reason": "Not part of this project"},
                )
                assert rejected.status_code == 200
                assert rejected.json()["status"] == "rejected"

                async with Session() as db:
                    join_requests = (
                        await db.scalars(
                            select(RoomJoinRequest).where(
                                RoomJoinRequest.room_id == 1
                            )
                        )
                    ).all()
                    assert len(join_requests) == 2
        finally:
            await engine.dispose()

    _run(scenario())
