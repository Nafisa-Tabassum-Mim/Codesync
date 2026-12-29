from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_access import RoomRole
from app.models.room_join_request import RoomJoinRequest
from app.models.room_removed_member import RoomRemovedMember
from app.models.user import User
from app.services.collab_service import hub


class JoinRequestForbidden(Exception):
    pass


class JoinRequestNotFound(Exception):
    pass


class JoinRequestRejected(Exception):
    pass


class NotRoomOwner(Exception):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def serialize_request(
    request: RoomJoinRequest,
    room: Room,
    user: User,
    *,
    owner_name: str | None = None,
) -> dict:
    return {
        "id": request.id,
        "room_id": room.id,
        "room_name": room.name,
        "room_slug": room.slug,
        "owner_name": owner_name,
        "user_id": user.id,
        "name": user.name,
        "email": user.email.strip().lower(),
        "invite_type": request.invite_type,
        "requested_role": request.requested_role,
        "status": request.status,
        "requested_at": request.requested_at.isoformat() if request.requested_at else None,
        "reviewed_at": request.reviewed_at.isoformat() if request.reviewed_at else None,
        "rejection_reason": request.rejection_reason,
    }


async def get_request(
    db: AsyncSession, room_id: int, user_id: int
) -> RoomJoinRequest | None:
    return await db.scalar(
        select(RoomJoinRequest)
        .where(
            RoomJoinRequest.room_id == room_id,
            RoomJoinRequest.user_id == user_id,
        )
        .order_by(RoomJoinRequest.requested_at.desc(), RoomJoinRequest.id.desc())
        .limit(1)
    )


async def get_owner_room(db: AsyncSession, owner: User, slug: str) -> Room:
    """The room, if this user owns it. Only the owner may review join requests."""
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise JoinRequestNotFound("Room not found")
    if room.owner_id != owner.id:
        raise NotRoomOwner("Only the room owner can review join requests")
    return room


async def get_own_request(db: AsyncSession, user: User, slug: str) -> dict:
    """What happened to this user's own latest request to join the room."""
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise JoinRequestNotFound("Room not found")
    request = await get_request(db, room.id, user.id)
    if request is None:
        return {"status": "none"}
    requester = await db.get(User, request.user_id)
    owner = await db.get(User, room.owner_id)
    return serialize_request(
        request, room, requester, owner_name=owner.name if owner else None
    )


async def create_or_get_pending(
    db: AsyncSession,
    room: Room,
    user: User,
    *,
    invite_type: str,
    requested_role: str,
) -> RoomJoinRequest:
    if await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == room.id,
            RoomMember.user_id == user.id,
        )
    ):
        raise JoinRequestForbidden("The account is already a member")

    latest = await get_request(db, room.id, user.id)
    if latest is not None:
        if latest.status == "pending":
            return latest
        if latest.status == "rejected":
            raise JoinRequestRejected(
                "Your previous join request was rejected. You cannot enter this room."
            )
        # "approved" but no longer a member: they ask again and the owner decides again
        if not await _ask_again(db, latest, invite_type, requested_role):
            return latest  # their other join call already told the owner
        await _tell_owner(db, room, user, latest)
        return latest

    request = RoomJoinRequest(
        room_id=room.id,
        user_id=user.id,
        invite_type=invite_type,
        requested_role=requested_role,
        status="pending",
    )
    room_id, user_id = room.id, user.id
    db.add(request)
    try:
        await db.commit()
        await db.refresh(request)
    except IntegrityError:
        # the same person's other join call made this row a moment ago
        await db.rollback()
        for loaded in (room, user):
            if loaded in db:
                await db.refresh(loaded)
        existing = await get_request(db, room_id, user_id)
        if existing is None or existing.status != "pending":
            raise
        return existing  # that other call already told the owner

    await _tell_owner(db, room, user, request)
    return request


