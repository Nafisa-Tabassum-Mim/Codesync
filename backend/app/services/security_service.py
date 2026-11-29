"""Feature 13a: Security and Abuse Protection for CodeSync code execution.

Provides four independent protection layers:
1. Oversized code submission & request payload rejection.
2. Per-user and per-IP sliding-window execution rate limiting + concurrency guard.
3. Shell injection prevention (strict language/filename allowlists, shell=False argv
   construction, and dangerous shell/container-escape payload scanning).
4. Output protection (ANSI/control sanitization, incremental byte & line capping) and
   immediate over-limit / timeout process + Docker container termination.
"""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import logging
import math
import re
import subprocess
import threading
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

# ---- 1. Size Limits ----
MAX_CODE_CHARS = 50_000
MAX_CODE_BYTES = 50_000
MAX_LINE_COUNT = 5_000
MAX_STDIN_BYTES = 16_384
MAX_REQUEST_BODY_BYTES = 100_000

# ---- 2. Rate Limits ----
MAX_RUNS_PER_MINUTE = 10
MAX_RUNS_PER_HOUR = 100
MIN_RUN_INTERVAL_SECONDS = 1.5
MAX_CONCURRENT_RUNS_PER_USER = 2

# ---- 3. Execution & Output Limits ----
DEFAULT_TIMEOUT_S = 5
DEFAULT_MEMORY = "128m"
DEFAULT_CPUS = "0.5"
MAX_PIDS_LIMIT = "64"
MAX_OUTPUT_BYTES = 65_536
MAX_OUTPUT_LINES = 2_000
STREAM_CHUNK_BYTES = 4_096

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SAFE_CONTAINER_NAME_RE = re.compile(r"^sandbox-[a-f0-9-]{8,64}$")
SHELL_META_RE = re.compile(r"[;|&$`><()\{\}!\n\r\x00\\]")
ANSI_ESCAPE_RE = re.compile(
    r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]|\][^\x07\x1B]*(?:\x07|\x1B\\))"
)

ALLOWED_RUNNERS: dict[str, dict] = {
    "python": {
        "image": "python:3.12-alpine",
        "cmd": ["python", "-I", "-"],
        "timeout": 5,
    },
    "javascript": {
        "image": "node:20-alpine",
        "cmd": ["node", "-"],
        "timeout": 5,
    },
    "typescript": {
        "image": "node:24-alpine",
        "cmd": [
            "sh",
            "-c",
            "cat > /tmp/main.ts && node --disable-warning=ExperimentalWarning /tmp/main.ts",
        ],
        "timeout": 8,
    },
    "java": {
        "image": "eclipse-temurin:21-jdk-alpine",
        "cmd": [
            "sh",
            "-c",
            "cat > /tmp/Main.java && java -Xmx256m /tmp/Main.java",
        ],
        "memory": "512m",
        "cpus": "1",
        "timeout": 15,
    },
}

# Patterns that represent direct shell-escape, reverse shells, fork bombs, or
# container/host escape attempts rather than normal algorithmic code.
DANGEROUS_CODE_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "NULL_BYTE",
        re.compile(r"\x00"),
        "Null bytes are not allowed in submitted source code.",
    ),
    (
        "FORK_BOMB",
        re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"),
        "Fork-bomb pattern detected and rejected.",
    ),
    (
        "REVERSE_SHELL",
        re.compile(
            r"(/dev/(tcp|udp)/|\b(nc|ncat|netcat)\b[^\n]{0,80}\s+-e\b|\bmkfifo\b)",
            re.IGNORECASE,
        ),
        "Reverse-shell or named-pipe network pattern detected.",
    ),
    (
        "REMOTE_PIPE_EXEC",
        re.compile(
            r"\b(curl|wget)\b[^\n]{0,120}\|\s*(sh|bash|zsh|dash|python|node)\b",
            re.IGNORECASE,
        ),
        "Piping remote content directly into a shell or interpreter is blocked.",
    ),
    (
        "CONTAINER_ESCAPE",
        re.compile(
            r"(docker\.sock|/var/run/docker|/proc/self/(exe|mem|root)|\bnsenter\b|\bchroot\b|\bmodprobe\b)",
            re.IGNORECASE,
        ),
        "Container or host privilege-escalation pattern detected.",
    ),
    (
        "SHELL_SUBPROCESS_CHAIN",
        re.compile(
            r"(subprocess\.(run|Popen|call|check_output)\s*\([^\)]*shell\s*=\s*True|"
            r"os\.(system|popen)\s*\([^\)]*[;&|`$]|"
            r"child_process\.(exec|execSync)\s*\([^\)]*[;&|`$]|"
            r"Runtime\.getRuntime\(\)\.exec\s*\([^\)]*(/bin/sh|/bin/bash|cmd\.exe))",
            re.IGNORECASE | re.DOTALL,
        ),
        "Shell-invoking execution with command-chaining or shell-escape metacharacters is blocked.",
    ),
]


