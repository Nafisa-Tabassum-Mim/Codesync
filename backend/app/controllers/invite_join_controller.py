from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.invite_join import (
    InviteJoinRoomResponse,
    InviteLinkJoinRequest,
    RecentlyJoinedListResponse,
)
from app.services import invite_join_service

router = APIRouter(prefix="/api/rooms", tags=["invite-join"])


@router.post("/join-invite", response_model=InviteJoinRoomResponse)
async def join_room_via_invite(
    payload: InviteLinkJoinRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Join a room by pasting its invite link or room slug."""
    try:
        return await invite_join_service.join_room_via_invite_link(
            db, user, payload.invite_link
        )
    except invite_join_service.InvalidOrExpiredInviteError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/recently-joined", response_model=RecentlyJoinedListResponse)
async def list_recently_joined_rooms(
    limit: int = Query(default=5, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return rooms the user most recently joined via invite links."""
    return await invite_join_service.get_recently_joined_rooms(db, user, limit=limit)
