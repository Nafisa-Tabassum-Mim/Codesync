from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.shared_rooms import (
    JoinByInviteLinkRequest,
    RecentlyJoinedRoomsResponse,
    RoomInformationResponse,
    SharedActivityResponse,
    SharedRoomItem,
    SharedRoomsListResponse,
    SortOrder,
)
from app.services import shared_rooms_service

router = APIRouter(prefix="/api/rooms/shared", tags=["shared-rooms"])


@router.post("/join-link", response_model=SharedRoomItem)
async def join_room_by_invite_link(
    payload: JoinByInviteLinkRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Join a room by pasting its full invite link or room slug."""
    try:
        return await shared_rooms_service.join_by_invite_link(
            db, user, payload.invite_link
        )
    except shared_rooms_service.InvalidInviteLinkError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except shared_rooms_service.SharedRoomNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/recent", response_model=RecentlyJoinedRoomsResponse)
async def recently_joined_rooms(
    limit: int = Query(default=6, ge=1, le=24),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return recently joined / accessed shared rooms."""
    return await shared_rooms_service.list_recently_joined_rooms(db, user, limit=limit)


@router.get("/list", response_model=SharedRoomsListResponse)
async def enhanced_shared_rooms_list(
    q: str = Query(default="", max_length=100),
    language: str = Query(default="all", max_length=30),
    sort_by: SortOrder = Query(default="recent"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Search, filter, and sort shared rooms."""
    return await shared_rooms_service.list_enhanced_shared_rooms(
        db, user, q=q, language=language, sort_by=sort_by
    )


@router.get("/activity", response_model=SharedActivityResponse)
async def shared_recent_activity(
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return recent activity feed across shared rooms."""
    return await shared_rooms_service.get_shared_recent_activity(db, user, limit=limit)


@router.get("/{slug}/info", response_model=RoomInformationResponse)
async def room_information(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return detailed room metadata, members list, and room-specific activity."""
    try:
        return await shared_rooms_service.get_room_information(db, user, slug)
    except shared_rooms_service.SharedRoomNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except shared_rooms_service.SharedRoomForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/{slug}/visit")
async def visit_shared_room(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Record a visit to a shared room to keep Recently Joined & Activity accurate."""
    try:
        return await shared_rooms_service.record_room_visit(db, user, slug)
    except shared_rooms_service.SharedRoomNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except shared_rooms_service.SharedRoomForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.delete("/{slug}/leave", status_code=204)
async def leave_room(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Leave a room shared with the current user."""
    try:
        await shared_rooms_service.leave_shared_room(db, user, slug)
    except shared_rooms_service.SharedRoomNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except shared_rooms_service.OwnerCannotLeaveError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return Response(status_code=204)
