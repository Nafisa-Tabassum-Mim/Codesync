"""Execution worker (Feature 12): takes jobs off the queue and runs them.

Start it in its own terminal, next to the web server:

    cd backend
    python -m app.workers.execution_worker

Why a separate process? Running untrusted code is slow and risky. If the web
server ran it, a few users pressing Run would slow down everyone's requests.
This worker runs at most WORKER_CONCURRENCY programs at a time; extra jobs wait
in the queue with the status "queued". Every program gets its own new
container, so jobs never share files, processes or memory (isolated workers).
"""
from __future__ import annotations

import asyncio
import logging
import signal
import threading

from bullmq import Worker

from app.core.config import settings
from app.core.redis_client import close_redis, get_redis
from app.models.execution_job import JobStatus
from app.core.database import SessionLocal
from app.services import execution_service, job_service, room_events

log = logging.getLogger("codesync.worker")

CANCEL_CHECK_S = 0.25


async def _watch_for_cancel(redis, job_id: str, cancel_event: threading.Event) -> None:
    """Checks the job record until the user presses Cancel, then tells the runner."""
    while True:
        job = await job_service.load_job(redis, job_id)
        if job is None or job.cancel_requested:
            cancel_event.set()
            return
        await asyncio.sleep(CANCEL_CHECK_S)


async def process(job, token) -> None:
    """BullMQ calls this for every job. `job.data` is what submit_job() queued."""
    data = job.data
    job_id, user_id = data["jobId"], data["userId"]
    redis = get_redis()
    try:
        if not await job_service.mark_running(redis, job_id):
            record = await job_service.load_job(redis, job_id)
            if record is not None and record.status == JobStatus.RUNNING:
                # BullMQ gave us this job again because a worker crashed while
                # running it. Do not run someone's code twice; report it instead.
                await job_service.mark_failed(
                    redis,
                    job_id,
                    "The code runner restarted while your program was running. Please run it again.",
                )
            return  # otherwise it was cancelled while waiting

        log.info("job %s: running %s for user %s", job_id, data["language"], user_id)
        cancel_event = threading.Event()
        watcher = asyncio.create_task(_watch_for_cancel(redis, job_id, cancel_event))
        try:
            result = await execution_service.execute_code(
                data["language"], data["sourceCode"], data.get("stdin", ""), cancel_event
            )
        except Exception:
            log.exception("job %s: unexpected error", job_id)
            await job_service.mark_failed(redis, job_id, "Something went wrong while running the program.")
        else:
            await job_service.mark_finished(redis, job_id, result)
            log.info("job %s: %s", job_id, result["run"]["verdict"])
            await record_run(data, result)
        finally:
            watcher.cancel()
    finally:
        await job_service.release_quota(redis, user_id, job_id)


async def record_run(data: dict, result: dict) -> None:
    """Feature 13f: "Dania ran main.py · finished" in the room's activity feed."""
    if not data.get("roomId"):
        return  # not run from a room
    run = result["run"]
    await room_events.record_event_safely(
        SessionLocal,
        data["roomId"],
        data["userId"],
        room_events.RUN,
        {
            "file": data.get("fileName"),
            "language": data["language"],
            "verdict": run["verdict"],
            "message": run.get("message") or None,
        },
    )


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("preparing the Docker sandbox (first start downloads the language images)...")
    await asyncio.to_thread(execution_service.prepare_sandbox)

    worker = Worker(
        settings.EXECUTION_QUEUE,
        process,
        {"connection": settings.REDIS_URL, "concurrency": settings.WORKER_CONCURRENCY},
    )
    log.info(
        "listening on queue %r with concurrency %d (Ctrl+C to stop)",
        settings.EXECUTION_QUEUE,
        settings.WORKER_CONCURRENCY,
    )

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass  # Windows: Ctrl+C raises KeyboardInterrupt instead
    try:
        await stop.wait()
    finally:
        log.info("stopping: waiting for running jobs to finish...")
        await worker.close()
        await close_redis()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
