import base64
from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.room import Room, RoomMember
from app.models.room_snapshot import RoomSnapshot
from app.models.user import User
from app.services import room_events
from app.services.room_doc import InvalidUpdate, RoomDoc
from app.services.room_generation import start_new_generation
from app.services.room_versions import get_room_version, list_room_versions, save_room_version

router = APIRouter(tags=["versions"])

MAX_VERSION_BYTES = 5_000_000


async def check_room_access(db: AsyncSession, user: User, room_id: int):
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if room.owner_id != user.id:
        member_id = await db.scalar(
            select(RoomMember.id).where(
                RoomMember.room_id == room_id,
                RoomMember.user_id == user.id,
            )
        )
        if member_id is None:
            raise HTTPException(status_code=404, detail="Room not found")
    return room


def version_info(version):
    created_at = version.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {
        "id": version.id,
        "created_at": created_at.isoformat(),
        "size_bytes": len(version.state),
    }


@router.post("/{room_id}/versions", status_code=201)
async def create_version(
    room_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await check_room_access(db, user, room_id)
    if room.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the room owner can save versions")

    from app.services.collab_service import hub

    live_room = hub._rooms.get(room.slug)
    if live_room is not None:
        state = live_room.doc.full_state()
    else:
        saved = await db.get(RoomSnapshot, room_id)
        state = bytes(saved.state) if saved is not None else None

    if not state:
        raise HTTPException(status_code=409, detail="No room content to save yet")
    if len(state) > MAX_VERSION_BYTES:
        raise HTTPException(status_code=413, detail="Room content is too large")

    version = await save_room_version(db, room_id, state)
    if version is not None:  # Feature 13f: activity feed
        await room_events.record_event(
            db, room_id, user.id, room_events.VERSION_SAVED, {"version": version.id}
        )
    await db.commit()
    if version is None:
        latest = await list_room_versions(db, room_id, limit=1)
        return {**version_info(latest[0]), "saved": False}
    return {**version_info(version), "saved": True}


@router.get("/{room_id}/versions")
async def get_versions(
    room_id: int,
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await check_room_access(db, user, room_id)
    versions = await list_room_versions(db, room_id, limit=limit)
    return [version_info(version) for version in versions]


@router.get("/{room_id}/versions/{version_id}")
async def get_version_detail(
    room_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await check_room_access(db, user, room_id)
    version = await get_room_version(db, room_id, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found")
    return {
        **version_info(version),
        "state_base64": base64.b64encode(version.state).decode("ascii"),
    }


@router.post("/{room_id}/versions/{version_id}/restore")
async def restore_version(
    room_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    room = await check_room_access(db, user, room_id)
    if room.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the room owner can restore versions")

    version = await get_room_version(db, room_id, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found")

    restored_state = bytes(version.state)
    if not restored_state or len(restored_state) > MAX_VERSION_BYTES:
        raise HTTPException(status_code=422, detail="Invalid version data")
    try:
        RoomDoc().apply(restored_state)
    except InvalidUpdate:
        raise HTTPException(status_code=422, detail="Invalid version data")

    from app.services.collab_service import RoomState, hub

    # Block new joins while the snapshot and in-memory document are replaced.
    async with hub._load_lock:
        live_room = hub._rooms.get(room.slug)
        if live_room is not None and not hasattr(live_room, "save_lock"):
            raise HTTPException(status_code=409, detail="Room is unavailable for restore")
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
        import asyncio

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