class SecurityProtectionError(Exception):
    """Base error for security & abuse protection failures."""


class CodeSubmissionTooLargeError(SecurityProtectionError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "CODE_TOO_LARGE",
        submitted_chars: int = 0,
        max_chars: int = MAX_CODE_CHARS,
        submitted_bytes: int = 0,
        max_bytes: int = MAX_CODE_BYTES,
    ):
        super().__init__(message)
        self.code = code
        self.submitted_chars = submitted_chars
        self.max_chars = max_chars
        self.submitted_bytes = submitted_bytes
        self.max_bytes = max_bytes


class EmptySubmissionError(SecurityProtectionError):
    pass


class UnsupportedLanguageError(SecurityProtectionError):
    pass


class ShellInjectionDetectedError(SecurityProtectionError):
    def __init__(self, message: str, *, pattern_code: str = "SHELL_INJECTION"):
        super().__init__(message)
        self.pattern_code = pattern_code


class RateLimitExceededError(SecurityProtectionError):
    def __init__(
        self,
        message: str,
        *,
        retry_after: int,
        status: dict,
    ):
        super().__init__(message)
        self.retry_after = max(1, int(retry_after))
        self.status = status


class ConcurrencyLimitExceededError(SecurityProtectionError):
    pass


@dataclass
class SubmissionMetrics:
    code_chars: int
    code_bytes: int
    line_count: int
    stdin_bytes: int


def validate_code_submission(
    source_code: str,
    stdin: str = "",
    *,
    max_chars: int = MAX_CODE_CHARS,
    max_bytes: int = MAX_CODE_BYTES,
    max_lines: int = MAX_LINE_COUNT,
    max_stdin_bytes: int = MAX_STDIN_BYTES,
) -> SubmissionMetrics:
    """Validate submission size in characters, UTF-8 bytes, and line count."""
    if not isinstance(source_code, str) or not source_code.strip():
        raise EmptySubmissionError("Source code cannot be empty.")

    if "\x00" in source_code or "\x00" in stdin:
        raise ShellInjectionDetectedError(
            "Null bytes are not permitted in code or stdin.",
            pattern_code="NULL_BYTE",
        )

    code_chars = len(source_code)
    code_bytes = len(source_code.encode("utf-8", errors="replace"))
    line_count = source_code.count("\n") + 1
    stdin_bytes = len(stdin.encode("utf-8", errors="replace"))

    if code_chars > max_chars:
        raise CodeSubmissionTooLargeError(
            f"Source code exceeds maximum length ({code_chars:,} > {max_chars:,} characters).",
            code="CODE_CHAR_LIMIT_EXCEEDED",
            submitted_chars=code_chars,
            max_chars=max_chars,
            submitted_bytes=code_bytes,
            max_bytes=max_bytes,
        )

    if code_bytes > max_bytes:
        raise CodeSubmissionTooLargeError(
            f"Source code exceeds maximum payload size ({code_bytes:,} > {max_bytes:,} bytes).",
            code="CODE_BYTE_LIMIT_EXCEEDED",
            submitted_chars=code_chars,
            max_chars=max_chars,
            submitted_bytes=code_bytes,
            max_bytes=max_bytes,
        )

    if line_count > max_lines:
        raise CodeSubmissionTooLargeError(
            f"Source code exceeds maximum line limit ({line_count:,} > {max_lines:,} lines).",
            code="CODE_LINE_LIMIT_EXCEEDED",
            submitted_chars=code_chars,
            max_chars=max_chars,
            submitted_bytes=code_bytes,
            max_bytes=max_bytes,
        )

    if stdin_bytes > max_stdin_bytes:
        raise CodeSubmissionTooLargeError(
            f"Standard input exceeds maximum size ({stdin_bytes:,} > {max_stdin_bytes:,} bytes).",
            code="STDIN_BYTE_LIMIT_EXCEEDED",
            submitted_chars=code_chars,
            max_chars=max_chars,
            submitted_bytes=stdin_bytes,
            max_bytes=max_stdin_bytes,
        )

    return SubmissionMetrics(
        code_chars=code_chars,
        code_bytes=code_bytes,
        line_count=line_count,
        stdin_bytes=stdin_bytes,
    )


