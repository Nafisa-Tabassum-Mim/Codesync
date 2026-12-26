"""Activity feed (Feature 13f): record what happens in a room and list it.

Recorded here (table room_events), so the feed says who did what to the code:
    edited            who changed which file. Typing in one file is one row that
                      moves to the top while the person keeps going (room socket)
    file_created      who added a file (room socket)
    file_renamed      who renamed a file, from what to what (room socket)
    file_deleted      who deleted a file (room socket)
    language          who switched the room's language, from what to what (room socket)
    version_saved     the owner saved a version (Feature 15)
    version_restored  the owner restored a version (Feature 15)
Read from existing tables, so nothing new is written for them:
    created           rooms.created_at
    joined            room_members.joined_at (only the first time someone joins)

Runs are not recorded: who pressed Run says nothing about who wrote the code.
Older "run" rows are left alone but never shown.

Only people in a room (the owner and members) ever see its events.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_event import RoomEvent, utcnow
from app.models.user import User

log = logging.getLogger(__name__)

LANGUAGE, VERSION_SAVED, VERSION_RESTORED = "language", "version_saved", "version_restored"
EDITED, FILE_CREATED, FILE_RENAMED, FILE_DELETED = "edited", "file_created", "file_renamed", "file_deleted"
CREATED, JOINED = "created", "joined"
KINDS = {EDITED, FILE_CREATED, FILE_RENAMED, FILE_DELETED, LANGUAGE, VERSION_SAVED, VERSION_RESTORED}

# typing in the same file within this long of the last time counts as one edit
EDIT_SESSION = timedelta(minutes=15)

MAX_EVENTS_PER_ROOM = 200  # older events are removed, so the table stays small
MAX_FEED = 100
MAX_FILE_NAME = 100


class RoomNotFound(Exception):
    pass


def clean_detail(kind: str, detail: dict) -> dict:
    """Keep only short, known fields: event details are shown to other people."""
    def text(value, limit):
        return value[:limit] if isinstance(value, str) else None

    if kind in (EDITED, FILE_CREATED, FILE_DELETED):
        out = {"file": text(detail.get("file"), MAX_FILE_NAME)}
    elif kind == FILE_RENAMED:
        out = {"from": text(detail.get("from"), MAX_FILE_NAME), "to": text(detail.get("to"), MAX_FILE_NAME)}
    elif kind == LANGUAGE:
        out = {"from": text(detail.get("from"), 30), "to": text(detail.get("to"), 30)}
    else:  # version_saved, version_restored
        version = detail.get("version")
        out = {"version": version if isinstance(version, int) else None}
    return {key: value for key, value in out.items() if value is not None}


async def record_event(db: AsyncSession, room_id: int, user_id: int, kind: str, detail: dict) -> None:
    """Add an event (the caller commits) and drop the room's oldest past the limit."""
    if kind not in KINDS:
        raise ValueError(f"unknown event kind {kind!r}")
    db.add(RoomEvent(room_id=room_id, user_id=user_id, kind=kind, detail=clean_detail(kind, detail)))
    await db.flush()
    cutoff = await db.scalar(
        select(RoomEvent.id)
        .where(RoomEvent.room_id == room_id)
        .order_by(RoomEvent.id.desc())
        .offset(MAX_EVENTS_PER_ROOM)
        .limit(1)
    )
    if cutoff is not None:
        await db.execute(
            delete(RoomEvent).where(RoomEvent.room_id == room_id, RoomEvent.id <= cutoff)
        )


async def record_edit(db: AsyncSession, room_id: int, user_id: int, file: str) -> None:
    """"Dania edited main.py": if she already has a row for this file from the
    last EDIT_SESSION, move it to now instead of adding another (the caller commits)."""
    now = utcnow()
    recent = (
        await db.scalars(
            select(RoomEvent)
            .where(
                RoomEvent.room_id == room_id,
                RoomEvent.user_id == user_id,
                RoomEvent.kind == EDITED,
                RoomEvent.created_at >= now - EDIT_SESSION,
            )
            .order_by(RoomEvent.id.desc())
            .limit(20)
        )
    ).all()
    file = file[:MAX_FILE_NAME]
    for event in recent:
        if (event.detail or {}).get("file") == file:
            event.created_at = now
            return
    await record_event(db, room_id, user_id, EDITED, {"file": file})


async def record_event_safely(session_factory, room_id: int, user_id: int, kind: str, detail: dict) -> None:
    """Record in its own session. A feed problem must never break a room."""
    try:
        async with session_factory() as db:
            if kind == EDITED:
                await record_edit(db, room_id, user_id, detail.get("file") or "")
            else:
                await record_event(db, room_id, user_id, kind, detail)
            await db.commit()
    except Exception:
        log.exception("could not record %s event for room %s", kind, room_id)


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.isoformat()


