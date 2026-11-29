"""Feature 13b: Shared With Me service layer.

Supports:
1. Invite-link parsing & joining (full URL, relative /room/<slug>, or raw slug).
2. Recently joined / visited shared rooms retrieval.
3. Enhanced shared rooms list (search by room/owner/slug, language filter, sorting).
4. Detailed Room Information (members, roles, metadata) & Recent Activity feed.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.shared_activity import SharedRoomActivity
from app.models.user import User

VALID_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
SUPPORTED_LANGUAGES = {"python", "javascript", "typescript", "java"}


class InvalidInviteLinkError(Exception):
    pass


class SharedRoomNotFoundError(Exception):
    pass


class SharedRoomForbiddenError(Exception):
    pass


class OwnerCannotLeaveError(Exception):
    pass


def extract_room_slug(invite_input: str) -> str:
    """Extract and validate a room slug from an invite URL, path, or raw slug."""
    if not isinstance(invite_input, str):
        raise InvalidInviteLinkError("Invite link must be text.")

    raw = invite_input.strip()
    if not raw:
        raise InvalidInviteLinkError("Please paste an invite link or room code.")

    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise InvalidInviteLinkError("Invalid invite URL format.")
        path_parts = [part for part in parsed.path.split("/") if part]
        if len(path_parts) >= 2 and path_parts[-2] == "room":
            slug = path_parts[-1]
        else:
            raise InvalidInviteLinkError(
                "Invite link must point to a /room/<slug> path."
            )
    elif raw.startswith("/"):
        path_parts = [part for part in raw.split("?")[0].split("#")[0].split("/") if part]
        if len(path_parts) >= 2 and path_parts[-2] == "room":
            slug = path_parts[-1]
        else:
            raise InvalidInviteLinkError("Invite path must match /room/<slug>.")
    elif "/room/" in raw:
        tail = raw.split("/room/", 1)[1]
        slug = tail.split("?")[0].split("#")[0].strip("/")
    else:
        slug = raw.split("?")[0].split("#")[0].strip("/")

    if not VALID_SLUG_RE.fullmatch(slug):
        raise InvalidInviteLinkError(
            "Invalid room code. Paste a valid CodeSync invite link or room slug."
        )
    return slug


async def _member_counts_and_names(
    db: AsyncSession, room_ids: list[int]
) -> tuple[dict[int, int], dict[int, list[str]]]:
    if not room_ids:
        return {}, {}

    count_rows = await db.execute(
        select(RoomMember.room_id, func.count(RoomMember.id))
        .where(RoomMember.room_id.in_(room_ids))
        .group_by(RoomMember.room_id)
    )
    counts = {room_id: count for room_id, count in count_rows.all()}

    member_rows = await db.execute(
        select(RoomMember.room_id, User.name)
        .join(User, User.id == RoomMember.user_id)
        .where(RoomMember.room_id.in_(room_ids))
        .order_by(RoomMember.joined_at.asc())
    )
    names_by_room: dict[int, list[str]] = {}
    for room_id, name in member_rows.all():
        names_by_room.setdefault(room_id, []).append(name)

    return counts, names_by_room


async def _last_access_by_room(
    db: AsyncSession, user_id: int, room_ids: list[int]
) -> dict[int, object]:
    if not room_ids:
        return {}
    try:
        rows = await db.execute(
            select(SharedRoomActivity.room_id, func.max(SharedRoomActivity.created_at))
            .where(
                SharedRoomActivity.user_id == user_id,
                SharedRoomActivity.room_id.in_(room_ids),
                SharedRoomActivity.action.in_(("joined", "opened")),
            )
            .group_by(SharedRoomActivity.room_id)
        )
        return {room_id: ts for room_id, ts in rows.all() if ts is not None}
    except SQLAlchemyError:
        return {}


async def _record_activity(
    db: AsyncSession,
    *,
    room_id: int,
    user_id: int,
    action: str,
    detail: str | None = None,
) -> None:
    try:
        db.add(
            SharedRoomActivity(
                room_id=room_id,
                user_id=user_id,
                action=action,
                detail=detail,
            )
        )
        await db.commit()
    except SQLAlchemyError:
        await db.rollback()


def _serialize_shared_room(
    room: Room,
    *,
    owner_name: str,
    is_owner: bool,
    member_count: int,
    members: list[str],
    joined_at=None,
    last_accessed_at=None,
) -> dict:
    return {
        "id": room.id,
        "slug": room.slug,
        "name": room.name,
        "language": room.language,
        "owner_name": owner_name,
        "is_owner": is_owner,
        "member_count": member_count,
        "members": members,
        "created_at": room.created_at,
        "joined_at": joined_at,
        "last_accessed_at": last_accessed_at or joined_at,
        "invite_path": f"/room/{room.slug}",
    }


async def join_by_invite_link(
    db: AsyncSession, user: User, invite_input: str
) -> dict:
    """Join a room using a pasted invite link or room slug and log activity."""
    slug = extract_room_slug(invite_input)

    row = (
        await db.execute(
            select(Room, User.name)
            .join(User, User.id == Room.owner_id)
            .where(Room.slug == slug)
        )
    ).first()
    if row is None:
        raise SharedRoomNotFoundError("Room not found or invite link expired.")

    room, owner_name = row
    is_owner = room.owner_id == user.id
    joined_at = room.created_at if is_owner else None

    if not is_owner:
        existing_member = await db.scalar(
            select(RoomMember).where(
                RoomMember.room_id == room.id, RoomMember.user_id == user.id
            )
        )
        if existing_member is None:
            member = RoomMember(room_id=room.id, user_id=user.id)
            db.add(member)
            try:
                await db.commit()
                await db.refresh(member)
                joined_at = member.joined_at
            except IntegrityError:
                await db.rollback()
                existing_member = await db.scalar(
                    select(RoomMember).where(
                        RoomMember.room_id == room.id, RoomMember.user_id == user.id
                    )
                )
                joined_at = existing_member.joined_at if existing_member else None
            await _record_activity(
                db,
                room_id=room.id,
                user_id=user.id,
                action="joined",
                detail="Joined via invite link",
            )
        else:
            joined_at = existing_member.joined_at
            await _record_activity(
                db,
                room_id=room.id,
                user_id=user.id,
                action="opened",
                detail="Opened shared room via invite link",
            )
    else:
        await _record_activity(
            db,
            room_id=room.id,
            user_id=user.id,
            action="opened",
            detail="Opened own room via invite link",
        )

    counts, names_by_room = await _member_counts_and_names(db, [room.id])
    last_access = await _last_access_by_room(db, user.id, [room.id])
    member_names = [owner_name, *names_by_room.get(room.id, [])]

    return _serialize_shared_room(
        room,
        owner_name=owner_name,
        is_owner=is_owner,
        member_count=1 + counts.get(room.id, 0),
        members=member_names[:20],
        joined_at=joined_at,
        last_accessed_at=last_access.get(room.id, joined_at),
    )


async def list_recently_joined_rooms(
    db: AsyncSession, user: User, limit: int = 6
) -> dict:
    """Return the user's most recently joined / accessed shared rooms."""
    safe_limit = max(1, min(limit, 24))
    rows = (
        await db.execute(
            select(Room, RoomMember.joined_at, User.name)
            .join(RoomMember, RoomMember.room_id == Room.id)
            .join(User, User.id == Room.owner_id)
            .where(RoomMember.user_id == user.id)
            .order_by(RoomMember.joined_at.desc())
        )
    ).all()

    room_ids = [room.id for room, _, _ in rows]
    counts, names_by_room = await _member_counts_and_names(db, room_ids)
    last_access = await _last_access_by_room(db, user.id, room_ids)

    items = [
        _serialize_shared_room(
            room,
            owner_name=owner_name,
            is_owner=False,
            member_count=1 + counts.get(room.id, 0),
            members=[owner_name, *names_by_room.get(room.id, [])][:10],
            joined_at=joined_at,
            last_accessed_at=last_access.get(room.id, joined_at),
        )
        for room, joined_at, owner_name in rows
    ]

    items.sort(
        key=lambda item: item["last_accessed_at"] or item["joined_at"] or item["created_at"],
        reverse=True,
    )
    return {"items": items[:safe_limit], "total": len(items)}