def validate_execution_language(language: str) -> dict:
    """Strictly validate execution language against static allowlist."""
    if not isinstance(language, str):
        raise UnsupportedLanguageError("Language must be a string.")
    normalized = language.strip().lower()
    if SHELL_META_RE.search(normalized) or normalized not in ALLOWED_RUNNERS:
        supported = ", ".join(ALLOWED_RUNNERS)
        raise UnsupportedLanguageError(
            f"Unsupported or unsafe language {language!r}. Supported: {supported}"
        )
    return ALLOWED_RUNNERS[normalized]


def sanitize_filename(filename: str | None) -> str | None:
    """Reject path traversal and shell metacharacters in optional filenames."""
    if filename is None or filename == "":
        return None
    cleaned = filename.strip()
    if (
        ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or SHELL_META_RE.search(cleaned)
        or not SAFE_FILENAME_RE.fullmatch(cleaned)
    ):
        raise ShellInjectionDetectedError(
            f"Unsafe filename {filename!r}: path traversal and shell metacharacters are blocked.",
            pattern_code="UNSAFE_FILENAME",
        )
    return cleaned


def scan_shell_injection(source_code: str, language: str) -> list[dict]:
    """Scan code for shell-injection, container-escape, and fork-bomb payloads.

    Returns a list of finding dicts; raises ShellInjectionDetectedError on the
    first blocking match.
    """
    findings: list[dict] = []
    for code, pattern, message in DANGEROUS_CODE_PATTERNS:
        if pattern.search(source_code):
            findings.append(
                {
                    "code": code,
                    "message": message,
                    "severity": "error",
                    "pattern": code,
                }
            )
            raise ShellInjectionDetectedError(message, pattern_code=code)

    # Extra safeguard: shell-script-style invocation in polyglot strings
    if language in ("python", "javascript", "typescript", "java"):
        if re.search(r"\$\([^)]*(rm\s+-rf|chmod|chown|mkfs|dd\s+if=)", source_code, re.IGNORECASE):
            raise ShellInjectionDetectedError(
                "Destructive shell command substitution pattern detected.",
                pattern_code="DESTRUCTIVE_SUBSHELL",
            )
    return findings


def build_safe_docker_args(language: str, container_name: str) -> list[str]:
    """Construct static Docker argv without any user-interpolated shell strings."""
    runner = validate_execution_language(language)
    if not SAFE_CONTAINER_NAME_RE.fullmatch(container_name):
        raise ShellInjectionDetectedError(
            "Invalid sandbox container identifier.",
            pattern_code="UNSAFE_CONTAINER_NAME",
        )

    memory = runner.get("memory", DEFAULT_MEMORY)
    cpus = runner.get("cpus", DEFAULT_CPUS)

    return [
        "docker",
        "run",
        "--rm",
        "-i",
        "--name",
        container_name,
        "--network",
        "none",
        "--memory",
        memory,
        "--memory-swap",
        memory,
        "--cpus",
        cpus,
        "--pids-limit",
        MAX_PIDS_LIMIT,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,exec,size=64m",
        "-e",
        "HOME=/tmp",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        runner["image"],
        *runner["cmd"],
    ]


@dataclass
class _Bucket:
    timestamps: deque[float] = field(default_factory=deque)
    active: int = 0


