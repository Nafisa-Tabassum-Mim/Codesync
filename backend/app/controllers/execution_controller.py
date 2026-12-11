"""Code execution routes (Feature 12: runs go through a job queue).

    POST /api/jobs              queue a run       -> 202 + job (status "queued")
    GET  /api/jobs/{id}         current status    -> job (+ result when finished)
    POST /api/jobs/{id}/cancel  stop the run      -> job

Every route needs a logged-in user (get_current_user returns 401 otherwise),
and users only ever see their own jobs.

Feature 13a: a user may press Run 10 times a minute; hitting that limit 3 times
in 5 minutes pauses Run for 2 minutes (429 with retryAfter, see run_rate_limit).
Requests that are too big are refused by RunRequestSizeLimit before being read.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import get_queue, get_redis
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.execution import ExecuteRequest, JobResponse
from app.services import collab_service, execution_service, job_service, run_rate_limit

router = APIRouter(prefix="/api/jobs", tags=["execution"])

JobId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
QUEUE_DOWN = "The code runner queue is not available right now. Please try again later."


@router.post("", response_model=JobResponse, status_code=202)
async def submit_run(
    req: ExecuteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        # Feature 13a: count this Run first, so even bad requests are rate limited
        await run_rate_limit.check_and_count(get_redis(), user.id)
        # Feature 13f: a run from a room shows in that room's activity feed,
        # but only a room this user is really in
        room_id = None
        if req.roomSlug:
            room_id = (await collab_service.authorize(db, user, req.roomSlug)).id
        job = await job_service.submit_job(
            get_redis(),
            get_queue(),
            user_id=user.id,
            language=req.language,
            source_code=req.sourceCode,
            stdin=req.stdin,
            max_active=settings.MAX_ACTIVE_JOBS_PER_USER,
            room_id=room_id,
            file_name=req.fileName,
        )
    except (collab_service.RoomNotFound, collab_service.RoomForbidden):
        raise HTTPException(404, "Room not found")
    except execution_service.UnsupportedLanguage:
        supported = ", ".join(execution_service.RUNNERS)
        raise HTTPException(400, f"Unsupported language: {req.language!r}. Supported: {supported}")
    except run_rate_limit.RunLimited as e:
        raise HTTPException(
            429,
            {
                "message": e.message,
                "retryAfter": e.retry_after,
                "reason": "cooldown" if e.cooldown else "rate",
            },
            headers={"Retry-After": str(e.retry_after)},
        )
    except execution_service.CodeTooLarge:
        raise HTTPException(400, execution_service.CODE_TOO_LARGE_MESSAGE)
    except execution_service.InputTooLarge:
        raise HTTPException(400, f"Input is too large ({execution_service.MAX_STDIN_BYTES // 1024} KB maximum)")
    except job_service.QuotaExceeded as e:
        raise HTTPException(
            429,
            f"You already have {e.limit} programs queued or running. "
            "Wait for one to finish or cancel it.",
        )
    except RedisError:
        raise HTTPException(503, QUEUE_DOWN)
    return job.to_response()


@router.get("/{job_id}", response_model=JobResponse)
async def get_run(job_id: JobId, user: User = Depends(get_current_user)):
    try:
        job = await job_service.get_job(get_redis(), job_id, user.id)
    except job_service.JobNotFound:
        raise HTTPException(404, "Run not found")
    except RedisError:
        raise HTTPException(503, QUEUE_DOWN)
    return job.to_response()


@router.post("/{job_id}/cancel", response_model=JobResponse)
async def cancel_run(job_id: JobId, user: User = Depends(get_current_user)):
    try:
        job = await job_service.cancel_job(get_redis(), get_queue(), job_id, user.id)
    except job_service.JobNotFound:
        raise HTTPException(404, "Run not found")
    except RedisError:
        raise HTTPException(503, QUEUE_DOWN)
    return job.to_response()
