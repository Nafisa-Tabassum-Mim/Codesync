"""Feature 9: the stored generation of each room's document.

Neither function commits: the caller commits, so a restore saves the new
snapshot and the new generation together.
"""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room_generation import RoomGeneration


def _new_id() -> str:
    return uuid.uuid4().hex


async def get_generation(db: AsyncSession, room_id: int) -> str:
    """The room's current generation; a room that has none yet gets one."""
    row = await db.get(RoomGeneration, room_id)
    if row is None:
        row = RoomGeneration(room_id=room_id, generation=_new_id())
        db.add(row)
        await db.flush()
    return row.generation


async def start_new_generation(db: AsyncSession, room_id: int) -> str:
    """Called when a version is restored: browsers holding the old copy must drop it."""
    row = await db.get(RoomGeneration, room_id)
    generation = _new_id()
    if row is None:
        db.add(RoomGeneration(room_id=room_id, generation=generation))
    else:
        row.generation = generation
    await db.flush()
    return generation
