"""How often one user may press Run (Feature 13a: abuse protection).

- At most RUNS_PER_MINUTE runs in any 60 seconds (a sliding window, so the
  limit cannot be doubled by clicking just before and after a full minute).
- Hitting that limit STRIKES_FOR_COOLDOWN times within STRIKE_WINDOW_S
  pauses Run for COOLDOWN_S.

The counts live in Redis, next to the 2-job quota from Feature 12, so every
web server process sees the same numbers.
"""
from __future__ import annotations

import math
import time
import uuid

from redis.asyncio import Redis

RUNS_PER_MINUTE = 10
WINDOW_S = 60
STRIKES_FOR_COOLDOWN = 3
STRIKE_WINDOW_S = 5 * 60
COOLDOWN_S = 2 * 60


def runs_key(user_id: int) -> str:
    return f"codesync:runs:{user_id}"


def strikes_key(user_id: int) -> str:
    return f"codesync:run-strikes:{user_id}"


def cooldown_key(user_id: int) -> str:
    return f"codesync:run-cooldown:{user_id}"


class RunLimited(Exception):
    """Run was refused; retry_after says how many seconds to wait."""

    def __init__(self, retry_after: int, cooldown: bool):
        self.retry_after = max(1, int(retry_after))
        self.cooldown = cooldown
        super().__init__(self.message)

    @property
    def message(self) -> str:
        if self.cooldown:
            return (
                f"Run is paused for {self.retry_after} seconds because the run limit "
                f"was reached {STRIKES_FOR_COOLDOWN} times in {STRIKE_WINDOW_S // 60} minutes."
            )
        return (
            f"Too many runs, try again in {self.retry_after} seconds. "
            f"You can run code {RUNS_PER_MINUTE} times a minute."
        )


async def check_and_count(redis: Redis, user_id: int, now: float | None = None) -> None:
    """Count one Run for this user, or raise RunLimited if it is not allowed now."""
    now = time.time() if now is None else now

    # 1. a paused user is refused straight away (the value is when the pause ends)
    until = await redis.get(cooldown_key(user_id))
    if until is not None and float(until) > now:
        raise RunLimited(math.ceil(float(until) - now), cooldown=True)

    # 2. add this run first and count afterwards, in one transaction, so two
    #    clicks at the same moment cannot both slip under the limit
    key = runs_key(user_id)
    member = f"{now}:{uuid.uuid4().hex}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, "-inf", now - WINDOW_S)
        pipe.zadd(key, {member: now})
        pipe.zcard(key)
        pipe.expire(key, WINDOW_S)
        _, _, count, _ = await pipe.execute()
    if count <= RUNS_PER_MINUTE:
        return

    # 3. over the limit: this attempt does not count as a run...
    await redis.zrem(key, member)
    oldest = await redis.zrange(key, 0, 0, withscores=True)
    retry_after = math.ceil(oldest[0][1] + WINDOW_S - now) if oldest else WINDOW_S

    # ...but it is a strike, and too many strikes pause Run for a while
    skey = strikes_key(user_id)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(skey, "-inf", now - STRIKE_WINDOW_S)
        pipe.zadd(skey, {member: now})
        pipe.zcard(skey)
        pipe.expire(skey, STRIKE_WINDOW_S)
        _, _, strikes, _ = await pipe.execute()
    if strikes >= STRIKES_FOR_COOLDOWN:
        await redis.set(cooldown_key(user_id), now + COOLDOWN_S, ex=COOLDOWN_S)
        await redis.delete(skey)
        raise RunLimited(COOLDOWN_S, cooldown=True)
    raise RunLimited(retry_after, cooldown=False)
