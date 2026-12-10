"""Feature 12: the job queue behind "Run Code".

The web server never runs code itself:

  1. submit_job() checks the request and the user's quota, saves a job record
     in Redis (status "queued") and adds the job to the BullMQ queue.
  2. The worker process (app/workers/execution_worker.py) takes the job off the
     queue, marks it "running", runs it in Docker and saves the result.
  3. The browser asks get_job() for the status every half second until the
     status is final. cancel_job() stops a job that is waiting or running.

The web server and the worker can change the same record at the same moment
(for example: the user cancels just as the worker starts the job). Every
status change therefore goes through _transition(), which only writes if the
status is still what we expect.
"""
from __future__ import annotations

import json
import time
import uuid

from redis.asyncio import Redis
from redis.exceptions import WatchError

from app.models.execution_job import JOB_TTL_SECONDS, ExecutionJob, JobStatus, job_key
from app.services import execution_service

# a quota entry older than this is ignored, so a crashed worker cannot block a user forever
QUOTA_ENTRY_MAX_AGE_S = 120


class QuotaExceeded(Exception):
    def __init__(self, limit: int):
        super().__init__(limit)
        self.limit = limit


class JobNotFound(Exception):
    pass


# ---- per-user quota -------------------------------------------------------------
# One sorted set per user: member = job id, score = when it was submitted.


def _quota_key(user_id: int) -> str:
    return f"codesync:user:{user_id}:active_jobs"


async def _reserve_quota(redis: Redis, user_id: int, job_id: str, max_active: int) -> None:
    key = _quota_key(user_id)
    now = time.time()
    # MULTI/EXEC: the four commands run together, nothing can run in between
    async with redis.pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, "-inf", now - QUOTA_ENTRY_MAX_AGE_S)
        pipe.zadd(key, {job_id: now})
        pipe.zcard(key)
        pipe.expire(key, QUOTA_ENTRY_MAX_AGE_S)
        _, _, active, _ = await pipe.execute()
    if active > max_active:
        await redis.zrem(key, job_id)  # give the slot back
        raise QuotaExceeded(max_active)


async def release_quota(redis: Redis, user_id: int, job_id: str) -> None:
    await redis.zrem(_quota_key(user_id), job_id)


async def active_job_count(redis: Redis, user_id: int) -> int:
    return await redis.zcard(_quota_key(user_id))


# ---- job records -------------------------------------------------------------------


async def save_job(redis: Redis, job: ExecutionJob) -> None:
    key = job_key(job.id)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.hset(key, mapping=job.to_redis())
        pipe.expire(key, JOB_TTL_SECONDS)
        await pipe.execute()


async def load_job(redis: Redis, job_id: str) -> ExecutionJob | None:
    data = await redis.hgetall(job_key(job_id))
    return ExecutionJob.from_redis(data) if data else None


async def _transition(
    redis: Redis, job_id: str, expected: set[JobStatus], changes: dict[str, str]
) -> bool:
    """Write `changes` only if the job's status is still one of `expected`.

    WATCH makes Redis cancel our write (WatchError) if anyone changes the record
    between our read and our write. Then we read it again and decide again.
    """
    key = job_key(job_id)
    allowed = {status.value for status in expected}
    async with redis.pipeline(transaction=True) as pipe:
        while True:
            try:
                await pipe.watch(key)
                if await pipe.hget(key, "status") not in allowed:
                    await pipe.unwatch()
                    return False
                pipe.multi()
                pipe.hset(key, mapping=changes)
                await pipe.execute()
                return True
            except WatchError:
                continue


# ---- used by the controller ------------------------------------------------------------


def validate_request(language: str, source_code: str, stdin: str) -> None:
    """Raises execution_service.UnsupportedLanguage / CodeTooLarge / InputTooLarge."""
    if language not in execution_service.RUNNERS:
        raise execution_service.UnsupportedLanguage(language)
    if len(source_code) > execution_service.MAX_CODE:
        raise execution_service.CodeTooLarge()
    if len(stdin.encode()) > execution_service.MAX_STDIN_BYTES:
        raise execution_service.InputTooLarge()


async def submit_job(
    redis: Redis,
    queue,
    *,
    user_id: int,
    language: str,
    source_code: str,
    stdin: str,
    max_active: int,
    room_id: int | None = None,
    file_name: str | None = None,
) -> ExecutionJob:
    validate_request(language, source_code, stdin)
    job = ExecutionJob(id=uuid.uuid4().hex, user_id=user_id, language=language)
    await _reserve_quota(redis, user_id, job.id, max_active)
    try:
        await save_job(redis, job)
        await queue.add(
            "run",
            {
                "jobId": job.id,
                "userId": user_id,
                "language": language,
                "sourceCode": source_code,
                "stdin": stdin,
                # Feature 13f: a run from a room goes into its activity feed
                **({"roomId": room_id, "fileName": file_name} if room_id else {}),
            },
            {
                "jobId": job.id,
                "attempts": 1,  # never run someone's code twice by accident
                "removeOnComplete": True,  # the code is not kept in Redis afterwards
                "removeOnFail": True,
            },
        )
    except Exception:
        await release_quota(redis, user_id, job.id)
        await redis.delete(job_key(job.id))
        raise
    return job


async def get_job(redis: Redis, job_id: str, user_id: int) -> ExecutionJob:
    job = await load_job(redis, job_id)
    # someone else's job looks exactly like a missing one
    if job is None or job.user_id != user_id:
        raise JobNotFound()
    return job


async def cancel_job(redis: Redis, queue, job_id: str, user_id: int) -> ExecutionJob:
    job = await get_job(redis, job_id, user_id)
    if job.status.finished:
        return job  # too late, nothing to cancel

    # still waiting in the queue: cancel it right here
    cancelled_now = await _transition(
        redis,
        job_id,
        {JobStatus.QUEUED},
        {"status": JobStatus.CANCELLED.value, "finished_at": str(time.time())},
    )
    if cancelled_now:
        try:
            await queue.remove(job_id)
        except Exception:
            pass  # already picked up; the worker skips cancelled jobs anyway
        await release_quota(redis, user_id, job_id)
    else:
        # already running: ask the worker to kill the container
        await _transition(redis, job_id, {JobStatus.RUNNING}, {"cancel_requested": "1"})
    return await get_job(redis, job_id, user_id)


# ---- used by the worker ----------------------------------------------------------------


async def mark_running(redis: Redis, job_id: str) -> bool:
    """queued -> running. False if the job was cancelled (or is gone)."""
    return await _transition(
        redis,
        job_id,
        {JobStatus.QUEUED},
        {"status": JobStatus.RUNNING.value, "started_at": str(time.time())},
    )


async def mark_finished(redis: Redis, job_id: str, result: dict) -> None:
    """Save execute_code()'s result ({"run": ..., "limits": ...})."""
    verdict = result["run"]["verdict"]
    if verdict == "system_error":  # Docker problem: our fault, not the program's
        await mark_failed(redis, job_id, result["run"]["message"])
        return
    status = JobStatus.CANCELLED if verdict == "cancelled" else JobStatus.COMPLETED
    await _finish(redis, job_id, {"status": status.value, "result": json.dumps(result)})


async def mark_failed(redis: Redis, job_id: str, error: str) -> None:
    await _finish(redis, job_id, {"status": JobStatus.FAILED.value, "error": error})


async def _finish(redis: Redis, job_id: str, changes: dict[str, str]) -> None:
    changes = {**changes, "finished_at": str(time.time())}
    await _transition(redis, job_id, {JobStatus.QUEUED, JobStatus.RUNNING}, changes)
