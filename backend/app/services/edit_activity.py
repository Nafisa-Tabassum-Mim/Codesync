"""Feature 13f: turn a person's changes in a room into activity feed rows.

Typing sends an update on nearly every key, so edits are written at most once
every WRITE_EVERY seconds per person and file. The feed still shows one
"edited" row per file that moves to the top while they keep typing (see
room_events.record_edit). Created, renamed and deleted files are written at once.
"""
from __future__ import annotations

import time

from app.services import room_events
from app.services.room_doc import EDITED, FILE_CREATED, FILE_DELETED, FILE_RENAMED

WRITE_EVERY = 30.0  # seconds
FORGET_AFTER = room_events.EDIT_SESSION.total_seconds()

_last_written: dict[tuple[int, int, str], float] = {}


def _due(room_id: int, user_id: int, file: str, now: float) -> bool:
    key = (room_id, user_id, file)
    last = _last_written.get(key)
    if last is not None and now - last < WRITE_EVERY:
        return False
    _last_written[key] = now
    if len(_last_written) > 2000:  # forget people who stopped typing long ago
        for old_key, moment in list(_last_written.items()):
            if now - moment > FORGET_AFTER:
                del _last_written[old_key]
    return True


async def record_changes(session_factory, room_id: int, user_id: int, changes: list[tuple], now: float | None = None) -> None:
    """changes come from RoomDoc.apply_tracked, e.g. [("edited", "main.py")]."""
    now = time.monotonic() if now is None else now
    for change in changes:
        kind = change[0]
        if kind == EDITED:
            if _due(room_id, user_id, change[1], now):
                await room_events.record_event_safely(session_factory, room_id, user_id, EDITED, {"file": change[1]})
        elif kind in (FILE_CREATED, FILE_DELETED):
            await room_events.record_event_safely(session_factory, room_id, user_id, kind, {"file": change[1]})
        elif kind == FILE_RENAMED:
            await room_events.record_event_safely(
                session_factory, room_id, user_id, kind, {"from": change[1], "to": change[2]}
            )
