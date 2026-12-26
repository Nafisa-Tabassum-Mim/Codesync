from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import access_service

router = APIRouter(prefix="/api/rooms", tags=["access"])


class SetPasswordRequest(BaseModel):
    password: str | None = None


class ChangeRoleRequest(BaseModel):
    role: str


class ApprovalRequest(BaseModel):
    require_approval: bool


@router.get("/{slug}/access")
async def get_room_access(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await access_service.get_room_access_info(db, user, slug)
    except access_service.AccessRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessForbidden as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessValidationError as exc:
        raise HTTPException(422, str(exc))


@router.put("/{slug}/access/password")
async def set_room_password(
    slug: str,
    payload: SetPasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await access_service.update_room_password(db, user, slug, payload.password)
    except access_service.AccessRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessForbidden as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessValidationError as exc:
        raise HTTPException(422, str(exc))


@router.patch("/{slug}/members/{target_user_id}/role")
async def update_member_role(
    slug: str,
    target_user_id: int,
    payload: ChangeRoleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await access_service.change_member_role(
            db, user, slug, target_user_id, payload.role
        )
    except access_service.AccessRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessForbidden as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessValidationError as exc:
        raise HTTPException(422, str(exc))


@router.post("/{slug}/access/regenerate/{invite_type}")
async def regenerate_invitation(
    slug: str,
    invite_type: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await access_service.regenerate_invite(db, user, slug, invite_type)
    except access_service.AccessRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessForbidden as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessValidationError as exc:
        raise HTTPException(422, str(exc))


@router.put("/{slug}/access/approval")
async def set_join_approval(
    slug: str,
    payload: ApprovalRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await access_service.set_require_approval(
            db, user, slug, payload.require_approval
        )
    except access_service.AccessRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessForbidden as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessValidationError as exc:
        raise HTTPException(422, str(exc))
