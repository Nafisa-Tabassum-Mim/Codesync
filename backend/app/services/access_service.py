import logging
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis_client import get_redis
from app.core.security import hash_password, verify_password
from app.models.room import Room, RoomMember
from app.models.room_access import RoomAccess, RoomRole, VALID_ROLES
from app.models.user import User
from app.services import member_service
from app.services.collab_service import hub

logger = logging.getLogger(__name__)

LOCKOUT_MAX_TRIES = 5
LOCKOUT_WINDOW_SEC = 600  # 10 minutes
MIN_PASSWORD_CHARS = 4
MAX_PASSWORD_CHARS = 64


class AccessRoomNotFound(Exception):
    pass


class AccessForbidden(Exception):
    pass


class AccessValidationError(Exception):
    pass


class AccessRemovedError(Exception):
    pass


class PasswordRequiredError(Exception):
    pass


class WrongPasswordError(Exception):
    pass


class AccessRateLimitedError(Exception):
    pass


class AccessPendingError(Exception):
    def __init__(self, request: dict):
        super().__init__("Your request has been sent to the room owner. You can enter after approval.")
        self.request = request


class InvalidInviteError(Exception):
    pass


def _pw_fail_key(room_id: int, user_id: int) -> str:
    return f"room_pw_fail:{room_id}:{user_id}"


async def get_access(db: AsyncSession, room_id: int) -> RoomAccess | None:
    return await db.scalar(select(RoomAccess).where(RoomAccess.room_id == room_id))


async def ensure_access(db: AsyncSession, room_id: int) -> RoomAccess:
    access = await get_access(db, room_id)
    if access is not None:
        if not access.require_approval:
            access.require_approval = True
            await db.commit()
            await db.refresh(access)
        return access
    access = RoomAccess(
        room_id=room_id,
        edit_code=secrets.token_urlsafe(12),
        view_code=secrets.token_urlsafe(12),
        require_approval=True,
    )
    db.add(access)
    await db.commit()
    await db.refresh(access)
    return access


async def get_user_role(db: AsyncSession, room: Room, user_id: int) -> str:
    if room.owner_id == user_id:
        return "editor"
    role_row = await db.scalar(
        select(RoomRole).where(RoomRole.room_id == room.id, RoomRole.user_id == user_id)
    )
    # Users who joined before Feature 18 have no RoomRole row and stay editors.
    return role_row.role if role_row is not None else "editor"


async def set_member_role_record(
    db: AsyncSession, room_id: int, user_id: int, role: str
) -> None:
    role_row = await db.scalar(
        select(RoomRole).where(RoomRole.room_id == room_id, RoomRole.user_id == user_id)
    )
    if role_row is None:
        db.add(RoomRole(room_id=room_id, user_id=user_id, role=role))
    else:
        role_row.role = role


async def _check_lockout(room_id: int, user_id: int) -> None:
    try:
        r = get_redis()
        tries = await r.get(_pw_fail_key(room_id, user_id))
        if tries is not None and int(tries) >= LOCKOUT_MAX_TRIES:
            raise AccessRateLimitedError(
                "Too many wrong password attempts. Please wait 10 minutes."
            )
    except AccessRateLimitedError:
        raise
    except Exception as exc:
        logger.warning("Redis unavailable for password lockout check: %s", exc)


async def _record_pw_failure(room_id: int, user_id: int) -> None:
    try:
        r = get_redis()
        key = _pw_fail_key(room_id, user_id)
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, LOCKOUT_WINDOW_SEC)
    except Exception as exc:
        logger.warning("Redis unavailable for password failure recording: %s", exc)


async def _clear_pw_failures(room_id: int, user_id: int) -> None:
    try:
        r = get_redis()
        await r.delete(_pw_fail_key(room_id, user_id))
    except Exception as exc:
        logger.warning("Redis unavailable for clearing password failures: %s", exc)


