from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import chat_service
from app.services.collab_service import hub

router = APIRouter(prefix="/api/rooms", tags=["chat"])


class CreateMessageRequest(BaseModel):
    text: str


@router.get("/{slug}/messages")
async def list_room_messages(
    slug: str,
    before: int | None = Query(default=None, ge=1),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await chat_service.list_messages(db, user, slug, before=before)
    except chat_service.ChatRoomNotFound:
        raise HTTPException(404, "Room not found")


@router.post("/{slug}/messages", status_code=201)
async def create_room_message(
    slug: str,
    payload: CreateMessageRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        saved_msg = await chat_service.post_message(db, user, slug, payload.text)
    except chat_service.ChatRoomNotFound:
        raise HTTPException(404, "Room not found")
    except chat_service.ChatValidationError as exc:
        raise HTTPException(400, str(exc))
    except chat_service.ChatRateLimited as exc:
        raise HTTPException(429, str(exc))
    await hub.broadcast(slug, {"type": "chat", "message": saved_msg})
    return saved_msg
