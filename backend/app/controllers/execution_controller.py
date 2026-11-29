"""Code execution routes (Feature 12: runs go through a job queue).

    POST /api/jobs              queue a run       -> 202 + job (status "queued")
    GET  /api/jobs/{id}         current status    -> job (+ result when finished)
    POST /api/jobs/{id}/cancel  stop the run      -> job

Every route needs a logged-in user (get_current_user returns 401 otherwise),
and users only ever see their own jobs.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis_client import get_queue, get_redis
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.execution import ExecuteRequest, JobResponse
from app.services import execution_service, job_service

router = APIRouter(prefix="/api/jobs", tags=["execution"])

JobId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
QUEUE_DOWN = "The code runner queue is not available right now. Please try again later."


@router.post("", response_model=JobResponse, status_code=202)
async def submit_run(req: ExecuteRequest, user: User = Depends(get_current_user)):
    try:
        job = await job_service.submit_job(
            get_redis(),
            get_queue(),
            user_id=user.id,
            language=req.language,
            source_code=req.sourceCode,
            stdin=req.stdin,
            max_active=settings.MAX_ACTIVE_JOBS_PER_USER,
        )
    except execution_service.UnsupportedLanguage:
        supported = ", ".join(execution_service.RUNNERS)
        raise HTTPException(400, f"Unsupported language: {req.language!r}. Supported: {supported}")
    except execution_service.CodeTooLarge:
        raise HTTPException(400, "Source code too large")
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
