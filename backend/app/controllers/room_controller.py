from fastapi import APIRouter, Body, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.room import CreateRoomRequest, JoinRoomRequest, RoomResponse
from app.services import access_service, room_service
from app.controllers import room_version_controller

# every route needs a logged-in user (401 otherwise)
router = APIRouter(prefix="/api/rooms", tags=["rooms"])
router.include_router(room_version_controller.router)


@router.get("", response_model=list[RoomResponse])
async def my_rooms(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await room_service.list_owned_rooms(db, user)


@router.get("/shared", response_model=list[RoomResponse])
async def shared_rooms(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await room_service.list_shared_rooms(db, user)


@router.post("", response_model=RoomResponse, status_code=201)
async def create_room(
    data: CreateRoomRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_service.create_room(db, user, data)
    except room_service.RoomLimitReached:
        raise HTTPException(
            409,
            f"You can have at most {room_service.MAX_ROOMS_PER_USER} rooms. "
            "Delete one to create another.",
        )


@router.delete("/{room_id}", status_code=204)
async def remove_room(
    room_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await room_service.delete_room(db, user, room_id)
    except room_service.RoomNotFound:
        raise HTTPException(404, "Room not found")
    return Response(status_code=204)


@router.post("/{slug}/join", response_model=RoomResponse)
async def join_room(
    slug: str,
    payload: JoinRoomRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await room_service.join_room(
            db,
            user,
            slug,
            invite=payload.invite if payload else None,
            password=payload.password if payload else None,
        )
    except room_service.RoomNotFound:
        raise HTTPException(404, "Room not found")
    except (
        room_service.RoomRemoved,
        access_service.AccessForbidden,
        access_service.AccessRemovedError,
        access_service.PasswordRequiredError,
        access_service.WrongPasswordError,
    ) as exc:
        raise HTTPException(403, str(exc))
    except access_service.AccessPendingError as exc:
        return JSONResponse(
            status_code=202,
            content={
                "status": "pending",
                "message": "Your request has been sent to the room owner. You can enter after approval.",
                "request": exc.request,
            },
        )
    except access_service.InvalidInviteError as exc:
        raise HTTPException(404, str(exc))
    except access_service.AccessRateLimitedError as exc:
        raise HTTPException(429, str(exc))