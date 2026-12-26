from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_explanation import AiExplanation
from app.models.room import Room, RoomMember
from app.models.room_comment import RoomComment
from app.models.room_activity import RoomActivity, utcnow
from app.models.room_event import RoomEvent
from app.models.room_generation import RoomGeneration
from app.models.room_access import RoomAccess, RoomRole
from app.models.room_message import RoomMessage
from app.models.room_removed_member import RoomRemovedMember
from app.models.room_snapshot import RoomSnapshot
from app.services.room_lifecycle import preview_inactive_rooms


MIN_INACTIVE_DAYS = 90


async def cleanup_inactive_rooms(
    db: AsyncSession,
    inactive_days: int = 90,
    now: datetime | None = None,
    apply: bool = False,
    only_slug: str | None = None,
    keep_room_ids: set[int] | None = None,
    limit: int = 20,
) -> list[tuple[int, str, datetime]]:
    if inactive_days < MIN_INACTIVE_DAYS:
        raise ValueError("inactive_days must be at least 90")
    if limit <= 0:
        raise ValueError("limit must be positive")
    if apply and not only_slug:
        raise ValueError("Deleting rooms requires a specific room slug")

    keep = keep_room_ids or set()
    candidates = await preview_inactive_rooms(db, inactive_days, now)
    candidates = [
        room for room in candidates
        if room[0] not in keep and (only_slug is None or room[1] == only_slug)
    ]
    if len(candidates) > limit:
        raise ValueError("Too many matching rooms; narrow the selection")
    if not apply:
        return candidates

    cutoff = (now or utcnow()) - timedelta(days=inactive_days)
    removed = []
    try:
        for room_id, slug, _ in candidates:
            row = await db.execute(
                select(Room, RoomActivity)
                .join(RoomActivity, Room.id == RoomActivity.room_id)
                .where(Room.id == room_id)
                .with_for_update()
            )
            found = row.first()
            if found is None:
                continue
            room, activity = found
            if room.slug != slug or activity.last_active_at >= cutoff:
                continue

            last_active = activity.last_active_at
            await db.execute(delete(RoomMember).where(RoomMember.room_id == room_id))
            await db.execute(delete(RoomSnapshot).where(RoomSnapshot.room_id == room_id))
            await db.execute(delete(RoomGeneration).where(RoomGeneration.room_id == room_id))
            await db.execute(delete(RoomEvent).where(RoomEvent.room_id == room_id))
            await db.execute(delete(RoomMessage).where(RoomMessage.room_id == room_id))
            await db.execute(delete(RoomRemovedMember).where(RoomRemovedMember.room_id == room_id))
            await db.execute(delete(RoomAccess).where(RoomAccess.room_id == room_id))
            await db.execute(delete(RoomRole).where(RoomRole.room_id == room_id))
            await db.execute(delete(AiExplanation).where(AiExplanation.room_id == room_id))
            await db.execute(delete(RoomActivity).where(RoomActivity.room_id == room_id))
            await db.execute(delete(RoomComment).where(RoomComment.room_id == room_id))
            await db.delete(room)
            removed.append((room_id, slug, last_active))
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return removed
