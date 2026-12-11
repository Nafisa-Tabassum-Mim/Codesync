from typing import Literal

from pydantic import BaseModel, Field

MAX_STDIN_CHARS = 64 * 1024


class ExecuteRequest(BaseModel):
    language: str
    sourceCode: str
    # text from the "Input (stdin)" box; the program reads it with input(), Scanner, readline
    stdin: str = Field(default="", max_length=MAX_STDIN_CHARS)
    # Feature 13f: where the run happened, for the room's activity feed (optional)
    roomSlug: str | None = Field(default=None, max_length=64)
    fileName: str | None = Field(default=None, max_length=100)


class ActiveLimits(BaseModel):
    """The limits that applied to this run (Feature 11)."""

    cpus: float
    memory_mb: int
    pids: int
    cpu_time_s: int
    wall_time_s: int
    output_bytes: int
    open_files: int
    summary: str  # e.g. "0.5 CPU · 128 MB memory · 64 processes · ..."


class RunResult(BaseModel):
    stdout: str
    stderr: str
    output: str
    code: int
    verdict: Literal[
        "ok",
        "runtime_error",
        "time_limit",
        "cpu_time_limit",
        "memory_limit",
        "process_limit",
        "output_limit",
        "cancelled",
        "system_error",
    ]
    # which limit stopped the program, or None
    limitExceeded: Literal["total_time", "cpu_time", "memory", "processes", "output"] | None
    message: str  # the text shown to the user when a limit was hit
    durationMs: int
    truncated: bool


class ExecuteResponse(BaseModel):
    language: str
    run: RunResult
    limits: ActiveLimits


class JobResult(BaseModel):
    run: RunResult
    limits: ActiveLimits


class JobResponse(BaseModel):
    """One queued run and its status (Feature 12)."""

    jobId: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    language: str
    createdAt: float
    startedAt: float | None = None
    finishedAt: float | None = None
    cancelRequested: bool = False
    result: JobResult | None = None  # set once the program has run
    error: str | None = None  # set when status is "failed"
