from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.snippet import Snippet, utcnow
from app.models.user import User
from app.schemas.snippet import CreateSnippetRequest, UpdateSnippetRequest

MAX_SNIPPETS_PER_USER = 100


class SnippetNotFound(Exception):
    pass


class SnippetLimitReached(Exception):
    pass


async def list_snippets(
    db: AsyncSession,
    user: User,
    q: str | None = None,
    language: str | None = None,
) -> list[Snippet]:
    stmt = select(Snippet).where(Snippet.owner_id == user.id)
    if q and q.strip():
        stmt = stmt.where(Snippet.title.ilike(f"%{q.strip()}%"))
    if language and language.strip():
        stmt = stmt.where(Snippet.language == language.strip().lower())
    stmt = stmt.order_by(Snippet.updated_at.desc(), Snippet.id.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def _get_owned_snippet(
    db: AsyncSession, user: User, snippet_id: int
) -> Snippet:
    snippet = await db.scalar(
        select(Snippet).where(Snippet.id == snippet_id, Snippet.owner_id == user.id)
    )
    if snippet is None:
        raise SnippetNotFound()
    return snippet


async def create_snippet(
    db: AsyncSession, user: User, data: CreateSnippetRequest
) -> Snippet:
    count = await db.scalar(
        select(func.count(Snippet.id)).where(Snippet.owner_id == user.id)
    )
    if (count or 0) >= MAX_SNIPPETS_PER_USER:
        raise SnippetLimitReached()

    snippet = Snippet(
        owner_id=user.id,
        title=data.title,
        language=data.language,
        code=data.code,
    )
    db.add(snippet)
    await db.commit()
    await db.refresh(snippet)
    return snippet


async def update_snippet(
    db: AsyncSession, user: User, snippet_id: int, data: UpdateSnippetRequest
) -> Snippet:
    snippet = await _get_owned_snippet(db, user, snippet_id)
    if data.title is not None:
        snippet.title = data.title
    if data.language is not None:
        snippet.language = data.language
    if data.code is not None:
        snippet.code = data.code
    snippet.updated_at = utcnow()
    await db.commit()
    await db.refresh(snippet)
    return snippet


async def delete_snippet(db: AsyncSession, user: User, snippet_id: int) -> None:
    snippet = await _get_owned_snippet(db, user, snippet_id)
    await db.delete(snippet)
    await db.commit()
