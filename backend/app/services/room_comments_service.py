from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.room_comment import RoomComment
from app.models.user import User
from app.services import collab_service
from app.services.room_comment_rules import (
    CommentProblem, clean_comment_text, validate_anchor, verify_comment_action,
    verify_reply_capacity, verify_thread_capacity,
)


async def allowed_room(db: AsyncSession, user: User, slug: str) -> Room:
    try:
        return await collab_service.authorize(db, user, slug)
    except (collab_service.RoomNotFound, collab_service.RoomForbidden):
        raise CommentProblem(404, 'Room not found')


def as_item(comment: RoomComment, author_name: str) -> dict:
    return {
        'id': comment.id, 'room_id': comment.room_id, 'file_id': comment.file_id,
        'line': comment.line, 'anchor': comment.anchor, 'line_text': comment.line_text,
        'author_id': comment.author_id, 'author_name': author_name,
        'text': comment.text, 'resolved': comment.resolved,
        'reply_to': comment.reply_to, 'created_at': comment.created_at,
    }


async def list_comments(db: AsyncSession, room: Room, file_id: str | None = None) -> list[dict]:
    query = (
        select(RoomComment, User.name)
        .join(User, User.id == RoomComment.author_id)
        .where(RoomComment.room_id == room.id)
        .order_by(RoomComment.created_at, RoomComment.id)
    )
    if file_id is not None:
        query = query.where(RoomComment.file_id == file_id)
    result = await db.execute(query)
    return [as_item(item, name) for item, name in result.all()]


async def _lock_room(db: AsyncSession, room_id: int) -> None:
    await db.execute(select(Room.id).where(Room.id == room_id).with_for_update())


async def add_thread(db: AsyncSession, room: Room, user: User, data) -> dict:
    text = clean_comment_text(data.text)
    validate_anchor(data.file_id, data.line, data.anchor, data.line_text)
    await _lock_room(db, room.id)
    count = await db.scalar(
        select(func.count(RoomComment.id)).where(
            RoomComment.room_id == room.id, RoomComment.reply_to.is_(None)
        )
    )
    verify_thread_capacity(count or 0)
    item = RoomComment(
        room_id=room.id, file_id=data.file_id, line=data.line,
        anchor=data.anchor, line_text=data.line_text, text=text,
        author_id=user.id, resolved=False,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return as_item(item, user.name)


async def _get_comment(db: AsyncSession, room: Room, comment_id: int) -> RoomComment:
    item = await db.scalar(
        select(RoomComment).where(RoomComment.id == comment_id, RoomComment.room_id == room.id)
    )
    if item is None:
        raise CommentProblem(404, 'Comment not found')
    return item


async def add_reply(db: AsyncSession, room: Room, user: User, comment_id: int, text: str) -> dict:
    text = clean_comment_text(text)
    await _lock_room(db, room.id)
    root = await _get_comment(db, room, comment_id)
    if root.reply_to is not None:
        raise CommentProblem(422, 'Replies must be attached to the thread, not another reply')
    count = await db.scalar(
        select(func.count(RoomComment.id)).where(
            RoomComment.room_id == room.id, RoomComment.reply_to == root.id
        )
    )
    verify_reply_capacity(count or 0)
    item = RoomComment(
        room_id=room.id, file_id=root.file_id, line=root.line, anchor=root.anchor,
        line_text=root.line_text, author_id=user.id, text=text,
        resolved=False, reply_to=root.id,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return as_item(item, user.name)


async def set_resolved(db: AsyncSession, room: Room, user: User, comment_id: int, resolved: bool) -> dict:
    item = await _get_comment(db, room, comment_id)
    if item.reply_to is not None:
        raise CommentProblem(422, 'Only threads can be resolved')
    verify_comment_action(item.author_id, room.owner_id, user.id)
    item.resolved = resolved
    await db.commit()
    await db.refresh(item)
    name = await db.scalar(select(User.name).where(User.id == item.author_id))
    return as_item(item, name or '')


async def remove_comment(db: AsyncSession, room: Room, user: User, comment_id: int) -> None:
    item = await _get_comment(db, room, comment_id)
    verify_comment_action(item.author_id, room.owner_id, user.id)
    if item.reply_to is None:
        await db.execute(delete(RoomComment).where(
            RoomComment.room_id == room.id, RoomComment.reply_to == item.id
        ))
    await db.delete(item)
    await db.commit()