async def list_enhanced_shared_rooms(
    db: AsyncSession,
    user: User,
    *,
    q: str = "",
    language: str = "all",
    sort_by: str = "recent",
) -> dict:
    """Return searchable, filterable, sortable list of rooms shared with the user."""
    rows = (
        await db.execute(
            select(Room, RoomMember.joined_at, User.name)
            .join(RoomMember, RoomMember.room_id == Room.id)
            .join(User, User.id == Room.owner_id)
            .where(RoomMember.user_id == user.id)
            .order_by(RoomMember.joined_at.desc())
        )
    ).all()

    room_ids = [room.id for room, _, _ in rows]
    counts, names_by_room = await _member_counts_and_names(db, room_ids)
    last_access = await _last_access_by_room(db, user.id, room_ids)

    all_items = [
        _serialize_shared_room(
            room,
            owner_name=owner_name,
            is_owner=False,
            member_count=1 + counts.get(room.id, 0),
            members=[owner_name, *names_by_room.get(room.id, [])][:10],
            joined_at=joined_at,
            last_accessed_at=last_access.get(room.id, joined_at),
        )
        for room, joined_at, owner_name in rows
    ]

    query_clean = (q or "").strip().lower()
    lang_clean = (language or "all").strip().lower()

    filtered = []
    for item in all_items:
        if lang_clean and lang_clean != "all" and item["language"].lower() != lang_clean:
            continue
        if query_clean:
            haystack = " ".join(
                [
                    item["name"],
                    item["owner_name"],
                    item["language"],
                    item["slug"],
                ]
            ).lower()
            if query_clean not in haystack:
                continue
        filtered.append(item)

    if sort_by == "name":
        filtered.sort(key=lambda item: item["name"].lower())
    elif sort_by == "members":
        filtered.sort(key=lambda item: item["member_count"], reverse=True)
    elif sort_by == "created":
        filtered.sort(key=lambda item: item["created_at"], reverse=True)
    else:
        sort_by = "recent"
        filtered.sort(
            key=lambda item: item["last_accessed_at"] or item["joined_at"] or item["created_at"],
            reverse=True,
        )

    return {
        "items": filtered,
        "total": len(all_items),
        "filtered_count": len(filtered),
        "query": q.strip(),
        "language": lang_clean or "all",
        "sort_by": sort_by,
    }


