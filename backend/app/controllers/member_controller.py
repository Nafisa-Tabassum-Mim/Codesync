from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import member_service

router = APIRouter(prefix="/api/rooms", tags=["members"])


@router.get("/{slug}/members")
async def list_room_members(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await member_service.list_members(db, user, slug)
    except member_service.MemberRoomNotFound as exc:
        raise HTTPException(404, str(exc))


@router.post("/{slug}/leave", status_code=204)
async def leave_room(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await member_service.leave_room(db, user, slug)
    except member_service.MemberRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except member_service.MemberActionError as exc:
        raise HTTPException(400, str(exc))
    return Response(status_code=204)


@router.delete("/{slug}/members/{target_user_id}", status_code=204)
async def remove_room_member(
    slug: str,
    target_user_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await member_service.remove_member(db, user, slug, target_user_id)
    except member_service.MemberRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except member_service.MemberForbidden as exc:
        raise HTTPException(403, str(exc))
    except member_service.MemberNotFound as exc:
        raise HTTPException(404, str(exc))
    except member_service.MemberActionError as exc:
        raise HTTPException(400, str(exc))
    return Response(status_code=204)


@router.get("/{slug}/removed")
async def list_removed_members(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await member_service.list_removed_members(db, user, slug)
    except member_service.MemberRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except member_service.MemberForbidden as exc:
        raise HTTPException(403, str(exc))


@router.delete("/{slug}/removed/{target_user_id}", status_code=204)
async def allow_member_back(
    slug: str,
    target_user_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await member_service.allow_member_back(db, user, slug, target_user_id)
    except member_service.MemberRoomNotFound as exc:
        raise HTTPException(404, str(exc))
    except member_service.MemberForbidden as exc:
        raise HTTPException(403, str(exc))
    except member_service.MemberNotFound as exc:
        raise HTTPException(404, str(exc))
    return Response(status_code=204)
