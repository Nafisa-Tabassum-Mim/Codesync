from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.room_activity import RoomActivity, utcnow


async def initialize_room_activity(db: AsyncSession) -> int:
    result = await db.scalars(
        select(Room.id)
        .outerjoin(RoomActivity, Room.id == RoomActivity.room_id)
        .where(RoomActivity.room_id.is_(None))
    )
    missing = list(result.all())
    if missing:
        current_time = utcnow()
        db.add_all(
            RoomActivity(room_id=room_id, last_active_at=current_time)
            for room_id in missing
        )
        await db.commit()
    return len(missing)


async def touch_room_activity(db: AsyncSession, room_id: int) -> None:
    await db.merge(RoomActivity(room_id=room_id, last_active_at=utcnow()))


async def preview_inactive_rooms(
    db: AsyncSession, inactive_days: int = 90, now: datetime | None = None
) -> list[tuple[int, str, datetime]]:
    if inactive_days <= 0:
        raise ValueError("inactive_days must be positive")
    cutoff = (now or utcnow()) - timedelta(days=inactive_days)
    result = await db.execute(
        select(Room.id, Room.slug, RoomActivity.last_active_at)
        .join(RoomActivity, Room.id == RoomActivity.room_id)
        .where(RoomActivity.last_active_at < cutoff)
        .order_by(RoomActivity.last_active_at)
    )
    return list(result.all())
