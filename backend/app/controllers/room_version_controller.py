from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import room_versions

router = APIRouter(tags=["versions"])


@router.post("/{room_id}/versions", status_code=201)
async def create_version(
    room_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_versions.create_version(db, user, room_id)
    except room_versions.VersionNotFound as exc:
        raise HTTPException(404, str(exc))
    except room_versions.VersionForbidden as exc:
        raise HTTPException(403, str(exc))
    except room_versions.VersionConflict as exc:
        raise HTTPException(409, str(exc))
    except room_versions.VersionTooLarge as exc:
        raise HTTPException(413, str(exc))


@router.get("/{room_id}/versions")
async def get_versions(
    room_id: int,
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_versions.get_versions(db, user, room_id, limit)
    except room_versions.VersionNotFound as exc:
        raise HTTPException(404, str(exc))


@router.get("/{room_id}/versions/{version_id}")
async def get_version_detail(
    room_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_versions.get_version_detail(db, user, room_id, version_id)
    except room_versions.VersionNotFound as exc:
        raise HTTPException(404, str(exc))


@router.post("/{room_id}/versions/{version_id}/restore")
async def restore_version(
    room_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_versions.restore_version(db, user, room_id, version_id)
    except room_versions.VersionNotFound as exc:
        raise HTTPException(404, str(exc))
    except room_versions.VersionForbidden as exc:
        raise HTTPException(403, str(exc))
    except room_versions.VersionConflict as exc:
        raise HTTPException(409, str(exc))
    except room_versions.VersionInvalid as exc:
        raise HTTPException(422, str(exc))
