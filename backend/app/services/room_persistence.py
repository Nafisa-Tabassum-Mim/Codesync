from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room_snapshot import RoomSnapshot


async def load_snapshot(db: AsyncSession, room_id: int) -> bytes | None:
    saved = await db.get(RoomSnapshot, room_id)
    return bytes(saved.state) if saved is not None else None


async def save_snapshot(db: AsyncSession, room_id: int, state: bytes) -> None:
    snapshot = await db.get(RoomSnapshot, room_id)
    if snapshot is None:
        snapshot = RoomSnapshot(room_id=room_id, state=state)
        db.add(snapshot)
    else:
        snapshot.state = state
    await db.commit()
