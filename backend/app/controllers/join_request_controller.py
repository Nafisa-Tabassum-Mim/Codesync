from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.room import Room
from app.models.user import User
from app.schemas.join_request import ReviewJoinRequest
from app.services import join_request_service

router = APIRouter(prefix="/api/rooms", tags=["join-requests"])


async def _get_owner_room(db: AsyncSession, slug: str, owner: User) -> Room:
    try:
        return await join_request_service.get_owner_room(db, owner, slug)
    except join_request_service.JoinRequestNotFound as exc:
        raise HTTPException(404, str(exc))
    except join_request_service.NotRoomOwner as exc:
        raise HTTPException(403, str(exc))


@router.get("/join-requests/pending")
async def list_all_pending_join_requests(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await join_request_service.list_all_pending(db, user)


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
    try:
        return await join_request_service.get_own_request(db, user, slug)
    except join_request_service.JoinRequestNotFound as exc:
        raise HTTPException(404, str(exc))
