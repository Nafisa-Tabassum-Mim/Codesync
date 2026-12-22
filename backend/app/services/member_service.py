from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room, RoomMember
from app.models.room_access import RoomRole
from app.models.room_removed_member import RoomRemovedMember
from app.models.user import User
from app.services.collab_service import hub

REMOVED_MESSAGE = "You were removed from this room. Ask the owner to let you back in."


class MemberRoomNotFound(Exception):
    pass


class MemberForbidden(Exception):
    pass


class MemberNotFound(Exception):
    pass


class MemberActionError(Exception):
    pass


async def is_removed(db: AsyncSession, room_id: int, user_id: int) -> bool:
    found = await db.scalar(
        select(RoomRemovedMember.id).where(
            RoomRemovedMember.room_id == room_id,
            RoomRemovedMember.user_id == user_id,
        )
    )
    return found is not None


async def _get_room(db: AsyncSession, slug: str) -> Room:
    room = await db.scalar(select(Room).where(Room.slug == slug))
    if room is None:
        raise MemberRoomNotFound("Room not found")
    return room


async def _require_member_or_owner(db: AsyncSession, user: User, slug: str) -> Room:
    room = await _get_room(db, slug)
    if room.owner_id == user.id:
        return room
    member_id = await db.scalar(
        select(RoomMember.id).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if member_id is None:
        raise MemberRoomNotFound("Room not found")
    return room


async def _require_owner(db: AsyncSession, user: User, slug: str) -> Room:
    room = await _get_room(db, slug)
    if room.owner_id != user.id:
        raise MemberForbidden("Only the room owner can manage members")
    return room


async def list_members(db: AsyncSession, user: User, slug: str) -> dict:
    room = await _require_member_or_owner(db, user, slug)
    owner = await db.get(User, room.owner_id)
    members_rows = (
        await db.execute(
            select(User.id, User.name, User.email, RoomMember.joined_at)
            .join(RoomMember, RoomMember.user_id == User.id)
            .where(RoomMember.room_id == room.id)
            .order_by(RoomMember.joined_at.asc())
        )
    ).all()

    roles_rows = (
        await db.execute(
            select(RoomRole.user_id, RoomRole.role).where(RoomRole.room_id == room.id)
        )
    ).all()
    roles_map = {uid: r for uid, r in roles_rows}
    is_owner_viewer = room.owner_id == user.id
    online_ids = hub.online_user_ids(room.slug)

    def visible_email(uid: int, raw_email: str | None) -> str | None:
        if not raw_email:
            return None
        if is_owner_viewer or uid == user.id:
            return raw_email.strip().lower()
        return None

    items = [
        {
            "user_id": room.owner_id,
            "name": owner.name if owner else "Owner",
            "email": visible_email(room.owner_id, owner.email if owner else None),
            "is_owner": True,
            "role": "editor",
            "is_online": room.owner_id in online_ids,
            "status": "online" if room.owner_id in online_ids else "offline",
            "joined_at": room.created_at,
        }
    ]
    for uid, name, email, joined_at in members_rows:
        items.append(
            {
                "user_id": uid,
                "name": name,
                "email": visible_email(uid, email),
                "is_owner": False,
                "role": roles_map.get(uid, "editor"),
                "is_online": uid in online_ids,
                "status": "online" if uid in online_ids else "offline",
                "joined_at": joined_at,
            }
        )
    return {"members": items, "is_owner": is_owner_viewer}


async def leave_room(db: AsyncSession, user: User, slug: str) -> None:
    room = await _get_room(db, slug)
    if room.owner_id == user.id:
        raise MemberActionError("The owner cannot leave the room. Delete the room instead.")

    member = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == user.id
        )
    )
    if member is None:
        raise MemberRoomNotFound("Room not found")

    await db.delete(member)
    await db.execute(
        delete(RoomRole).where(RoomRole.room_id == room.id, RoomRole.user_id == user.id)
    )
    await db.commit()
    await hub.kick(slug, user.id)


async def remove_member(
    db: AsyncSession, owner: User, slug: str, target_user_id: int
) -> None:
    room = await _require_owner(db, owner, slug)
    if target_user_id == room.owner_id:
        raise MemberForbidden("The room owner cannot be removed.")

    member = await db.scalar(
        select(RoomMember).where(
            RoomMember.room_id == room.id, RoomMember.user_id == target_user_id
        )
    )
    if member is None:
        raise MemberNotFound("Member not found in this room")

    await db.delete(member)
    await db.execute(
        delete(RoomRole).where(
            RoomRole.room_id == room.id, RoomRole.user_id == target_user_id
        )
    )
    already_removed = await is_removed(db, room.id, target_user_id)
    if not already_removed:
        db.add(
            RoomRemovedMember(
                room_id=room.id,
                user_id=target_user_id,
                removed_by=owner.id,
            )
        )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        await db.execute(
            delete(RoomMember).where(
                RoomMember.room_id == room.id, RoomMember.user_id == target_user_id
            )
        )
        await db.commit()

    await hub.kick(slug, target_user_id)


async def list_removed_members(db: AsyncSession, owner: User, slug: str) -> list[dict]:
    room = await _require_owner(db, owner, slug)
    rows = (
        await db.execute(
            select(User.id, User.name, User.email, RoomRemovedMember.removed_at)
            .join(RoomRemovedMember, RoomRemovedMember.user_id == User.id)
            .where(RoomRemovedMember.room_id == room.id)
            .order_by(RoomRemovedMember.removed_at.desc())
        )
    ).all()
    return [
        {
            "user_id": uid,
            "name": name,
            "email": email.strip().lower(),
            "removed_at": removed_at,
        }
        for uid, name, email, removed_at in rows
    ]


async def allow_member_back(
    db: AsyncSession, owner: User, slug: str, target_user_id: int
) -> None:
    room = await _require_owner(db, owner, slug)
    removed = await db.scalar(
        select(RoomRemovedMember).where(
            RoomRemovedMember.room_id == room.id,
            RoomRemovedMember.user_id == target_user_id,
        )
    )
    if removed is None:
        raise MemberNotFound("Removed user not found")
    await db.delete(removed)
    await db.commit()
