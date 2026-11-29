"""ExecutionJob model (Feature 12): one press of "Run Code" and what happens to it.

Unlike User and Room, jobs live in Redis instead of MySQL. They only matter
for a short time, so each record deletes itself an hour after it is created.

Lifecycle (who changes the status):

    queued ──(worker picks it up)──> running ──> completed / failed / cancelled
       └──────(user cancels while waiting)─────> cancelled
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from enum import Enum

JOB_TTL_SECONDS = 60 * 60


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"  # the program ran (it may still have hit a limit)
    FAILED = "failed"  # our side failed, e.g. Docker is not running
    CANCELLED = "cancelled"

    @property
    def finished(self) -> bool:
        return self in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED)


def job_key(job_id: str) -> str:
    return f"codesync:job:{job_id}"


@dataclass
class ExecutionJob:
    id: str
    user_id: int
    language: str
    status: JobStatus = JobStatus.QUEUED
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    cancel_requested: bool = False
    result: dict | None = None  # {"run": ..., "limits": ...} once the program has run
    error: str | None = None  # message for the user when status is "failed"

    # ---- Redis stores a job as a hash of strings ------------------------------
    def to_redis(self) -> dict[str, str]:
        return {
            "id": self.id,
            "user_id": str(self.user_id),
            "language": self.language,
            "status": self.status.value,
            "created_at": str(self.created_at),
            "started_at": "" if self.started_at is None else str(self.started_at),
            "finished_at": "" if self.finished_at is None else str(self.finished_at),
            "cancel_requested": "1" if self.cancel_requested else "0",
            "result": "" if self.result is None else json.dumps(self.result),
            "error": self.error or "",
        }

    @classmethod
    def from_redis(cls, data: dict[str, str]) -> ExecutionJob:
        def number(value: str | None) -> float | None:
            return float(value) if value else None

        return cls(
            id=data["id"],
            user_id=int(data["user_id"]),
            language=data["language"],
            status=JobStatus(data["status"]),
            created_at=float(data["created_at"]),
            started_at=number(data.get("started_at")),
            finished_at=number(data.get("finished_at")),
            cancel_requested=data.get("cancel_requested") == "1",
            result=json.loads(data["result"]) if data.get("result") else None,
            error=data.get("error") or None,
        )

    # ---- what the browser receives -------------------------------------------
    def to_response(self) -> dict:
        return {
            "jobId": self.id,
            "status": self.status.value,
            "language": self.language,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "cancelRequested": self.cancel_requested,
            "result": self.result,
            "error": self.error,
        }
