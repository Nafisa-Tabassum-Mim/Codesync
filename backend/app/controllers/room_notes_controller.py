from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.room_notes import (
    RoomInfoWithDescriptionResponse,
    UpdateRoomDescriptionRequest,
)
from app.services import room_notes_service

router = APIRouter(prefix="/api/rooms", tags=["room-notes"])


@router.get("/{slug}/info", response_model=RoomInfoWithDescriptionResponse)
async def get_room_info(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return full Room Info including complete description/notes and edit permissions."""
    try:
        return await room_notes_service.get_room_info(db, user, slug)
    except room_notes_service.RoomNoteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except room_notes_service.RoomNoteForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.patch("/{slug}/description", response_model=RoomInfoWithDescriptionResponse)
async def update_room_description(
    slug: str,
    payload: UpdateRoomDescriptionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a room's description/notes (Owner or Admin only)."""
    try:
        return await room_notes_service.update_room_description(
            db, user, slug, payload.description
        )
    except room_notes_service.RoomNoteNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except room_notes_service.RoomNoteForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
