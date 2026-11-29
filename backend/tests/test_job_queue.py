"""Feature 12: job records, per-user quota, cancelling and the worker.

Redis is replaced by fakeredis (an in-memory Redis) and the BullMQ queue by
FakeQueue, and Docker by a fake execute_code(), so these tests need none of them.
"""
import asyncio

import fakeredis
import pytest

from app.models.execution_job import JobStatus, job_key
from app.services import execution_service, job_service
from app.services.resource_limits import DEFAULT_LIMITS
from app.workers import execution_worker


class FakeQueue:
    """Stands in for the BullMQ queue and remembers what happened to it."""

    def __init__(self):
        self.added = []
        self.removed = []

    async def add(self, name, data, opts):
        self.added.append((name, data, opts))

    async def remove(self, job_id):
        self.removed.append(job_id)


class FakeBullJob:
    def __init__(self, data):
        self.data = data


def new_redis():
    return fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer(), decode_responses=True)


async def submit(redis, queue, user_id=1, max_active=2, **request):
    request.setdefault("language", "python")
    request.setdefault("source_code", "print(input())")
    request.setdefault("stdin", "hello")
    return await job_service.submit_job(
        redis, queue, user_id=user_id, max_active=max_active, **request
    )


def result(verdict="ok", output="hello\n", message=""):
    """The shape execute_code() returns."""
    return {
        "language": "python",
        "run": {
            "stdout": output, "stderr": "", "output": output, "code": 0,
            "verdict": verdict, "limitExceeded": None, "message": message,
            "durationMs": 5, "truncated": False,
        },
        "limits": DEFAULT_LIMITS.to_dict(),
    }


def use_fakes(monkeypatch, redis, fake_execute):
    monkeypatch.setattr(execution_worker, "get_redis", lambda: redis)
    monkeypatch.setattr(execution_service, "execute_code", fake_execute)


async def run_worker_on(queue):
    """Give the most recently queued job to the real worker function."""
    _, data, _ = queue.added[-1]
    await execution_worker.process(FakeBullJob(data), token="test")


# ---- submitting -----------------------------------------------------------------


def test_submit_saves_a_queued_job_and_queues_the_code():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue)

        saved = await job_service.load_job(redis, job.id)
        assert saved.status == JobStatus.QUEUED and saved.user_id == 1
        assert await redis.ttl(job_key(job.id)) > 0  # the record cleans itself up

        _, data, opts = queue.added[0]
        assert data == {
            "jobId": job.id, "userId": 1, "language": "python",
            "sourceCode": "print(input())", "stdin": "hello",
        }
        assert opts["jobId"] == job.id and opts["attempts"] == 1

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "request_fields, error",
    [
        ({"language": "cobol"}, execution_service.UnsupportedLanguage),
        ({"source_code": "x" * (execution_service.MAX_CODE + 1)}, execution_service.CodeTooLarge),
        ({"stdin": "x" * (execution_service.MAX_STDIN_BYTES + 1)}, execution_service.InputTooLarge),
    ],
)
def test_bad_requests_are_rejected_before_anything_is_queued(request_fields, error):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        with pytest.raises(error):
            await submit(redis, queue, **request_fields)
        assert queue.added == []
        assert await job_service.active_job_count(redis, 1) == 0

    asyncio.run(scenario())


# ---- per-user quota ---------------------------------------------------------------


def test_quota_blocks_a_third_job_until_one_finishes(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(*args):
            return result()

        use_fakes(monkeypatch, redis, fake_execute)
        await submit(redis, queue)
        await submit(redis, queue)
        with pytest.raises(job_service.QuotaExceeded):
            await submit(redis, queue)
        assert len(queue.added) == 2  # the rejected job never reached the queue

        await run_worker_on(queue)  # one job finishes and frees a slot
        await submit(redis, queue)
        assert len(queue.added) == 3

    asyncio.run(scenario())


def test_quota_is_counted_per_user():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        await submit(redis, queue, user_id=1, max_active=1)
        await submit(redis, queue, user_id=2, max_active=1)  # another user is not blocked
        with pytest.raises(job_service.QuotaExceeded):
            await submit(redis, queue, user_id=1, max_active=1)

    asyncio.run(scenario())


# ---- reading and cancelling ---------------------------------------------------------


def test_other_users_cannot_see_or_cancel_a_job():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue, user_id=1)
        with pytest.raises(job_service.JobNotFound):
            await job_service.get_job(redis, job.id, user_id=2)
        with pytest.raises(job_service.JobNotFound):
            await job_service.cancel_job(redis, queue, job.id, user_id=2)
        assert (await job_service.load_job(redis, job.id)).status == JobStatus.QUEUED

    asyncio.run(scenario())


