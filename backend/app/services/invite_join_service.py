"""Feature 13f: Join Room via Invite Link service."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_access import RoomRole
from app.models.user import User
from app.services import access_service, member_service, room_notes_service

SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
INVALID_INVITE_MESSAGE = "Invalid or expired invite link"


class InvalidOrExpiredInviteError(Exception):
    def __init__(self, message: str = INVALID_INVITE_MESSAGE):
        super().__init__(message)


class RemovedFromRoomError(Exception):
    pass


def parse_invite_link_slug(invite_link: str) -> str:
    """Extract and validate room slug from a full invite URL, /room/<slug> path, or raw slug."""
    if not isinstance(invite_link, str):
        raise InvalidOrExpiredInviteError()

    raw = invite_link.strip()
    if not raw:
        raise InvalidOrExpiredInviteError()

    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise InvalidOrExpiredInviteError()
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[-2] == "room":
            slug = parts[-1]
        else:
            raise InvalidOrExpiredInviteError()
    elif raw.startswith("/"):
        clean_path = raw.split("?", 1)[0].split("#", 1)[0]
        parts = [part for part in clean_path.split("/") if part]
        if len(parts) >= 2 and parts[-2] == "room":
            slug = parts[-1]
        else:
            raise InvalidOrExpiredInviteError()
    elif "/room/" in raw:
        tail = raw.split("/room/", 1)[1]
        slug = tail.split("?", 1)[0].split("#", 1)[0].strip("/")
    else:
        slug = raw.split("?", 1)[0].split("#", 1)[0].strip("/")

    if not SLUG_RE.fullmatch(slug):
        raise InvalidOrExpiredInviteError()
    return slug


async def _member_counts(db: AsyncSession, room_ids: list[int]) -> dict[int, int]:
    if not room_ids:
        return {}
    rows = await db.execute(
        select(RoomMember.room_id, func.count(RoomMember.id))
        .where(RoomMember.room_id.in_(room_ids))
        .group_by(RoomMember.room_id)
    )
    return {room_id: count for room_id, count in rows.all()}


def parse_invite_code(invite_link: str) -> str | None:
    if not isinstance(invite_link, str) or "?" not in invite_link:
        return None
    parsed = urlparse(invite_link.strip())
    codes = parse_qs(parsed.query).get("invite")
    return codes[0].strip() if codes and codes[0].strip() else None


def _serialize_room(
    room: Room,
    *,
    owner_name: str,
    is_owner: bool,
    member_count: int,
    description: str = "",
    joined_at=None,
    members: list[str] | None = None,
    role: str = "editor",
) -> dict:
    return {
        "id": room.id,
        "slug": room.slug,
        "name": room.name,
        "language": room.language,
        "owner_name": owner_name,
        "is_owner": is_owner,
        "member_count": member_count,
        "description": description,
        "created_at": room.created_at,
        "joined_at": joined_at,
        "members": members or [],
        "role": role,
    }


async def join_room_via_invite_link(
    db: AsyncSession,
    user: User,
    invite_link: str,
    *,
    invite: str | None = None,
    password: str | None = None,
) -> dict:
    """Validate invite link, add user to RoomMember (Shared With Me), and return room details."""
    slug = parse_invite_link_slug(invite_link)
    effective_invite = invite or parse_invite_code(invite_link)

    row = (
        await db.execute(
            select(Room, User.name)
            .join(User, User.id == Room.owner_id)
            .where(Room.slug == slug)
        )
    ).first()
    if row is None:
        raise InvalidOrExpiredInviteError()

    room, owner_name = row
    is_owner = room.owner_id == user.id
    joined_at = room.created_at if is_owner else None

    role, is_new = await access_service.admit(
        db, room, user, invite=effective_invite, password=password
    )

    if not is_owner:
        if is_new:
            member = RoomMember(room_id=room.id, user_id=user.id)
            db.add(member)
            db.add(RoomRole(room_id=room.id, user_id=user.id, role=role))
            try:
                await db.commit()
                await db.refresh(member)
                joined_at = member.joined_at
            except IntegrityError:
                await db.rollback()
                existing = await db.scalar(
                    select(RoomMember).where(
                        RoomMember.room_id == room.id, RoomMember.user_id == user.id
                    )
                )
                joined_at = existing.joined_at if existing else None
        else:
            existing = await db.scalar(
                select(RoomMember).where(
                    RoomMember.room_id == room.id, RoomMember.user_id == user.id
                )
            )
            joined_at = existing.joined_at if existing else None

    counts = await _member_counts(db, [room.id])
    descriptions = await room_notes_service.get_descriptions_map(db, [room.id])
    member_names = await db.scalars(
        select(User.name)
        .join(RoomMember, RoomMember.user_id == User.id)
        .where(RoomMember.room_id == room.id)
        .order_by(RoomMember.joined_at.asc())
        .limit(20)
    )

    return _serialize_room(
        room,
        owner_name=owner_name,
        is_owner=is_owner,
        member_count=1 + counts.get(room.id, 0),
        description=descriptions.get(room.id, ""),
        joined_at=joined_at,
        members=[owner_name, *member_names.all()],
        role=role,
    )


async def get_recently_joined_rooms(
    db: AsyncSession, user: User, limit: int = 5
) -> dict:
    """Return the user's most recently joined rooms from Shared With Me."""
    safe_limit = max(1, min(limit, 20))
    rows = (
        await db.execute(
            select(Room, RoomMember.joined_at, User.name)
            .join(RoomMember, RoomMember.room_id == Room.id)
            .join(User, User.id == Room.owner_id)
            .where(RoomMember.user_id == user.id)
            .order_by(RoomMember.joined_at.desc())
            .limit(safe_limit)
        )
    ).all()

    room_ids = [room.id for room, _, _ in rows]
    counts = await _member_counts(db, room_ids)
    descriptions = await room_notes_service.get_descriptions_map(db, room_ids)
    items = [
        _serialize_room(
            room,
            owner_name=owner_name,
            is_owner=False,
            member_count=1 + counts.get(room.id, 0),
            description=descriptions.get(room.id, ""),
            joined_at=joined_at,
        )
        for room, joined_at, owner_name in rows
    ]
    return {"items": items, "total": len(items)}
