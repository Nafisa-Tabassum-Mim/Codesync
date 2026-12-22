from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.room_comment import CommentItem, NewLineComment, NewReply, ResolveComment
from app.services import room_comments_service
from app.services.collab_service import hub
from app.services.room_comment_rules import CommentProblem

router = APIRouter(prefix='/api/rooms/{slug}/comments', tags=['room comments'])


def http_error(problem: CommentProblem) -> HTTPException:
    return HTTPException(status_code=problem.status, detail=problem.detail)


@router.get('', response_model=list[CommentItem])
async def all_comments(
    slug: str, file_id: str | None = Query(default=None, max_length=160),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    try:
        room = await room_comments_service.allowed_room(db, user, slug)
        return await room_comments_service.list_comments(db, room, file_id)
    except CommentProblem as problem:
        raise http_error(problem) from problem


@router.post('', response_model=CommentItem, status_code=201)
async def new_comment(
    slug: str, payload: NewLineComment,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    try:
        room = await room_comments_service.allowed_room(db, user, slug)
        item = await room_comments_service.add_thread(db, room, user, payload)
        await hub.broadcast(slug, {'type': 'comments_changed'})
        return item
    except CommentProblem as problem:
        raise http_error(problem) from problem


@router.post('/{comment_id}/replies', response_model=CommentItem, status_code=201)
async def new_reply(
    slug: str, comment_id: int, payload: NewReply,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    try:
        room = await room_comments_service.allowed_room(db, user, slug)
        item = await room_comments_service.add_reply(db, room, user, comment_id, payload.text)
        await hub.broadcast(slug, {'type': 'comments_changed'})
        return item
    except CommentProblem as problem:
        raise http_error(problem) from problem


@router.patch('/{comment_id}/resolved', response_model=CommentItem)
async def resolve_thread(
    slug: str, comment_id: int, payload: ResolveComment,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    try:
        room = await room_comments_service.allowed_room(db, user, slug)
        item = await room_comments_service.set_resolved(db, room, user, comment_id, payload.resolved)
        await hub.broadcast(slug, {'type': 'comments_changed'})
        return item
    except CommentProblem as problem:
        raise http_error(problem) from problem


@router.delete('/{comment_id}', status_code=204)
async def delete_comment(
    slug: str, comment_id: int,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    try:
        room = await room_comments_service.allowed_room(db, user, slug)
        await room_comments_service.remove_comment(db, room, user, comment_id)
        await hub.broadcast(slug, {'type': 'comments_changed'})
        return Response(status_code=204)
    except CommentProblem as problem:
        raise http_error(problem) from problem
