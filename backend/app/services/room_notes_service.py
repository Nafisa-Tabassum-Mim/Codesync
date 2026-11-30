"""Service for room descriptions/notes and Room Info access control."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_note import RoomNote, utcnow
from app.models.user import User


class RoomNoteNotFoundError(Exception):
    pass


class RoomNoteForbiddenError(Exception):
    pass


def is_room_editor(room: Room, user: User) -> bool:
    """Only the room owner or an admin can edit the room description/notes."""
    return room.owner_id == user.id or bool(getattr(user, "is_admin", False))


async def get_descriptions_map(db: AsyncSession, room_ids: list[int]) -> dict[int, str]:
    """Fetch {room_id: description} for a list of room IDs."""
    if not room_ids:
        return {}
    try:
        rows = await db.execute(
            select(RoomNote.room_id, RoomNote.description).where(
                RoomNote.room_id.in_(room_ids)
            )
        )
        return {room_id: desc or "" for room_id, desc in rows.all()}
    except SQLAlchemyError:
        return {}


async def save_room_description(
    db: AsyncSession, room_id: int, description: str
) -> RoomNote:
    """Insert or update description for a room."""
    cleaned = (description or "").strip()
    note = await db.scalar(select(RoomNote).where(RoomNote.room_id == room_id))
    if note is None:
        note = RoomNote(room_id=room_id, description=cleaned, updated_at=utcnow())
        db.add(note)
    else:
        note.description = cleaned
        note.updated_at = utcnow()
    await db.commit()
    await db.refresh(note)
    return note


async def _load_room_and_access(
    db: AsyncSession, user: User, slug: str
) -> tuple[Room, str, RoomMember | None]:
    row = (
        await db.execute(
            select(Room, User.name)
            .join(User, User.id == Room.owner_id)
            .where(Room.slug == slug)
        )
    ).first()
    if row is None:
        raise RoomNoteNotFoundError("Room not found")

    room, owner_name = row
    membership = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if not is_room_editor(room, user) and membership is None:
        raise RoomNoteForbiddenError("You do not have access to this room")
    return room, owner_name, membership


async def get_room_info(db: AsyncSession, user: User, slug: str) -> dict:
    """Return full room info including complete description/notes and edit permission."""
    room, owner_name, membership = await _load_room_and_access(db, user, slug)

    member_names = list(
        (
            await db.scalars(
                select(User.name)
                .join(RoomMember, RoomMember.user_id == User.id)
                .where(RoomMember.room_id == room.id)
                .order_by(RoomMember.joined_at.asc())
                .limit(50)
            )
        ).all()
    )

    note = None
    try:
        note = await db.scalar(select(RoomNote).where(RoomNote.room_id == room.id))
    except SQLAlchemyError:
        note = None

    members = [owner_name, *member_names]
    return {
        "id": room.id,
        "slug": room.slug,
        "name": room.name,
        "language": room.language,
        "owner_name": owner_name,
        "is_owner": room.owner_id == user.id,
        "can_edit": is_room_editor(room, user),
        "member_count": len(members),
        "members": members,
        "description": note.description if note else "",
        "created_at": room.created_at,
        "joined_at": membership.joined_at if membership else room.created_at,
        "updated_at": note.updated_at if note else room.created_at,
    }


async def update_room_description(
    db: AsyncSession, user: User, slug: str, description: str
) -> dict:
    """Update room description/notes; restricted to room owner or admin."""
    row = (
        await db.execute(
            select(Room, User.name)
            .join(User, User.id == Room.owner_id)
            .where(Room.slug == slug)
        )
    ).first()
    if row is None:
        raise RoomNoteNotFoundError("Room not found")

    room, _ = row
    if not is_room_editor(room, user):
        raise RoomNoteForbiddenError(
            "Only the room owner or an admin can edit the description"
        )

    await save_room_description(db, room.id, description)
    return await get_room_info(db, user, slug)