async def _ask_again(
    db: AsyncSession, request: RoomJoinRequest, invite_type: str, requested_role: str
) -> bool:
    """Reopen the person's old request, because MySQL allows only one row per person and room."""
    reopened = await db.execute(
        update(RoomJoinRequest)
        .where(RoomJoinRequest.id == request.id, RoomJoinRequest.status == "approved")
        .values(
            invite_type=invite_type,
            requested_role=requested_role,
            status="pending",
            requested_at=utcnow(),
            reviewed_at=None,
            reviewed_by=None,
        )
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    await db.refresh(request)
    return reopened.rowcount == 1


async def _tell_owner(db: AsyncSession, room: Room, user: User, request: RoomJoinRequest) -> None:
    owner = await db.get(User, room.owner_id)
    owner_name = owner.name if owner else None
    await hub.notify_user(
        room.slug,
        room.owner_id,
        {
            "type": "join_request",
            "request": serialize_request(request, room, user, owner_name=owner_name),
        },
    )


async def list_all_pending(db: AsyncSession, owner: User) -> list[dict]:
    """Pending requests for every room this user owns, oldest first."""
    rows = (
        await db.execute(
            select(RoomJoinRequest, Room, User)
            .join(Room, Room.id == RoomJoinRequest.room_id)
            .join(User, User.id == RoomJoinRequest.user_id)
            .where(
                Room.owner_id == owner.id,
                RoomJoinRequest.status == "pending",
            )
            .order_by(RoomJoinRequest.requested_at.asc())
        )
    ).all()
    return [
        serialize_request(request, room, requester, owner_name=owner.name)
        for request, room, requester in rows
    ]


async def list_pending(db: AsyncSession, owner: User, room: Room) -> list[dict]:
    if room.owner_id != owner.id:
        raise JoinRequestForbidden("Only the room owner can review join requests")
    rows = (
        await db.execute(
            select(RoomJoinRequest, User)
            .join(User, User.id == RoomJoinRequest.user_id)
            .where(
                RoomJoinRequest.room_id == room.id,
                RoomJoinRequest.status == "pending",
            )
            .order_by(RoomJoinRequest.requested_at.asc())
        )
    ).all()
    return [
        serialize_request(req, room, requester, owner_name=owner.name)
        for req, requester in rows
    ]


async def approve_request(
    db: AsyncSession,
    owner: User,
    room: Room,
    request_id: int,
) -> dict:
    if room.owner_id != owner.id:
        raise JoinRequestForbidden("Only the room owner can review join requests")
    request = await db.get(RoomJoinRequest, request_id)
    if request is None or request.room_id != room.id:
        raise JoinRequestNotFound("Join request not found")
    if request.status != "pending":
        raise JoinRequestForbidden("Join request is no longer pending")

    requester = await db.get(User, request.user_id)
    if requester is None:
        raise JoinRequestNotFound("Requesting account not found")
    if await db.scalar(
        select(RoomRemovedMember.id).where(
            RoomRemovedMember.room_id == room.id,
            RoomRemovedMember.user_id == request.user_id,
        )
    ):
        raise JoinRequestForbidden(
            "The requesting user was removed and must be allowed back first"
        )

    existing = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id,
            RoomMember.user_id == request.user_id,
        )
    )
    if existing is None:
        db.add(RoomMember(room_id=room.id, user_id=request.user_id))

    role = request.requested_role if request.requested_role in ("editor", "viewer") else "viewer"
    role_row = await db.scalar(
        select(RoomRole).where(
            RoomRole.room_id == room.id,
            RoomRole.user_id == request.user_id,
        )
    )
    if role_row is None:
        db.add(RoomRole(room_id=room.id, user_id=request.user_id, role=role))
    else:
        role_row.role = role

    request.status = "approved"
    request.reviewed_at = utcnow()
    request.reviewed_by = owner.id
    try:
        await db.commit()
        await db.refresh(request)
    except IntegrityError:
        await db.rollback()
        raise JoinRequestForbidden("The membership or join request could not be approved")

    payload = serialize_request(request, room, requester)
    await hub.notify_user(
        room.slug,
        request.user_id,
        {"type": "join_request_resolved", "status": "approved", "request": payload},
    )
    await hub.notify_user(
        room.slug,
        owner.id,
        {"type": "join_request_resolved", "status": "approved", "request": payload},
    )
    return payload


async def reject_request(
    db: AsyncSession,
    owner: User,
    room: Room,
    request_id: int,
    reason: str | None = None,
) -> dict:
    if room.owner_id != owner.id:
        raise JoinRequestForbidden("Only the room owner can review join requests")
    request = await db.get(RoomJoinRequest, request_id)
    if request is None or request.room_id != room.id:
        raise JoinRequestNotFound("Join request not found")
    if request.status != "pending":
        raise JoinRequestForbidden("Join request is no longer pending")

    requester = await db.get(User, request.user_id)
    if requester is None:
        raise JoinRequestNotFound("Requesting account not found")
    request.status = "rejected"
    request.reviewed_at = utcnow()
    request.reviewed_by = owner.id
    request.rejection_reason = (reason or "").strip()[:255] or None
    await db.commit()
    await db.refresh(request)

    payload = serialize_request(request, room, requester)
    await hub.notify_user(
        room.slug,
        request.user_id,
        {"type": "join_request_resolved", "status": "rejected", "request": payload},
    )
    await hub.notify_user(
        room.slug,
        owner.id,
        {"type": "join_request_resolved", "status": "rejected", "request": payload},
    )
    return payload
