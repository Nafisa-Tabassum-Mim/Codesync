"""Feature 15: save, list and restore earlier versions of a room."""
import asyncio
import base64
from datetime import timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_snapshot import RoomSnapshot
from app.models.room_version import RoomVersion
from app.models.user import User
from app.services import room_events
from app.services.collab_service import RoomState, hub
from app.services.room_doc import InvalidUpdate, RoomDoc
from app.services.room_generation import start_new_generation

MAX_VERSION_BYTES = 5_000_000


class VersionNotFound(Exception):
    """The room or the version does not exist, or this user may not see it."""


class VersionForbidden(Exception):
    pass


class VersionConflict(Exception):
    pass


class VersionTooLarge(Exception):
    pass


class VersionInvalid(Exception):
    pass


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


async def _get_visible_room(db: AsyncSession, user: User, room_id: int) -> Room:
    """The room, if this user owns it or is a member of it."""
    room = await db.get(Room, room_id)
    if room is None:
        raise VersionNotFound("Room not found")
    if room.owner_id != user.id:
        member_id = await db.scalar(
            select(RoomMember.id).where(
                RoomMember.room_id == room_id,
                RoomMember.user_id == user.id,
            )
        )
        if member_id is None:
            raise VersionNotFound("Room not found")
    return room


def _version_info(version: RoomVersion) -> dict:
    created_at = version.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {
        "id": version.id,
        "created_at": created_at.isoformat(),
        "size_bytes": len(version.state),
    }


async def create_version(db: AsyncSession, user: User, room_id: int) -> dict:
    """Save what is in the room now. The same content is not saved twice in a row."""
    room = await _get_visible_room(db, user, room_id)
    if room.owner_id != user.id:
        raise VersionForbidden("Only the room owner can save versions")

    live_room = hub._rooms.get(room.slug)
    if live_room is not None:
        state = live_room.doc.full_state()
    else:
        saved = await db.get(RoomSnapshot, room_id)
        state = bytes(saved.state) if saved is not None else None

    if not state:
        raise VersionConflict("No room content to save yet")
    if len(state) > MAX_VERSION_BYTES:
        raise VersionTooLarge("Room content is too large")

    version = await save_room_version(db, room_id, state)
    if version is not None:  # Feature 13f: activity feed
        await room_events.record_event(
            db, room_id, user.id, room_events.VERSION_SAVED, {"version": version.id}
        )
    await db.commit()
    if version is None:
        latest = await list_room_versions(db, room_id, limit=1)
        return {**_version_info(latest[0]), "saved": False}
    return {**_version_info(version), "saved": True}


async def get_versions(db: AsyncSession, user: User, room_id: int, limit: int) -> list[dict]:
    await _get_visible_room(db, user, room_id)
    versions = await list_room_versions(db, room_id, limit=limit)
    return [_version_info(version) for version in versions]


async def get_version_detail(
    db: AsyncSession, user: User, room_id: int, version_id: int
) -> dict:
    await _get_visible_room(db, user, room_id)
    version = await get_room_version(db, room_id, version_id)
    if version is None:
        raise VersionNotFound("Version not found")
    return {
        **_version_info(version),
        "state_base64": base64.b64encode(version.state).decode("ascii"),
    }


async def restore_version(
    db: AsyncSession, user: User, room_id: int, version_id: int
) -> dict:
    """Put an earlier version back, for the saved room and for everyone who has it open."""
    room = await _get_visible_room(db, user, room_id)
    if room.owner_id != user.id:
        raise VersionForbidden("Only the room owner can restore versions")

    version = await get_room_version(db, room_id, version_id)
    if version is None:
        raise VersionNotFound("Version not found")

    restored_state = bytes(version.state)
    if not restored_state or len(restored_state) > MAX_VERSION_BYTES:
        raise VersionInvalid("Invalid version data")
    try:
        RoomDoc().apply(restored_state)
    except InvalidUpdate:
        raise VersionInvalid("Invalid version data")

    # Block new joins while the snapshot and in-memory document are replaced.
    async with hub._load_lock:
        live_room = hub._rooms.get(room.slug)
        if live_room is not None and not hasattr(live_room, "save_lock"):
            raise VersionConflict("Room is unavailable for restore")
        if live_room is not None:
            live_room.restoring = True

        try:
            if live_room is not None:
                async with live_room.save_lock:
                    result = await _commit_restored_version(
                        db, room_id, version_id, restored_state, live_room.doc.full_state()
                    )
            else:
                snapshot = await db.get(RoomSnapshot, room_id)
                previous = bytes(snapshot.state) if snapshot is not None else None
                result = await _commit_restored_version(
                    db, room_id, version_id, restored_state, previous
                )

            if result["restored"] and live_room is not None:
                # The old Yjs document must never receive more updates.
                # Existing clients reconnect with a fresh document generation.
                new_doc = RoomDoc()
                new_doc.apply(restored_state)
                hub._rooms[room.slug] = RoomState(
                    doc=new_doc, room_id=room_id, generation=result["generation"]
                )
                # Any pending autosave of the previous document must not overwrite the restore.
                live_room.dirty = False
        except Exception:
            if live_room is not None:
                live_room.restoring = False
            raise

    if result["restored"] and live_room is not None:

        async def disconnect_for_restore(client):
            try:
                await client.ws.send_json({"type": "version_restored", "generation": hub._rooms[room.slug].generation})
            except Exception:
                pass
            try:
                await client.ws.close(code=4001)
            except Exception:
                pass

        await asyncio.gather(
            *(disconnect_for_restore(client) for client in list(live_room.clients)),
            return_exceptions=True,
        )
    if result["restored"]:  # Feature 13f: activity feed
        await room_events.record_event(
            db, room_id, user.id, room_events.VERSION_RESTORED, {"version": version_id}
        )
        await db.commit()
    return result


async def _commit_restored_version(db, room_id, version_id, restored_state, previous_state):
    if previous_state == restored_state:
        return {"restored": False, "version_id": version_id, "backup_version_id": None}

    backup = None
    if previous_state:
        backup = await save_room_version(db, room_id, previous_state)
    snapshot = await db.get(RoomSnapshot, room_id)
    if snapshot is None:
        db.add(RoomSnapshot(room_id=room_id, state=restored_state))
    else:
        snapshot.state = restored_state
    # Feature 9: saved with the snapshot, so browsers that were offline during the
    # restore see a new generation and do not merge their old copy back in
    generation = await start_new_generation(db, room_id)
    await db.commit()
    return {
        "restored": True,
        "version_id": version_id,
        "backup_version_id": backup.id if backup is not None else None,
        "generation": generation,
    }
