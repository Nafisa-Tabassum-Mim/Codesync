"""Shared Redis connection and BullMQ queue (Feature 12).

Both are created the first time they are needed, so importing this module
does not require Redis to be running.
"""
import redis.asyncio as redis
from bullmq import Queue

from app.core.config import settings

_redis: redis.Redis | None = None
_queue: Queue | None = None


def get_redis() -> redis.Redis:
    """Plain Redis client, used for job records and per-user quotas."""
    global _redis
    if _redis is None:
        _redis = redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
    return _redis


def get_queue() -> Queue:
    """The BullMQ queue that hands "run this code" jobs to the worker."""
    global _queue
    if _queue is None:
        _queue = Queue(settings.EXECUTION_QUEUE, {"connection": settings.REDIS_URL})
    return _queue


async def close_redis() -> None:
    global _redis, _queue
    if _queue is not None:
        await _queue.close()
        _queue = None
    if _redis is not None:
        await _redis.aclose()
        _redis = None
