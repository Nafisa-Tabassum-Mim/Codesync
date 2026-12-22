import secrets

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_access import RoomRole
from app.services.room_lifecycle import touch_room_activity
from app.models.user import User
from app.schemas.room import CreateRoomRequest
from app.services import access_service, member_service, room_notes_service

MAX_ROOMS_PER_USER = 20


class RoomNotFound(Exception):
    pass


class RoomLimitReached(Exception):
    pass


class RoomRemoved(Exception):
    pass


def _room_dict(room, *, owner_name, is_owner, member_count, joined_at=None, description=""):
    return {
        "id": room.id,
        "slug": room.slug,
        "name": room.name,
        "language": room.language,
        "owner_name": owner_name,
        "is_owner": is_owner,
        "member_count": member_count,
        "description": description,
        "created_at": room.created_at,
        "joined_at": joined_at,
    }


async def _member_counts(db: AsyncSession, room_ids: list[int]) -> dict[int, int]:
    if not room_ids:
        return {}
    result = await db.execute(
        select(RoomMember.room_id, func.count(RoomMember.id))
        .where(RoomMember.room_id.in_(room_ids))
        .group_by(RoomMember.room_id)
    )
    return {room_id: count for room_id, count in result.all()}


async def create_room(db: AsyncSession, user: User, data: CreateRoomRequest) -> dict:
    owned = await db.scalar(
        select(func.count(Room.id)).where(Room.owner_id == user.id)
    )
    if (owned or 0) >= MAX_ROOMS_PER_USER:
        raise RoomLimitReached()

    room = Room(
        slug=secrets.token_urlsafe(16),  # unguessable
        name=data.name,
        language=data.language,
        owner_id=user.id,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)
    await touch_room_activity(db, room.id)
    await db.commit()

    if data.description:
        await room_notes_service.save_room_description(db, room.id, data.description)

    await access_service.ensure_access(db, room.id)

    return _room_dict(
        room,
        owner_name=user.name,
        is_owner=True,
        member_count=1,
        description=data.description,
    )


async def list_owned_rooms(db: AsyncSession, user: User) -> list[dict]:
    result = await db.execute(
        select(Room).where(Room.owner_id == user.id).order_by(Room.created_at.desc())
    )
    rooms = result.scalars().all()
    room_ids = [r.id for r in rooms]
    counts = await _member_counts(db, room_ids)
    descriptions = await room_notes_service.get_descriptions_map(db, room_ids)
    return [
        _room_dict(
            r,
            owner_name=user.name,
            is_owner=True,
            member_count=1 + counts.get(r.id, 0),
            description=descriptions.get(r.id, ""),
        )
        for r in rooms
    ]


async def list_shared_rooms(db: AsyncSession, user: User) -> list[dict]:
    result = await db.execute(
        select(Room, RoomMember.joined_at, User.name)
        .join(RoomMember, RoomMember.room_id == Room.id)
        .join(User, User.id == Room.owner_id)
        .where(RoomMember.user_id == user.id)
        .order_by(RoomMember.joined_at.desc())
    )
    rows = result.all()
    room_ids = [room.id for room, _, _ in rows]
    counts = await _member_counts(db, room_ids)
    descriptions = await room_notes_service.get_descriptions_map(db, room_ids)
    return [
        _room_dict(
            room,
            owner_name=owner_name,
            is_owner=False,
            member_count=1 + counts.get(room.id, 0),
            joined_at=joined_at,
            description=descriptions.get(room.id, ""),
        )
        for room, joined_at, owner_name in rows
    ]


async def delete_room(db: AsyncSession, user: User, room_id: int) -> None:
    room = await db.get(Room, room_id)
    # a room that belongs to someone else looks the same as a missing one
    if room is None or room.owner_id != user.id:
        raise RoomNotFound()
    await db.delete(room)
    await db.commit()


async def join_room(
    db: AsyncSession,
    user: User,
    slug: str,
    *,
    invite: str | None = None,
    password: str | None = None,
) -> dict:
    user_id = user.id
    result = await db.execute(
        select(Room, User.name)
        .join(User, User.id == Room.owner_id)
        .where(Room.slug == slug)
    )
    row = result.first()
    if row is None:
        raise RoomNotFound()

    room, owner_name = row
    role, is_new = await access_service.admit(
        db, room, user, invite=invite, password=password
    )

    info = _room_dict(
        room,
        owner_name=owner_name,
        is_owner=room.owner_id == user_id,
        member_count=1,
    )
    info["role"] = role

    if is_new:
        db.add(RoomMember(room_id=info["id"], user_id=user_id))
        db.add(RoomRole(room_id=info["id"], user_id=user_id, role=role))
        try:
            await db.commit()
        except IntegrityError:  # joined twice at the same moment
            await db.rollback()

    counts = await _member_counts(db, [info["id"]])
    descriptions = await room_notes_service.get_descriptions_map(db, [info["id"]])
    info["member_count"] = 1 + counts.get(info["id"], 0)
    info["description"] = descriptions.get(info["id"], "")
    
    
    names = await db.scalars(
        select(User.name)
        .join(RoomMember, RoomMember.user_id == User.id)
        .where(RoomMember.room_id == info["id"])
        .order_by(RoomMember.joined_at)
        .limit(20)
    )
    info["members"] = [owner_name, *names.all()]
    await touch_room_activity(db, room.id)
    await db.commit()
    return info