async def get_room_information(
    db: AsyncSession, user: User, slug: str
) -> dict:
    """Fetch complete Room Information (members, metadata, room activity)."""
    row = (
        await db.execute(
            select(Room, User.name)
            .join(User, User.id == Room.owner_id)
            .where(Room.slug == slug)
        )
    ).first()
    if row is None:
        raise SharedRoomNotFoundError("Room not found.")

    room, owner_name = row
    is_owner = room.owner_id == user.id

    membership = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if not is_owner and membership is None:
        raise SharedRoomForbiddenError("You do not have access to this room.")

    member_rows = (
        await db.execute(
            select(User.name, RoomMember.joined_at)
            .join(RoomMember, RoomMember.user_id == User.id)
            .where(RoomMember.room_id == room.id)
            .order_by(RoomMember.joined_at.asc())
        )
    ).all()

    members = [
        {"name": owner_name, "role": "owner", "joined_at": room.created_at},
        *[
            {"name": name, "role": "member", "joined_at": joined_at}
            for name, joined_at in member_rows
        ],
    ]

    last_access = await _last_access_by_room(db, user.id, [room.id])
    activity = await _build_room_activity(db, room, owner_name, member_rows, limit=15)

    return {
        "id": room.id,
        "slug": room.slug,
        "name": room.name,
        "language": room.language,
        "owner_name": owner_name,
        "is_owner": is_owner,
        "member_count": len(members),
        "members": members,
        "created_at": room.created_at,
        "joined_at": membership.joined_at if membership else room.created_at,
        "last_accessed_at": last_access.get(
            room.id, membership.joined_at if membership else room.created_at
        ),
        "invite_path": f"/room/{room.slug}",
        "recent_activity": activity,
    }


async def _build_room_activity(
    db: AsyncSession,
    room: Room,
    owner_name: str,
    member_rows: list,
    *,
    limit: int = 15,
) -> list[dict]:
    items: list[dict] = [
        {
            "id": f"created-{room.id}",
            "room_id": room.id,
            "room_slug": room.slug,
            "room_name": room.name,
            "language": room.language,
            "actor_name": owner_name,
            "action": "created",
            "detail": f"Created {room.language} room",
            "timestamp": room.created_at,
        }
    ]

    logged_join_actors: set[tuple[str, str]] = set()
    try:
        log_rows = (
            await db.execute(
                select(SharedRoomActivity, User.name)
                .join(User, User.id == SharedRoomActivity.user_id)
                .where(SharedRoomActivity.room_id == room.id)
                .order_by(SharedRoomActivity.created_at.desc())
                .limit(limit)
            )
        ).all()
        for act, actor_name in log_rows:
            if act.action == "joined":
                logged_join_actors.add((actor_name, "joined"))
            items.append(
                {
                    "id": f"act-{act.id}",
                    "room_id": room.id,
                    "room_slug": room.slug,
                    "room_name": room.name,
                    "language": room.language,
                    "actor_name": actor_name,
                    "action": act.action,
                    "detail": act.detail,
                    "timestamp": act.created_at,
                }
            )
    except SQLAlchemyError:
        pass

    for member_name, joined_at in member_rows:
        if (member_name, "joined") not in logged_join_actors:
            items.append(
                {
                    "id": f"member-{room.id}-{member_name}",
                    "room_id": room.id,
                    "room_slug": room.slug,
                    "room_name": room.name,
                    "language": room.language,
                    "actor_name": member_name,
                    "action": "joined",
                    "detail": "Joined shared room",
                    "timestamp": joined_at,
                }
            )

    items.sort(key=lambda item: item["timestamp"], reverse=True)
    return items[:limit]


