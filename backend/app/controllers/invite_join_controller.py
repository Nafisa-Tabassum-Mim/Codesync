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
from app.services import access_service, invite_join_service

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
            db,
            user,
            payload.invite_link,
            invite=payload.invite,
            password=payload.password,
        )
    except invite_join_service.InvalidOrExpiredInviteError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (
        invite_join_service.RemovedFromRoomError,
        access_service.AccessForbidden,
        access_service.AccessRemovedError,
        access_service.PasswordRequiredError,
        access_service.WrongPasswordError,
    ) as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except access_service.AccessPendingError as exc:
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=202,
            content={
                "status": "pending",
                "message": "Your request has been sent to the room owner. You can enter after approval.",
                "request": exc.request,
            },
        )
    except access_service.InvalidInviteError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except access_service.AccessRateLimitedError as exc:
        raise HTTPException(status_code=429, detail=str(exc))


@router.get("/recently-joined", response_model=RecentlyJoinedListResponse)
async def list_recently_joined_rooms(
    limit: int = Query(default=5, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return rooms the user most recently joined via invite links."""
    return await invite_join_service.get_recently_joined_rooms(db, user, limit=limit)