async def list_feed(db: AsyncSession, user: User, room_slug: str | None = None, limit: int = 50) -> dict:
    """Newest first: the events of every room the user owns or has joined (or one room)."""
    limit = max(1, min(limit, MAX_FEED))
    rooms = (
        await db.execute(
            select(Room)
            .outerjoin(
                RoomMember,
                (RoomMember.room_id == Room.id) & (RoomMember.user_id == user.id),
            )
            .where(or_(Room.owner_id == user.id, RoomMember.id.is_not(None)))
        )
    ).scalars().all()
    if room_slug is not None:
        rooms = [room for room in rooms if room.slug == room_slug]
        if not rooms:
            # a room you are not in looks the same as a missing one
            raise RoomNotFound()
    by_id = {room.id: room for room in rooms}
    room_list = sorted(({"slug": r.slug, "name": r.name} for r in rooms), key=lambda r: r["name"].lower())
    if not by_id:
        return {"items": [], "rooms": []}
    ids = list(by_id)

    stored = (
        await db.execute(
            select(RoomEvent, User.name)
            .join(User, User.id == RoomEvent.user_id)
            .where(RoomEvent.room_id.in_(ids), RoomEvent.kind.in_(KINDS))  # old "run" rows stay hidden
            .order_by(RoomEvent.created_at.desc(), RoomEvent.id.desc())
            .limit(limit)
        )
    ).all()
    joins = (
        await db.execute(
            select(RoomMember, User.name)
            .join(User, User.id == RoomMember.user_id)
            .where(RoomMember.room_id.in_(ids))
            .order_by(RoomMember.joined_at.desc())
            .limit(limit)
        )
    ).all()
    owners = dict(
        (
            await db.execute(
                select(User.id, User.name).where(User.id.in_({r.owner_id for r in rooms}))
            )
        ).all()
    )

    def item(key, kind, room_id, user_id, user_name, moment, detail=None):
        room = by_id[room_id]
        return {
            "id": key,
            "kind": kind,
            "room": {"slug": room.slug, "name": room.name},
            "user": {"name": user_name, "isYou": user_id == user.id},
            "detail": detail or {},
            "at": _iso(moment),
            "_sort": moment,
        }

    items = [
        item(f"e{event.id}", event.kind, event.room_id, event.user_id, name, event.created_at, event.detail)
        for event, name in stored
    ]
    items += [
        item(f"j{member.id}", JOINED, member.room_id, member.user_id, name, member.joined_at)
        for member, name in joins
    ]
    items += [
        item(f"c{room.id}", CREATED, room.id, room.owner_id, owners.get(room.owner_id, "Someone"), room.created_at)
        for room in rooms
    ]
    items.sort(key=lambda x: x["_sort"], reverse=True)
    items = items[:limit]
    for entry in items:
        del entry["_sort"]
    return {"items": items, "rooms": room_list}


