"""Feature 20: live numbers about the running server, for load testing.

Read only: it looks at the room hub and the run queue and changes nothing.
Counts only, never names, room links or code, so any logged-in user may see it.
"""
from __future__ import annotations

import asyncio
import logging
import time

from app.core.config import settings
from app.services.collab_service import MAX_CLIENTS_PER_ROOM, CollabHub

log = logging.getLogger(__name__)

STARTED = time.monotonic()
QUEUE_STATES = ("waiting", "prioritized", "delayed", "active")


def room_stats(hub: CollabHub) -> dict:
    """Rooms that someone has open right now, and how full the fullest one is."""
    sizes = [len(state.clients) for state in hub._rooms.values() if state.clients]
    return {
        "open": len(sizes),
        "connections": sum(sizes),
        "largestRoom": max(sizes, default=0),
        "maxPerRoom": MAX_CLIENTS_PER_ROOM,
    }


async def queue_stats(queue) -> dict:
    """Runs waiting for the worker and runs in progress. Redis down -> available False."""
    try:
        counts = await asyncio.wait_for(queue.getJobCounts(*QUEUE_STATES), timeout=1.5)
    except Exception:
        log.warning("stats: the run queue is not reachable", exc_info=False)
        return {"available": False}
    return {
        "available": True,
        "waiting": int(counts.get("waiting", 0)) + int(counts.get("prioritized", 0)) + int(counts.get("delayed", 0)),
        "running": int(counts.get("active", 0)),
        "workerSlots": settings.WORKER_CONCURRENCY,
    }


async def snapshot(hub: CollabHub, queue) -> dict:
    return {
        "uptimeSeconds": int(time.monotonic() - STARTED),
        "rooms": room_stats(hub),
        "runs": await queue_stats(queue),
    }
