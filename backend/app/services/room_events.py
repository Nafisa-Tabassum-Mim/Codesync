"""Activity feed (Feature 13f): record what happens in a room and list it.

Recorded here (table room_events):
    run               who ran which file, and how it ended (worker)
    language          who switched the room's language, from what to what (room socket)
    version_saved     the owner saved a version (Feature 15)
    version_restored  the owner restored a version (Feature 15)
Read from existing tables, so nothing new is written for them:
    created           rooms.created_at
    joined            room_members.joined_at (only the first time someone joins)

Only people in a room (the owner and members) ever see its events.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_event import RoomEvent
from app.models.user import User

log = logging.getLogger(__name__)

RUN, LANGUAGE, VERSION_SAVED, VERSION_RESTORED = "run", "language", "version_saved", "version_restored"
CREATED, JOINED = "created", "joined"
KINDS = {RUN, LANGUAGE, VERSION_SAVED, VERSION_RESTORED}

MAX_EVENTS_PER_ROOM = 200  # older events are removed, so the table stays small
MAX_FEED = 100
MAX_FILE_NAME = 100
MAX_MESSAGE = 160


class RoomNotFound(Exception):
    pass


def clean_detail(kind: str, detail: dict) -> dict:
    """Keep only short, known fields: event details are shown to other people."""
    def text(value, limit):
        return value[:limit] if isinstance(value, str) else None

    if kind == RUN:
        out = {
            "file": text(detail.get("file"), MAX_FILE_NAME),
            "language": text(detail.get("language"), 30),
            "verdict": text(detail.get("verdict"), 30),
            "message": text(detail.get("message"), MAX_MESSAGE),
        }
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


async def record_event_safely(session_factory, room_id: int, user_id: int, kind: str, detail: dict) -> None:
    """Record in its own session. A feed problem must never break a run or a room."""
    try:
        async with session_factory() as db:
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
            .where(RoomEvent.room_id.in_(ids))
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