async def list_member_activity(
    db: AsyncSession,
    user: User,
    room_slug: str | None = None,
    limit_per_member: int = 12,
) -> dict:
    """Per-member live status, emails (for room owners), stats, and activity panels."""
    from collections import defaultdict
    from sqlalchemy import func

    from app.models.room_access import RoomRole
    from app.models.room_join_request import RoomJoinRequest
    from app.models.room_message import RoomMessage
    from app.models.room_removed_member import RoomRemovedMember
    from app.services.collab_service import hub

    safe_limit = max(1, min(limit_per_member, 30))
    rooms = (
        await db.execute(
            select(Room)
            .outerjoin(
                RoomMember,
                (RoomMember.room_id == Room.id) & (RoomMember.user_id == user.id),
            )
            .where(or_(Room.owner_id == user.id, RoomMember.id.is_not(None)))
        )
    ).scalars().all()
    if room_slug is not None:
        rooms = [r for r in rooms if r.slug == room_slug]
        if not rooms:
            raise RoomNotFound()

    room_list = sorted(
        ({"slug": r.slug, "name": r.name} for r in rooms),
        key=lambda r: r["name"].lower(),
    )
    if not rooms:
        return {
            "members": [],
            "rooms": [],
            "is_owner": False,
            "summary": {
                "total_members": 0,
                "online_count": 0,
                "offline_count": 0,
                "pending_count": 0,
                "removed_count": 0,
            },
        }

    room_ids = [r.id for r in rooms]
    by_id = {r.id: r for r in rooms}
    owned_ids = {r.id for r in rooms if r.owner_id == user.id}

    owners = {
        u.id: u
        for u in (
            await db.scalars(select(User).where(User.id.in_({r.owner_id for r in rooms})))
        ).all()
    }
    member_rows = (
        await db.execute(
            select(RoomMember, User)
            .join(User, User.id == RoomMember.user_id)
            .where(RoomMember.room_id.in_(room_ids))
            .order_by(RoomMember.joined_at.asc())
        )
    ).all()
    role_rows = (
        await db.execute(
            select(RoomRole.room_id, RoomRole.user_id, RoomRole.role).where(
                RoomRole.room_id.in_(room_ids)
            )
        )
    ).all()
    roles_map = {(rid, uid): role for rid, uid, role in role_rows}

    pending_rows = []
    removed_rows = []
    if owned_ids:
        pending_rows = (
            await db.execute(
                select(RoomJoinRequest, User)
                .join(User, User.id == RoomJoinRequest.user_id)
                .where(
                    RoomJoinRequest.room_id.in_(owned_ids),
                    RoomJoinRequest.status == "pending",
                )
                .order_by(RoomJoinRequest.requested_at.asc())
            )
        ).all()
        removed_rows = (
            await db.execute(
                select(RoomRemovedMember, User)
                .join(User, User.id == RoomRemovedMember.user_id)
                .where(RoomRemovedMember.room_id.in_(owned_ids))
                .order_by(RoomRemovedMember.removed_at.desc())
            )
        ).all()

    event_rows = (
        await db.execute(
            select(RoomEvent, User.name)
            .join(User, User.id == RoomEvent.user_id)
            .where(RoomEvent.room_id.in_(room_ids), RoomEvent.kind.in_(KINDS))
            .order_by(RoomEvent.created_at.desc(), RoomEvent.id.desc())
        )
    ).all()

    msg_stats_rows = (
        await db.execute(
            select(
                RoomMessage.room_id,
                RoomMessage.user_id,
                func.count(RoomMessage.id),
                func.max(RoomMessage.created_at),
            )
            .where(
                RoomMessage.room_id.in_(room_ids),
                RoomMessage.user_id.is_not(None),
            )
            .group_by(RoomMessage.room_id, RoomMessage.user_id)
        )
    ).all()
    msg_stats = {
        (rid, uid): (count, last_at)
        for rid, uid, count, last_at in msg_stats_rows
    }

    def empty_stats():
        return {
            "edited": 0,
            "file_created": 0,
            "file_renamed": 0,
            "file_deleted": 0,
            "language": 0,
            "version_saved": 0,
            "version_restored": 0,
            "messages": 0,
            "total": 0,
        }

    stats_by_key: dict[tuple[int, int], dict] = defaultdict(empty_stats)
    events_by_key: dict[tuple[int, int], list[dict]] = defaultdict(list)
    last_event_at: dict[tuple[int, int], datetime] = {}

    for event, name in event_rows:
        key = (event.room_id, event.user_id)
        st = stats_by_key[key]
        if event.kind in st:
            st[event.kind] += 1
        st["total"] += 1
        prev_last = last_event_at.get(key)
        if prev_last is None or event.created_at > prev_last:
            last_event_at[key] = event.created_at
        if len(events_by_key[key]) < safe_limit:
            room = by_id[event.room_id]
            events_by_key[key].append(
                {
                    "id": f"e{event.id}",
                    "kind": event.kind,
                    "room": {"slug": room.slug, "name": room.name},
                    "user": {"name": name, "isYou": event.user_id == user.id},
                    "detail": event.detail or {},
                    "at": _iso(event.created_at),
                }
            )

    for (rid, uid), (count, msg_last_at) in msg_stats.items():
        st = stats_by_key[(rid, uid)]
        st["messages"] = count
        st["total"] += count
        if msg_last_at is not None:
            prev_last = last_event_at.get((rid, uid))
            if prev_last is None or msg_last_at > prev_last:
                last_event_at[(rid, uid)] = msg_last_at

    def visible_email(room_id: int, member_uid: int, raw_email: str | None) -> str | None:
        if not raw_email:
            return None
        if room_id in owned_ids or member_uid == user.id:
            return raw_email.strip().lower()
        return None

    def latest_iso(*moments: datetime | None) -> str | None:
        valid = [m for m in moments if m is not None]
        if not valid:
            return None
        return _iso(max(valid))

    online_cache = {r.slug: hub.online_user_ids(r.slug) for r in rooms}
    rows: list[dict] = []

    for room in rooms:
        online_ids = online_cache[room.slug]
        owner = owners.get(room.owner_id)
        owner_key = (room.id, room.owner_id)
        owner_stats = dict(stats_by_key.get(owner_key) or empty_stats())
        owner_recent = list(events_by_key.get(owner_key, []))
        if owner and len(owner_recent) < safe_limit:
            owner_recent.append(
                {
                    "id": f"c{room.id}",
                    "kind": CREATED,
                    "room": {"slug": room.slug, "name": room.name},
                    "user": {"name": owner.name, "isYou": owner.id == user.id},
                    "detail": {},
                    "at": _iso(room.created_at),
                }
            )
        rows.append(
            {
                "key": f"{room.id}:{room.owner_id}:active",
                "user_id": room.owner_id,
                "name": owner.name if owner else "Owner",
                "email": visible_email(room.id, room.owner_id, owner.email if owner else None),
                "is_owner": True,
                "can_manage": room.id in owned_ids,
                "role": "owner",
                "status": "online" if room.owner_id in online_ids else "offline",
                "room": {"id": room.id, "slug": room.slug, "name": room.name},
                "joined_at": _iso(room.created_at),
                "requested_at": None,
                "removed_at": None,
                "request_id": None,
                "last_active_at": latest_iso(last_event_at.get(owner_key), room.created_at),
                "stats": owner_stats,
                "recent_activity": owner_recent[:safe_limit],
            }
        )

    for member, member_user in member_rows:
        room = by_id[member.room_id]
        online_ids = online_cache[room.slug]
        mkey = (room.id, member_user.id)
        m_stats = dict(stats_by_key.get(mkey) or empty_stats())
        m_recent = list(events_by_key.get(mkey, []))
        if len(m_recent) < safe_limit:
            m_recent.append(
                {
                    "id": f"j{member.id}",
                    "kind": JOINED,
                    "room": {"slug": room.slug, "name": room.name},
                    "user": {"name": member_user.name, "isYou": member_user.id == user.id},
                    "detail": {},
                    "at": _iso(member.joined_at),
                }
            )
        rows.append(
            {
                "key": f"{room.id}:{member_user.id}:active",
                "user_id": member_user.id,
                "name": member_user.name,
                "email": visible_email(room.id, member_user.id, member_user.email),
                "is_owner": False,
                "can_manage": room.id in owned_ids,
                "role": roles_map.get((room.id, member_user.id), "editor"),
                "status": "online" if member_user.id in online_ids else "offline",
                "room": {"id": room.id, "slug": room.slug, "name": room.name},
                "joined_at": _iso(member.joined_at),
                "requested_at": None,
                "removed_at": None,
                "request_id": None,
                "last_active_at": latest_iso(last_event_at.get(mkey), member.joined_at),
                "stats": m_stats,
                "recent_activity": m_recent[:safe_limit],
            }
        )

    for req, req_user in pending_rows:
        room = by_id[req.room_id]
        rows.append(
            {
                "key": f"{room.id}:{req_user.id}:pending:{req.id}",
                "user_id": req_user.id,
                "name": req_user.name,
                "email": req_user.email.strip().lower(),
                "is_owner": False,
                "can_manage": True,
                "role": req.requested_role or "viewer",
                "status": "pending",
                "room": {"id": room.id, "slug": room.slug, "name": room.name},
                "joined_at": None,
                "requested_at": _iso(req.requested_at) if req.requested_at else None,
                "removed_at": None,
                "request_id": req.id,
                "last_active_at": _iso(req.requested_at) if req.requested_at else None,
                "stats": empty_stats(),
                "recent_activity": [],
            }
        )

    for rem, rem_user in removed_rows:
        room = by_id[rem.room_id]
        rkey = (room.id, rem_user.id)
        rows.append(
            {
                "key": f"{room.id}:{rem_user.id}:removed",
                "user_id": rem_user.id,
                "name": rem_user.name,
                "email": rem_user.email.strip().lower(),
                "is_owner": False,
                "can_manage": True,
                "role": "removed",
                "status": "removed",
                "room": {"id": room.id, "slug": room.slug, "name": room.name},
                "joined_at": None,
                "requested_at": None,
                "removed_at": _iso(rem.removed_at) if rem.removed_at else None,
                "request_id": None,
                "last_active_at": latest_iso(last_event_at.get(rkey), rem.removed_at),
                "stats": dict(stats_by_key.get(rkey) or empty_stats()),
                "recent_activity": list(events_by_key.get(rkey, []))[:safe_limit],
            }
        )

    status_rank = {"pending": 0, "online": 1, "offline": 2, "removed": 3}
    rows.sort(
        key=lambda r: (
            status_rank.get(r["status"], 9),
            0 if r["is_owner"] else 1,
            r["name"].lower(),
        )
    )

    summary = {
        "total_members": sum(1 for r in rows if r["status"] in ("online", "offline")),
        "online_count": sum(1 for r in rows if r["status"] == "online"),
        "offline_count": sum(1 for r in rows if r["status"] == "offline"),
        "pending_count": sum(1 for r in rows if r["status"] == "pending"),
        "removed_count": sum(1 for r in rows if r["status"] == "removed"),
    }

    return {
        "members": rows,
        "rooms": room_list,
        "is_owner": bool(room_slug and rooms[0].id in owned_ids)
        if room_slug
        else bool(owned_ids),
        "summary": summary,
    }
