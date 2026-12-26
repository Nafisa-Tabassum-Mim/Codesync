from collections import defaultdict, deque
from datetime import timezone
import time

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_message import RoomMessage
from app.models.room_removed_member import RoomRemovedMember
from app.models.user import User

MAX_MESSAGE_CHARS = 1_000
MAX_MESSAGES_PER_ROOM = 500
PAGE_SIZE = 50
RATE_LIMIT_COUNT = 5
RATE_LIMIT_WINDOW_SEC = 5.0

_rate_buckets: dict[int, deque[float]] = defaultdict(deque)


class ChatValidationError(Exception):
    pass


class ChatRateLimited(Exception):
    pass


class ChatRoomNotFound(Exception):
    pass


def reset_rate_limits() -> None:
    _rate_buckets.clear()


def check_rate_limit(user_id: int, now: float | None = None) -> None:
    ts = time.monotonic() if now is None else now
    bucket = _rate_buckets[user_id]
    cutoff = ts - RATE_LIMIT_WINDOW_SEC
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_COUNT:
        raise ChatRateLimited("You are sending messages too fast. Please wait a moment.")
    bucket.append(ts)


def clean_text(raw: object) -> str:
    if not isinstance(raw, str):
        raise ChatValidationError("Message must be text")
    cleaned = raw.strip()
    if not cleaned:
        raise ChatValidationError("Message cannot be empty")
    if len(cleaned) > MAX_MESSAGE_CHARS:
        raise ChatValidationError(f"Message must be at most {MAX_MESSAGE_CHARS} characters")
    return cleaned


def serialize_message(msg: RoomMessage) -> dict:
    created_at = msg.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    else:
        created_at = created_at.astimezone(timezone.utc)
    return {
        "id": msg.id,
        "room_id": msg.room_id,
        "user_id": msg.user_id,
        "user_name": msg.user_name,
        "text": msg.text,
        "created_at": created_at.isoformat().replace("+00:00", "Z"),
    }


async def save_message(
    db: AsyncSession,
    room_id: int,
    user_id: int,
    raw_text: object,
    *,
    user_name: str,
) -> dict:
    cleaned = clean_text(raw_text)
    check_rate_limit(user_id)

    msg = RoomMessage(
        room_id=room_id,
        user_id=user_id,
        user_name=user_name,
        text=cleaned,
    )
    db.add(msg)
    await db.flush()

    # Keep only the newest MAX_MESSAGES_PER_ROOM messages per room
    stale_ids = (
        await db.scalars(
            select(RoomMessage.id)
            .where(RoomMessage.room_id == room_id)
            .order_by(RoomMessage.id.desc())
            .offset(MAX_MESSAGES_PER_ROOM)
        )
    ).all()
    if stale_ids:
        await db.execute(delete(RoomMessage).where(RoomMessage.id.in_(stale_ids)))

    await db.commit()
    await db.refresh(msg)
    return serialize_message(msg)


async def _require_room_member(db: AsyncSession, user: User, slug: str) -> Room:
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise ChatRoomNotFound()
    if room.owner_id == user.id:
        return room
    member_id = await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if member_id is None:
        raise ChatRoomNotFound()
    removed = await db.scalar(
        select(RoomRemovedMember.id).where(
            RoomRemovedMember.room_id == room.id, RoomRemovedMember.user_id == user.id
        )
    )
    if removed is not None:
        raise ChatRoomNotFound()
    return room


async def post_message(
    db: AsyncSession,
    user: User,
    slug: str,
    raw_text: object,
) -> dict:
    room = await _require_room_member(db, user, slug)
    return await save_message(db, room.id, user.id, raw_text, user_name=user.name)


async def list_messages(
    db: AsyncSession,
    user: User,
    slug: str,
    *,
    before: int | None = None,
    limit: int = PAGE_SIZE,
) -> dict:
    room = await _require_room_member(db, user, slug)
    safe_limit = max(1, min(limit, PAGE_SIZE))

    stmt = select(RoomMessage).where(RoomMessage.room_id == room.id)
    if before is not None:
        stmt = stmt.where(RoomMessage.id < before)
    stmt = stmt.order_by(RoomMessage.id.desc()).limit(safe_limit + 1)

    rows = list((await db.scalars(stmt)).all())
    has_more = len(rows) > safe_limit
    page = list(reversed(rows[:safe_limit]))
    return {
        "items": [serialize_message(m) for m in page],
        "has_more": has_more,
    }
