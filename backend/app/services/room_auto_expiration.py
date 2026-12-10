import asyncio
import logging
import os

from app.core.database import SessionLocal
from app.services.collab_service import hub
from app.services.room_expiration import cleanup_inactive_rooms
from app.services.room_lifecycle import preview_inactive_rooms


RETENTION_DAYS = 90
CHECK_INTERVAL_SECONDS = 6 * 60 * 60
MAX_ROOMS_PER_CHECK = 20
logger = logging.getLogger(__name__)


def expiration_enabled():
    return os.environ.get("CODESYNC_AUTO_ROOM_EXPIRATION", "1") == "1"


async def check_expired_rooms(apply=False, session_factory=None, loaded_slugs=None):
    if session_factory is None:
        session_factory = SessionLocal
    if loaded_slugs is None:
        loaded_slugs = set(hub._rooms)

    async with session_factory() as db:
        candidates = await preview_inactive_rooms(db, inactive_days=RETENTION_DAYS)

    candidates = [
        room for room in candidates
        if room[1] not in loaded_slugs
    ][:MAX_ROOMS_PER_CHECK]
    if not apply:
        return candidates

    removed = []
    for _, slug, _ in candidates:
        if slug in hub._rooms:
            continue
        try:
            async with session_factory() as db:
                deleted = await cleanup_inactive_rooms(
                    db,
                    inactive_days=RETENTION_DAYS,
                    apply=True,
                    only_slug=slug,
                    keep_room_ids={
                        state.room_id for state in hub._rooms.values()
                        if state.room_id is not None
                    },
                    limit=1,
                )
                removed.extend(deleted)
        except Exception:
            logger.exception("Room expiration failed for %s", slug)
    return removed


async def expiration_worker(stop_event):
    logger.info("Automatic room expiration enabled (90-day inactivity threshold)")
    while not stop_event.is_set():
        try:
            removed = await check_expired_rooms(apply=True)
            if removed:
                logger.info("Expired %d inactive room(s)", len(removed))
        except Exception:
            logger.exception("Automatic room expiration check failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=CHECK_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            pass
