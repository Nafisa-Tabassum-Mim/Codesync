from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.room import Room
from app.models.room_join_request import RoomJoinRequest
from app.models.user import User
from app.services import join_request_service

router = APIRouter(prefix="/api/rooms", tags=["join-requests"])


class ReviewJoinRequest(BaseModel):
    reason: str | None = None


async def _get_owner_room(db: AsyncSession, slug: str, owner: User) -> Room:
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise HTTPException(404, "Room not found")
    if room.owner_id != owner.id:
        raise HTTPException(403, "Only the room owner can review join requests")
    return room


@router.get("/join-requests/pending")
async def list_all_pending_join_requests(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(RoomJoinRequest, Room, User)
            .join(Room, Room.id == RoomJoinRequest.room_id)
            .join(User, User.id == RoomJoinRequest.user_id)
            .where(
                Room.owner_id == user.id,
                RoomJoinRequest.status == "pending",
            )
            .order_by(RoomJoinRequest.requested_at.asc())
        )
    ).all()
    return [
        join_request_service.serialize_request(request, room, requester, owner_name=user.name)
        for request, room, requester in rows
    ]


@router.get("/{slug}/join-requests")
async def list_join_requests(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await _get_owner_room(db, slug, user)
    return await join_request_service.list_pending(db, user, room)


@router.post("/{slug}/join-requests/{request_id}/accept")
async def accept_join_request(
    slug: str,
    request_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await _get_owner_room(db, slug, user)
    try:
        return await join_request_service.approve_request(db, user, room, request_id)
    except join_request_service.JoinRequestNotFound as exc:
        raise HTTPException(404, str(exc))
    except join_request_service.JoinRequestForbidden as exc:
        raise HTTPException(409, str(exc))


@router.post("/{slug}/join-requests/{request_id}/reject")
async def reject_join_request(
    slug: str,
    request_id: int,
    payload: ReviewJoinRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await _get_owner_room(db, slug, user)
    try:
        return await join_request_service.reject_request(
            db,
            user,
            room,
            request_id,
            payload.reason if payload else None,
        )
    except join_request_service.JoinRequestNotFound as exc:
        raise HTTPException(404, str(exc))
    except join_request_service.JoinRequestForbidden as exc:
        raise HTTPException(409, str(exc))


@router.get("/{slug}/join-request")
async def current_join_request(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise HTTPException(404, "Room not found")
    request = await join_request_service.get_request(db, room.id, user.id)
    if request is None:
        return {"status": "none"}
    requester = await db.get(User, request.user_id)
    owner = await db.get(User, room.owner_id)
    return join_request_service.serialize_request(
        request, room, requester, owner_name=owner.name if owner else None
    )