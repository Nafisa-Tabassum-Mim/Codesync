from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.snippet import (
    CreateSnippetRequest,
    SnippetResponse,
    UpdateSnippetRequest,
)
from app.services import snippet_service

router = APIRouter(prefix="/api/snippets", tags=["snippets"])


@router.get("", response_model=list[SnippetResponse])
async def list_snippets(
    q: str | None = None,
    language: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await snippet_service.list_snippets(db, user, q=q, language=language)


@router.post("", response_model=SnippetResponse, status_code=201)
async def create_snippet(
    data: CreateSnippetRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await snippet_service.create_snippet(db, user, data)
    except snippet_service.SnippetLimitReached:
        raise HTTPException(
            409,
            f"You can save at most {snippet_service.MAX_SNIPPETS_PER_USER} snippets. "
            "Delete one to save another.",
        )


@router.patch("/{snippet_id}", response_model=SnippetResponse)
async def update_snippet(
    snippet_id: int,
    data: UpdateSnippetRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await snippet_service.update_snippet(db, user, snippet_id, data)
    except snippet_service.SnippetNotFound:
        raise HTTPException(404, "Snippet not found")


@router.delete("/{snippet_id}", status_code=204)
async def delete_snippet(
    snippet_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await snippet_service.delete_snippet(db, user, snippet_id)
    except snippet_service.SnippetNotFound:
        raise HTTPException(404, "Snippet not found")
    return Response(status_code=204)
