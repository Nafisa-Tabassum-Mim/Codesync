"""Explain this error (Feature 26).

    POST /api/rooms/{slug}/explain   {language, code, output} -> {explanation, model, remaining}

Only people in the room may ask (anyone else gets 404, the same answer as a
room that does not exist). Limits answer 429 with retryAfter, like Run (13a).
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.ai import ExplainRequest, ExplainResponse
from app.services import ai_explain_service as ai
from app.services import collab_service

router = APIRouter(prefix="/api/rooms", tags=["ai"])


@router.post("/{slug}/explain", response_model=ExplainResponse)
async def explain_error(
    slug: str,
    req: ExplainRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        room = await collab_service.authorize(db, user, slug)
    except (collab_service.RoomNotFound, collab_service.RoomForbidden):
        raise HTTPException(404, "Room not found")

    try:
        return await ai.explain(db, user, room, req.language, req.code, req.output)
    except ai.AiNotConfigured:
        raise HTTPException(503, {"message": ai.NOT_CONFIGURED, "reason": "not_configured"})
    except ai.AiCodeTooLong:
        raise HTTPException(400, ai.CODE_TOO_LONG)
    except ai.AiLimited as e:
        raise HTTPException(
            429,
            {
                "message": e.message,
                "retryAfter": e.retry_after,
                "reason": "ai_daily" if e.daily else "ai_rate",
            },
            headers={"Retry-After": str(e.retry_after)},
        )
    except ai.AiUnavailable as e:
        raise HTTPException(503, {"message": e.message, "reason": "unavailable"})