async def admit(
    db: AsyncSession,
    room: Room,
    user: User,
    *,
    invite: str | None = None,
    password: str | None = None,
) -> tuple[str, bool]:
    """Single admission gate used by both join paths.

    Returns (role, is_new_member).
    """
    # 1. Owner: let in
    if room.owner_id == user.id:
        return "editor", False

    # 2. Existing member: let in (edit link can promote viewer -> editor; never downgrade)
    existing_member = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if existing_member is not None:
        role_row = await db.scalar(
            select(RoomRole).where(
                RoomRole.room_id == room.id, RoomRole.user_id == user.id
            )
        )
        current_role = role_row.role if role_row is not None else "editor"
        if invite:
            access = await get_access(db, room.id)
            if access is not None and invite == access.edit_code and current_role == "viewer":
                if role_row is None:
                    db.add(RoomRole(room_id=room.id, user_id=user.id, role="editor"))
                else:
                    role_row.role = "editor"
                await db.commit()
                await hub.set_role(room.slug, user.id, "editor")
                return "editor", False
        return current_role, False

    if getattr(user, "email_verified", True) is False:
        raise AccessForbidden("Email verification is required")

    # 3. Removed person: 403
    if await member_service.is_removed(db, room.id, user.id):
        raise AccessRemovedError(member_service.REMOVED_MESSAGE)

    access = await get_access(db, room.id)
    if access is None:
        access = await ensure_access(db, room.id)
    if not invite:
        raise InvalidInviteError("A valid room invitation key is required")
    invite_type = "view"
    if invite == access.edit_code:
        invite_type = "edit"
    elif invite == access.view_code:
        invite_type = "view"
    else:
        raise InvalidInviteError("Invalid or expired room invitation key")

    # 4. Password set (for new people only): verify password
    if access is not None and access.password_hash:
        await _check_lockout(room.id, user.id)
        if not password:
            raise PasswordRequiredError("Password required")
        if not verify_password(password, access.password_hash):
            await _record_pw_failure(room.id, user.id)
            raise WrongPasswordError("Wrong password")
        await _clear_pw_failures(room.id, user.id)

    # 5. Approval for new accounts
    if not access.require_approval:
        access.require_approval = True
        await db.commit()
        await db.refresh(access)
    if access.require_approval:
        from app.services import join_request_service

        try:
            request = await join_request_service.create_or_get_pending(
                db,
                room,
                user,
                invite_type=invite_type,
                requested_role="editor" if invite_type == "edit" else "viewer",
            )
        except join_request_service.JoinRequestRejected as exc:
            raise AccessForbidden(str(exc))
        except join_request_service.JoinRequestForbidden as exc:
            raise AccessForbidden(str(exc))
        owner = await db.get(User, room.owner_id)
        request_data = join_request_service.serialize_request(
            request, room, user, owner_name=owner.name if owner else None
        )
        raise AccessPendingError(request_data)

    # 6. New person: editor if they used the edit code, otherwise viewer
    role = "editor" if invite_type == "edit" else "viewer"
    return role, True


def _serialize_access(access: RoomAccess) -> dict:
    return {
        "edit_code": access.edit_code,
        "view_code": access.view_code,
        "has_password": bool(access.password_hash),
        "require_approval": True,
    }


async def _require_owner_room(db: AsyncSession, owner: User, slug: str) -> Room:
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise AccessRoomNotFound("Room not found")
    if room.owner_id != owner.id:
        raise AccessForbidden("Only the room owner can manage access settings")
    return room


async def get_room_access_info(db: AsyncSession, owner: User, slug: str) -> dict:
    room = await _require_owner_room(db, owner, slug)
    access = await ensure_access(db, room.id)
    return _serialize_access(access)


async def update_room_password(
    db: AsyncSession, owner: User, slug: str, password: str | None
) -> dict:
    room = await _require_owner_room(db, owner, slug)
    access = await ensure_access(db, room.id)
    if password is None or password == "":
        access.password_hash = None
    else:
        if len(password) < MIN_PASSWORD_CHARS or len(password) > MAX_PASSWORD_CHARS:
            raise AccessValidationError(
                f"Password must be between {MIN_PASSWORD_CHARS} and {MAX_PASSWORD_CHARS} characters"
            )
        access.password_hash = hash_password(password)
    await db.commit()
    await db.refresh(access)
    return _serialize_access(access)


async def change_member_role(
    db: AsyncSession, owner: User, slug: str, target_user_id: int, role: str
) -> dict:
    if role not in VALID_ROLES:
        raise AccessValidationError("Role must be 'editor' or 'viewer'")
    room = await _require_owner_room(db, owner, slug)
    if target_user_id == room.owner_id:
        raise AccessValidationError("Cannot change the room owner's role")
    member = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == target_user_id
        )
    )
    if member is None:
        raise AccessRoomNotFound("Member not found in this room")
    await set_member_role_record(db, room.id, target_user_id, role)
    await db.commit()
    await hub.set_role(slug, target_user_id, role)
    return {"user_id": target_user_id, "role": role}


async def regenerate_invite(
    db: AsyncSession, owner: User, slug: str, invite_type: str
) -> dict:
    if invite_type not in ("edit", "view"):
        raise AccessValidationError("Invite type must be 'edit' or 'view'")
    room = await _require_owner_room(db, owner, slug)
    access = await ensure_access(db, room.id)
    if invite_type == "edit":
        access.edit_code = secrets.token_urlsafe(24)
    else:
        access.view_code = secrets.token_urlsafe(24)
    await db.commit()
    await db.refresh(access)
    return _serialize_access(access)


async def set_require_approval(
    db: AsyncSession, owner: User, slug: str, require_approval: bool
) -> dict:
    room = await _require_owner_room(db, owner, slug)
    access = await ensure_access(db, room.id)
    if not require_approval:
        raise AccessValidationError("Owner approval is required for all new room members")
    access.require_approval = True
    await db.commit()
    await db.refresh(access)
    return _serialize_access(access)