def test_cancel_while_queued_removes_it_and_frees_the_quota():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue)
        cancelled = await job_service.cancel_job(redis, queue, job.id, user_id=1)

        assert cancelled.status == JobStatus.CANCELLED
        assert queue.removed == [job.id]
        assert await job_service.active_job_count(redis, 1) == 0

    asyncio.run(scenario())


def test_cancel_while_running_asks_the_worker_to_stop():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue)
        assert await job_service.mark_running(redis, job.id)

        after = await job_service.cancel_job(redis, queue, job.id, user_id=1)
        assert after.status == JobStatus.RUNNING  # the worker has to kill it first
        assert after.cancel_requested

    asyncio.run(scenario())


def test_cancel_after_the_job_finished_changes_nothing():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue)
        await job_service.mark_running(redis, job.id)
        await job_service.mark_finished(redis, job.id, result())

        after = await job_service.cancel_job(redis, queue, job.id, user_id=1)
        assert after.status == JobStatus.COMPLETED
        assert not after.cancel_requested

    asyncio.run(scenario())


def test_a_job_can_only_be_started_once():
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        job = await submit(redis, queue)
        assert await job_service.mark_running(redis, job.id) is True
        assert await job_service.mark_running(redis, job.id) is False

    asyncio.run(scenario())


# ---- the worker -------------------------------------------------------------------------


def test_worker_runs_the_job_with_stdin_and_saves_the_result(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()
        calls = []

        async def fake_execute(language, code, stdin, cancel_event):
            calls.append((language, code, stdin))
            return result(output="hello\n")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        await run_worker_on(queue)

        assert calls == [("python", "print(input())", "hello")]
        done = await job_service.load_job(redis, job.id)
        assert done.status == JobStatus.COMPLETED
        assert done.result["run"]["output"] == "hello\n"
        assert done.result["limits"]["memory_mb"] == 128
        assert done.started_at and done.finished_at
        assert await job_service.active_job_count(redis, 1) == 0

    asyncio.run(scenario())


def test_a_limit_hit_is_a_completed_job_with_the_limit_message(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(*args):
            return result(verdict="memory_limit", output="", message="Memory limit exceeded: more than 128 MB.")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        await run_worker_on(queue)
        done = await job_service.load_job(redis, job.id)
        assert done.status == JobStatus.COMPLETED
        assert done.result["run"]["message"] == "Memory limit exceeded: more than 128 MB."

    asyncio.run(scenario())


def test_worker_skips_a_job_cancelled_while_waiting(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(*args):
            raise AssertionError("a cancelled job must not run")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        await job_service.cancel_job(redis, queue, job.id, user_id=1)
        await run_worker_on(queue)  # e.g. it was already taken off the queue
        assert (await job_service.load_job(redis, job.id)).status == JobStatus.CANCELLED

    asyncio.run(scenario())


def test_cancel_reaches_a_running_program(monkeypatch):
    """The user presses Cancel while the program runs: the worker must stop it."""

    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(language, code, stdin, cancel_event):
            # behaves like a program that runs until it is cancelled
            stopped = await asyncio.to_thread(cancel_event.wait, 5)
            assert stopped, "the worker never passed on the cancel"
            return result(verdict="cancelled", output="", message="The run was cancelled.")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        worker_task = asyncio.create_task(run_worker_on(queue))
        while (await job_service.load_job(redis, job.id)).status != JobStatus.RUNNING:
            await asyncio.sleep(0.05)

        await job_service.cancel_job(redis, queue, job.id, user_id=1)
        await asyncio.wait_for(worker_task, timeout=5)

        done = await job_service.load_job(redis, job.id)
        assert done.status == JobStatus.CANCELLED
        assert await job_service.active_job_count(redis, 1) == 0

    asyncio.run(scenario())


def test_docker_problem_marks_the_job_failed(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(*args):
            return result(verdict="system_error", output="", message="The code runner is not working: Docker is not installed or not on PATH.")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        await run_worker_on(queue)
        done = await job_service.load_job(redis, job.id)
        assert done.status == JobStatus.FAILED
        assert "Docker is not installed" in done.error
        assert await job_service.active_job_count(redis, 1) == 0

    asyncio.run(scenario())


def test_job_given_out_twice_after_a_worker_crash_is_not_run_again(monkeypatch):
    async def scenario():
        redis, queue = new_redis(), FakeQueue()

        async def fake_execute(*args):
            raise AssertionError("must not run twice")

        use_fakes(monkeypatch, redis, fake_execute)
        job = await submit(redis, queue)
        await job_service.mark_running(redis, job.id)  # the first worker died here
        await run_worker_on(queue)
        done = await job_service.load_job(redis, job.id)
        assert done.status == JobStatus.FAILED
        assert "restarted" in done.error

    asyncio.run(scenario())
