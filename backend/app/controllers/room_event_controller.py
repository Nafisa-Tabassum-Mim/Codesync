"""Activity feed route (Feature 13f).

    GET /api/activity               events from every room you own or joined
    GET /api/activity?room=<slug>   events from one of those rooms
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import room_events

router = APIRouter(prefix="/api/activity", tags=["activity"])


@router.get("")
async def activity_feed(
    room: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=room_events.MAX_FEED),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_events.list_feed(db, user, room_slug=room, limit=limit)
    except room_events.RoomNotFound:
        raise HTTPException(404, "Room not found")


@router.get("/members")
async def member_activity(
    room: str | None = Query(default=None, max_length=64),
    limit_per_member: int = Query(default=12, ge=1, le=30),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_events.list_member_activity(
            db, user, room_slug=room, limit_per_member=limit_per_member
        )
    except room_events.RoomNotFound:
        raise HTTPException(404, "Room not found")
