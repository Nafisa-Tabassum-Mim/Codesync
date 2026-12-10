from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room_version import RoomVersion


async def save_room_version(
    db: AsyncSession, room_id: int, state: bytes, keep_latest: int = 30
) -> RoomVersion | None:
    if keep_latest < 1:
        raise ValueError("keep_latest must be positive")
    if not isinstance(state, bytes) or not state:
        raise ValueError("A non-empty Yjs snapshot is required")

    newest = await db.scalar(
        select(RoomVersion)
        .where(RoomVersion.room_id == room_id)
        .order_by(RoomVersion.id.desc())
        .limit(1)
    )
    if newest is not None and newest.state == state:
        return None

    version = RoomVersion(room_id=room_id, state=state)
    db.add(version)
    await db.flush()

    old_ids = (
        await db.scalars(
            select(RoomVersion.id)
            .where(RoomVersion.room_id == room_id)
            .order_by(RoomVersion.id.desc())
            .offset(keep_latest)
        )
    ).all()
    if old_ids:
        await db.execute(delete(RoomVersion).where(RoomVersion.id.in_(old_ids)))
    return version


async def list_room_versions(db: AsyncSession, room_id: int, limit: int = 30):
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")
    result = await db.scalars(
        select(RoomVersion)
        .where(RoomVersion.room_id == room_id)
        .order_by(RoomVersion.id.desc())
        .limit(limit)
    )
    return list(result.all())


async def get_room_version(db: AsyncSession, room_id: int, version_id: int):
    return await db.scalar(
        select(RoomVersion).where(
            RoomVersion.id == version_id, RoomVersion.room_id == room_id
        )
    )