async def get_shared_recent_activity(
    db: AsyncSession, user: User, limit: int = 20
) -> dict:
    """Return recent activity across all rooms shared with (or owned by) the user."""
    safe_limit = max(1, min(limit, 50))

    shared_rows = (
        await db.execute(
            select(Room, RoomMember.joined_at, User.name)
            .join(RoomMember, RoomMember.room_id == Room.id)
            .join(User, User.id == Room.owner_id)
            .where(RoomMember.user_id == user.id)
        )
    ).all()

    owned_rows = (
        await db.execute(
            select(Room).where(Room.owner_id == user.id)
        )
    ).scalars().all()

    accessible_rooms: dict[int, tuple[Room, str]] = {}
    for room, _, owner_name in shared_rows:
        accessible_rooms[room.id] = (room, owner_name)
    for room in owned_rows:
        accessible_rooms[room.id] = (room, user.name)

    if not accessible_rooms:
        return {"items": [], "total": 0}

    room_ids = list(accessible_rooms.keys())
    items: list[dict] = []
    seen_join_keys: set[tuple[int, str]] = set()

    try:
        act_rows = (
            await db.execute(
                select(SharedRoomActivity, User.name)
                .join(User, User.id == SharedRoomActivity.user_id)
                .where(SharedRoomActivity.room_id.in_(room_ids))
                .order_by(SharedRoomActivity.created_at.desc())
                .limit(safe_limit)
            )
        ).all()
        for act, actor_name in act_rows:
            room, _ = accessible_rooms[act.room_id]
            if act.action == "joined":
                seen_join_keys.add((act.room_id, actor_name))
            items.append(
                {
                    "id": f"act-{act.id}",
                    "room_id": room.id,
                    "room_slug": room.slug,
                    "room_name": room.name,
                    "language": room.language,
                    "actor_name": actor_name,
                    "action": act.action,
                    "detail": act.detail,
                    "timestamp": act.created_at,
                }
            )
    except SQLAlchemyError:
        pass

    member_events = (
        await db.execute(
            select(RoomMember.room_id, User.name, RoomMember.joined_at)
            .join(User, User.id == RoomMember.user_id)
            .where(RoomMember.room_id.in_(room_ids))
            .order_by(RoomMember.joined_at.desc())
            .limit(safe_limit)
        )
    ).all()
    for room_id, actor_name, joined_at in member_events:
        if (room_id, actor_name) in seen_join_keys:
            continue
        room, owner_name = accessible_rooms[room_id]
        items.append(
            {
                "id": f"join-{room_id}-{actor_name}",
                "room_id": room.id,
                "room_slug": room.slug,
                "room_name": room.name,
                "language": room.language,
                "actor_name": actor_name,
                "action": "joined",
                "detail": f"Joined {owner_name}'s room",
                "timestamp": joined_at,
            }
        )

    items.sort(key=lambda item: item["timestamp"], reverse=True)
    trimmed = items[:safe_limit]
    return {"items": trimmed, "total": len(trimmed)}


async def record_room_visit(db: AsyncSession, user: User, slug: str) -> dict:
    """Record that an authorized user opened a shared room."""
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise SharedRoomNotFoundError("Room not found.")

    if room.owner_id != user.id:
        membership = await db.scalar(
            select(RoomMember.id).where(
                RoomMember.room_id == room.id, RoomMember.user_id == user.id
            )
        )
        if membership is None:
            raise SharedRoomForbiddenError("You are not a member of this room.")

    await _record_activity(
        db,
        room_id=room.id,
        user_id=user.id,
        action="opened",
        detail="Opened room",
    )
    return {"ok": True, "slug": slug}


async def leave_shared_room(db: AsyncSession, user: User, slug: str) -> None:
    """Remove the current user from a shared room (owners cannot leave their own room)."""
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise SharedRoomNotFoundError("Room not found.")
    if room.owner_id == user.id:
        raise OwnerCannotLeaveError("Room owners cannot leave their own room; delete it instead.")

    membership = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if membership is None:
        raise SharedRoomNotFoundError("You are not a member of this room.")

    await db.delete(membership)
    await db.commit()
    await _record_activity(
        db,
        room_id=room.id,
        user_id=user.id,
        action="left",
        detail="Left shared room",
    )