class SlidingWindowRateLimiter:
    """In-memory async-safe sliding-window rate limiter + concurrency tracker."""

    def __init__(
        self,
        *,
        max_per_minute: int = MAX_RUNS_PER_MINUTE,
        max_per_hour: int = MAX_RUNS_PER_HOUR,
        min_interval_seconds: float = MIN_RUN_INTERVAL_SECONDS,
        max_concurrent: int = MAX_CONCURRENT_RUNS_PER_USER,
        clock=time.monotonic,
    ):
        self.max_per_minute = max_per_minute
        self.max_per_hour = max_per_hour
        self.min_interval_seconds = min_interval_seconds
        self.max_concurrent = max_concurrent
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._lock = asyncio.Lock()

    def _prune(self, bucket: _Bucket, now: float) -> None:
        cutoff_hour = now - 3600.0
        while bucket.timestamps and bucket.timestamps[0] <= cutoff_hour:
            bucket.timestamps.popleft()

    def _status_for_bucket(self, bucket: _Bucket, now: float) -> dict:
        self._prune(bucket, now)
        cutoff_min = now - 60.0
        minute_hits = [ts for ts in bucket.timestamps if ts > cutoff_min]
        hour_count = len(bucket.timestamps)
        min_count = len(minute_hits)

        reset_seconds = 0
        if minute_hits:
            reset_seconds = max(1, math.ceil(60.0 - (now - minute_hits[0])))

        cooldown_remaining = 0.0
        if bucket.timestamps:
            elapsed = now - bucket.timestamps[-1]
            if elapsed < self.min_interval_seconds:
                cooldown_remaining = round(self.min_interval_seconds - elapsed, 2)

        return {
            "limit_per_minute": self.max_per_minute,
            "limit_per_hour": self.max_per_hour,
            "remaining_minute": max(0, self.max_per_minute - min_count),
            "remaining_hour": max(0, self.max_per_hour - hour_count),
            "reset_seconds": reset_seconds,
            "cooldown_seconds": cooldown_remaining,
            "active_executions": bucket.active,
            "max_concurrent": self.max_concurrent,
        }

    async def get_status(self, key: str) -> dict:
        async with self._lock:
            now = self._clock()
            bucket = self._buckets.setdefault(key, _Bucket())
            return self._status_for_bucket(bucket, now)

    async def check_and_consume(self, key: str) -> dict:
        async with self._lock:
            now = self._clock()
            bucket = self._buckets.setdefault(key, _Bucket())
            status = self._status_for_bucket(bucket, now)

            if bucket.active >= self.max_concurrent:
                raise ConcurrencyLimitExceededError(
                    f"Too many concurrent executions ({bucket.active}/{self.max_concurrent}). "
                    "Wait for an active run to finish."
                )

            if status["cooldown_seconds"] > 0:
                raise RateLimitExceededError(
                    f"Please wait {status['cooldown_seconds']}s before running code again.",
                    retry_after=math.ceil(status["cooldown_seconds"]),
                    status=status,
                )

            if status["remaining_minute"] <= 0:
                raise RateLimitExceededError(
                    f"Rate limit exceeded: max {self.max_per_minute} executions per minute.",
                    retry_after=max(1, status["reset_seconds"]),
                    status=status,
                )

            if status["remaining_hour"] <= 0:
                oldest = bucket.timestamps[0]
                retry_hour = max(1, math.ceil(3600.0 - (now - oldest)))
                raise RateLimitExceededError(
                    f"Hourly execution quota exceeded: max {self.max_per_hour} runs per hour.",
                    retry_after=retry_hour,
                    status=status,
                )

            bucket.timestamps.append(now)
            return self._status_for_bucket(bucket, now)

    @asynccontextmanager
    async def acquire(self, key: str):
        """Consume a rate-limit token and guard concurrent execution slot."""
        status = await self.check_and_consume(key)
        async with self._lock:
            bucket = self._buckets.setdefault(key, _Bucket())
            bucket.active += 1
        try:
            yield status
        finally:
            async with self._lock:
                bucket = self._buckets.get(key)
                if bucket is not None and bucket.active > 0:
                    bucket.active -= 1


execution_rate_limiter = SlidingWindowRateLimiter()


def rate_limit_headers(status: dict, *, retry_after: int | None = None) -> dict[str, str]:
    headers = {
        "X-RateLimit-Limit": str(status["limit_per_minute"]),
        "X-RateLimit-Remaining": str(status["remaining_minute"]),
        "X-RateLimit-Reset": str(status["reset_seconds"]),
    }
    if retry_after is not None:
        headers["Retry-After"] = str(max(1, int(retry_after)))
    return headers


def sanitize_output(
    raw: bytes,
    *,
    max_bytes: int = MAX_OUTPUT_BYTES,
    max_lines: int = MAX_OUTPUT_LINES,
) -> tuple[str, bool, int]:
    """Strip unsafe terminal escapes/control chars and enforce byte & line caps."""
    total_bytes = len(raw)
    truncated = False

    if total_bytes > max_bytes:
        raw = raw[:max_bytes]
        truncated = True

    text = raw.decode("utf-8", errors="replace")
    text = ANSI_ESCAPE_RE.sub("", text)
    # Remove control characters except tab, newline, and carriage return
    text = "".join(
        ch for ch in text if ch in ("\n", "\r", "\t") or ord(ch) >= 32
    )

    lines = text.splitlines(keepends=True)
    if len(lines) > max_lines:
        text = "".join(lines[:max_lines])
        truncated = True

    return text, truncated, total_bytes


def _kill_process_and_container(proc: subprocess.Popen, container_name: str) -> None:
    """Forcefully terminate subprocess and remove Docker container."""
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass

    if SAFE_CONTAINER_NAME_RE.fullmatch(container_name):
        for docker_cmd in (
            ["docker", "kill", container_name],
            ["docker", "rm", "-f", container_name],
        ):
            try:
                subprocess.run(docker_cmd, capture_output=True, timeout=3, shell=False)
            except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
                break


def _run_protected_docker_sync(
    args: list[str],
    container_name: str,
    stdin_bytes: bytes,
    timeout: int,
    *,
    max_output_bytes: int = MAX_OUTPUT_BYTES,
) -> dict:
    """Run Docker subprocess with bounded streaming output and immediate kill on abuse."""
    try:
        proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
    except FileNotFoundError:
        return {
            "stdout_raw": b"",
            "stderr_raw": b"Docker is not installed or not on PATH",
            "code": -1,
            "terminated_reason": "docker_unavailable",
            "output_overflow": False,
        }

    stdout_buf = bytearray()
    stderr_buf = bytearray()
    lock = threading.Lock()
    overflow_event = threading.Event()
    total_captured = 0

    def _drain_stream(stream, target: bytearray) -> None:
        nonlocal total_captured
        if stream is None:
            return
        try:
            while True:
                chunk = stream.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                with lock:
                    remaining = (max_output_bytes + 1) - total_captured
                    if remaining > 0:
                        take = chunk[:remaining]
                        target.extend(take)
                        total_captured += len(take)
                    if total_captured > max_output_bytes:
                        overflow_event.set()
                        break
        finally:
            try:
                stream.close()
            except OSError:
                pass

    t_out = threading.Thread(target=_drain_stream, args=(proc.stdout, stdout_buf), daemon=True)
    t_err = threading.Thread(target=_drain_stream, args=(proc.stderr, stderr_buf), daemon=True)
    t_out.start()
    t_err.start()

    try:
        if proc.stdin is not None:
            try:
                proc.stdin.write(stdin_bytes)
                proc.stdin.close()
            except BrokenPipeError:
                pass
    except OSError:
        pass

    deadline = time.monotonic() + timeout
    terminated_reason = "completed"
    output_overflow = False

    while proc.poll() is None:
        if overflow_event.is_set():
            output_overflow = True
            terminated_reason = "output_limit_exceeded"
            _kill_process_and_container(proc, container_name)
            break
        if time.monotonic() >= deadline:
            terminated_reason = "timeout"
            _kill_process_and_container(proc, container_name)
            break
        time.sleep(0.05)

    t_out.join(timeout=1.5)
    t_err.join(timeout=1.5)

    # Check if overflow occurred right before exit
    if overflow_event.is_set() and terminated_reason == "completed":
        output_overflow = True
        terminated_reason = "output_limit_exceeded"

    code = proc.returncode if proc.returncode is not None else -1
    if terminated_reason in ("output_limit_exceeded", "timeout"):
        code = -1

    return {
        "stdout_raw": bytes(stdout_buf),
        "stderr_raw": bytes(stderr_buf),
        "code": code,
        "terminated_reason": terminated_reason,
        "output_overflow": output_overflow,
    }


async def execute_protected_code(
    language: str,
    source_code: str,
    *,
    user_key: str,
    filename: str | None = None,
    stdin: str = "",
    limiter: SlidingWindowRateLimiter | None = None,
) -> dict:
    """Execute code with full 13a protection: size, injection, rate limit, output kill."""
    active_limiter = limiter or execution_rate_limiter

    # 1. Validate language & optional filename (shell injection prevention)
    runner = validate_execution_language(language)
    sanitize_filename(filename)

    # 2. Reject oversized / malformed code submissions
    validate_code_submission(source_code, stdin)

    # 3. Scan for dangerous shell-escape / fork-bomb / container-escape payloads
    scan_shell_injection(source_code, language.strip().lower())

    # 4. Enforce rate limiting & per-user concurrency guard
    async with active_limiter.acquire(user_key) as rate_status:
        container_name = f"sandbox-{uuid.uuid4()}"
        args = build_safe_docker_args(language, container_name)
        timeout = int(runner.get("timeout", DEFAULT_TIMEOUT_S))

        stdin_payload = source_code.encode("utf-8")
        raw_result = await asyncio.to_thread(
            _run_protected_docker_sync,
            args,
            container_name,
            stdin_payload,
            timeout,
        )

        stdout, out_trunc, out_bytes = sanitize_output(raw_result["stdout_raw"])
        stderr, err_trunc, err_bytes = sanitize_output(raw_result["stderr_raw"])
        terminated_reason = raw_result["terminated_reason"]
        truncated = out_trunc or err_trunc or raw_result["output_overflow"]

        if terminated_reason == "timeout":
            stderr = (stderr + f"\nExecution terminated: timed out after {timeout}s.").strip()
        elif terminated_reason == "output_limit_exceeded":
            stderr = (
                stderr
                + f"\nProcess terminated: output exceeded maximum limit of {MAX_OUTPUT_BYTES:,} bytes."
            ).strip()

        combined = stdout + (("\n" + stderr) if stdout and stderr else stderr)

        return {
            "language": language.strip().lower(),
            "run": {
                "stdout": stdout,
                "stderr": stderr,
                "output": combined,
                "code": raw_result["code"],
                "truncated": truncated,
                "terminated_reason": terminated_reason,
                "output_bytes": out_bytes + err_bytes,
            },
            "rate_limit": rate_status,
            "warnings": [],
        }


class RequestSizeLimitMiddleware:
    """ASGI middleware to reject oversized HTTP request bodies early (HTTP 413)."""

    def __init__(self, app, max_body_bytes: int = MAX_REQUEST_BODY_BYTES):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_body_bytes:
                    resp = JSONResponse(
                        status_code=413,
                        content={
                            "detail": f"Request payload exceeds {self.max_body_bytes:,} bytes limit."
                        },
                    )
                    await resp(scope, receive, send)
                    return
            except ValueError:
                pass

        received_bytes = 0

        async def bounded_receive():
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_body_bytes:
                    raise CodeSubmissionTooLargeError(
                        f"Request payload exceeds {self.max_body_bytes:,} bytes limit.",
                        submitted_bytes=received_bytes,
                        max_bytes=self.max_body_bytes,
                    )
            return message

        try:
            await self.app(scope, bounded_receive, send)
        except CodeSubmissionTooLargeError as exc:
            resp = JSONResponse(status_code=413, content={"detail": str(exc)})
            await resp(scope, receive, send)


def build_rate_limit_key(user_id: int | None, request: Request | None = None) -> str:
    """Derive rate-limit bucket key from authenticated user ID or client IP."""
    if user_id is not None:
        return f"user:{user_id}"
    client_host = request.client.host if request and request.client else "unknown"
    return f"ip:{client_host}"
