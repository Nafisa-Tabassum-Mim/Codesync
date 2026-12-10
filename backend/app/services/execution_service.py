"""Runs one program in a fresh Docker container with resource limits (Feature 11).

How one run works:
1. The source code is written to a new temporary folder on the host, which is
   mounted read-only into the container at /code. (Before, the code was sent
   through stdin, which left no way to give the program its own input.)
2. The program's stdin text is piped into the container.
3. stdout and stderr are read while the program runs. If together they pass
   the output limit, the container is killed straight away.
4. A watchdog kills the container when the total-time limit passes.
5. Afterwards `docker inspect` says whether the kernel killed the program for
   using too much memory, and resource_limits.classify() turns all of this
   into a verdict and a message for the user.

The code is never put into a shell command: Docker gets a list of arguments
and the code only travels as a file.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Callable

from app.services.resource_limits import (
    LIMIT_NAMES,
    ResourceLimits,
    Verdict,
    classify,
    docker_limit_flags,
    limits_for,
)

log = logging.getLogger(__name__)

DOCKER = "docker"  # the Docker command; tests change it
MAX_CODE = 50_000
MAX_STDIN_BYTES = 64 * 1024
CODE_TOO_LARGE_MESSAGE = f"Code too large ({MAX_CODE:,} characters maximum)"
# Feature 13a: a Run request bigger than this is refused before it is even read.
# JSON can need up to 6 bytes for one character (an escape like \u0000).
MAX_RUN_REQUEST_BYTES = 6 * (MAX_CODE + MAX_STDIN_BYTES) + 4 * 1024
KILL_GRACE_S = 5  # how long to keep trying `docker kill` before giving up
SANDBOX_LABEL = "codesync.sandbox=1"


@dataclass(frozen=True)
class Runner:
    image: str
    file_name: str  # the code is saved as /code/<file_name>
    cmd: tuple[str, ...]


RUNNERS: dict[str, Runner] = {
    # -u: print immediately, so output is not lost if the program is killed
    "python": Runner("python:3.12-alpine", "main.py", ("python", "-u", "/code/main.py")),
    "javascript": Runner("node:20-alpine", "main.js", ("node", "/code/main.js")),
    "typescript": Runner(
        "node:24-alpine",
        "main.ts",
        ("node", "--disable-warning=ExperimentalWarning", "/code/main.ts"),
    ),
    # Java 11+ runs a single .java file directly; the class name does not have
    # to match the file name in this mode
    "java": Runner(
        "eclipse-temurin:21-jdk-alpine",
        "Main.java",
        ("java", "-Xmx256m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", "/code/Main.java"),
    ),
}


class UnsupportedLanguage(Exception):
    pass


class CodeTooLarge(Exception):
    pass


class InputTooLarge(Exception):
    pass


class SandboxError(Exception):
    """Our side failed (Docker missing, image download failed...), not the user's code."""


@dataclass
class ExecutionResult:
    stdout: str
    stderr: str
    exit_code: int
    verdict: Verdict
    message: str
    duration_ms: int
    truncated: bool

    def to_dict(self) -> dict:
        return {
            "stdout": self.stdout,
            "stderr": self.stderr,
            "output": self.stdout + self.stderr,
            "code": self.exit_code,
            "verdict": self.verdict.value,
            "limitExceeded": LIMIT_NAMES.get(self.verdict),
            "message": self.message,
            "durationMs": self.duration_ms,
            "truncated": self.truncated,
        }


# ---------------------------------------------------------------------------
# Part 1: run any command with stdin, an output cap and a time limit.
# It does not know about Docker, so tests can use a plain local process.
# ---------------------------------------------------------------------------


@dataclass
class ProcessRun:
    stdout: bytes
    stderr: bytes
    exit_code: int
    timed_out: bool
    output_exceeded: bool
    duration_ms: int
    cancelled: bool = False


class _OutputCollector:
    """Keeps at most `limit` bytes of stdout + stderr together."""

    def __init__(self, limit: int, on_exceeded: Callable[[], None]):
        self.limit = limit
        self.total = 0
        self.exceeded = False
        self.parts: dict[str, list[bytes]] = {"stdout": [], "stderr": []}
        self._lock = threading.Lock()
        self._on_exceeded = on_exceeded

    def read(self, stream, name: str) -> None:
        # keep reading after the limit, so the program never blocks on a full
        # pipe before it is killed; the extra bytes are thrown away
        while chunk := stream.read1(4096):
            with self._lock:
                room = self.limit - self.total
                if room > 0:
                    self.parts[name].append(chunk[:room])
                self.total += len(chunk)
                just_exceeded = self.total > self.limit and not self.exceeded
                if just_exceeded:
                    self.exceeded = True
            if just_exceeded:
                self._on_exceeded()

    def text(self, name: str) -> bytes:
        return b"".join(self.parts[name])


def _feed_stdin(stream, data: bytes) -> None:
    try:
        if data:
            stream.write(data)
    except (BrokenPipeError, OSError):
        pass  # the program exited without reading all of its input
    finally:
        try:
            stream.close()
        except OSError:
            pass


def run_process(
    args: list[str],
    stdin_data: bytes,
    *,
    wall_time_s: float,
    output_limit: int,
    kill: Callable[[subprocess.Popen], None],
    cancel_event: threading.Event | None = None,
) -> ProcessRun:
    """Run `args`, feed it stdin_data and collect its output under the limits.

    `kill(proc)` must stop the program. For Docker it runs `docker kill`,
    because killing only the docker client would leave the container running.
    Setting `cancel_event` (Feature 12: the user pressed Cancel) stops it too.
    """
    started = time.monotonic()
    proc = subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    stop_lock = threading.Lock()
    stopped_at: list[float] = []  # set once we decided to stop the program

    def stop() -> None:
        with stop_lock:
            if stopped_at:
                return
            stopped_at.append(time.monotonic())
        kill(proc)

    output = _OutputCollector(output_limit, on_exceeded=stop)
    threads = [
        threading.Thread(target=_feed_stdin, args=(proc.stdin, stdin_data), daemon=True),
        threading.Thread(target=output.read, args=(proc.stdout, "stdout"), daemon=True),
        threading.Thread(target=output.read, args=(proc.stderr, "stderr"), daemon=True),
    ]
    for t in threads:
        t.start()

    timed_out = cancelled = False
    deadline = started + wall_time_s
    last_kill = 0.0
    while True:
        try:
            proc.wait(timeout=0.1)
            break
        except subprocess.TimeoutExpired:
            pass
        now = time.monotonic()
        if not stopped_at:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                stop()
            elif now > deadline:
                timed_out = True
                stop()
            last_kill = now
        elif now - stopped_at[0] > KILL_GRACE_S:
            proc.kill()  # kill() did not work; at least stop waiting for it
        elif now - last_kill >= 1:
            last_kill = now
            kill(proc)  # still running: try again

    for t in threads:
        t.join(timeout=2)

    return ProcessRun(
        stdout=output.text("stdout"),
        stderr=output.text("stderr"),
        exit_code=proc.returncode,
        timed_out=timed_out,
        output_exceeded=output.exceeded,
        duration_ms=int((time.monotonic() - started) * 1000),
        cancelled=cancelled,
    )


# ---------------------------------------------------------------------------
# Part 2: Docker
# ---------------------------------------------------------------------------


def build_docker_args(name: str, runner: Runner, limits: ResourceLimits, code_dir: str) -> list[str]:
    return [
        DOCKER, "run", "-i",
        "--name", name,
        "--label", SANDBOX_LABEL,
        "--init",  # a tiny init process, so the CPU-time signal works normally
        "--network", "none",  # no internet and no access to other machines
        *docker_limit_flags(limits),
        "--read-only",  # the container's own files cannot be changed
        "--tmpfs", "/tmp:rw,exec,size=64m",  # the only writable place
        "--mount", f"type=bind,source={code_dir},target=/code,readonly",
        "-w", "/tmp",
        "-e", "HOME=/tmp",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "65534:65534",  # "nobody", never root
        runner.image,
        *runner.cmd,
    ]


def _docker(*args: str, timeout: float = 15) -> subprocess.CompletedProcess:
    return subprocess.run([DOCKER, *args], capture_output=True, timeout=timeout)


def _docker_kill(name: str) -> None:
    try:
        _docker("kill", name, timeout=KILL_GRACE_S)
    except (subprocess.TimeoutExpired, OSError):
        pass


def _was_oom_killed(name: str) -> bool:
    try:
        r = _docker("inspect", "--format", "{{.State.OOMKilled}}", name)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return r.stdout.strip() == b"true"


def _docker_remove(name: str) -> None:
    try:
        _docker("rm", "-f", name)
    except (subprocess.TimeoutExpired, OSError):
        log.warning("could not remove container %s", name)


_ready_images: set[str] = set()
_image_lock = threading.Lock()


def _ensure_image(image: str) -> None:
    """Download a language image before its first run, outside the time limit.

    Without this, the very first run of a language would spend its whole time
    limit downloading the image and be reported as "Time limit exceeded".
    """
    with _image_lock:
        if image in _ready_images:
            return
        try:
            if _docker("image", "inspect", image).returncode != 0:
                log.info("Downloading %s (only the first time)...", image)
                if _docker("pull", image, timeout=900).returncode != 0:
                    raise SandboxError(f"Could not download the {image} image.")
        except FileNotFoundError:
            raise SandboxError("Docker is not installed or not on PATH.") from None
        except subprocess.TimeoutExpired:
            raise SandboxError("Docker did not answer in time.") from None
        _ready_images.add(image)


def _run_sync(
    runner: Runner,
    limits: ResourceLimits,
    source_code: str,
    stdin: str,
    cancel_event: threading.Event | None = None,
) -> ExecutionResult:
    _ensure_image(runner.image)
    name = f"sandbox-{uuid.uuid4().hex}"
    code_dir = tempfile.mkdtemp(prefix="codesync-", dir=os.environ.get("SANDBOX_TMP_DIR") or None)
    try:
        path = os.path.join(code_dir, runner.file_name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(source_code)
        # the container runs as user "nobody", which must be able to read the file
        os.chmod(code_dir, 0o755)
        os.chmod(path, 0o644)

        try:
            run = run_process(
                build_docker_args(name, runner, limits, code_dir),
                stdin.encode(),
                wall_time_s=limits.wall_time_s,
                output_limit=limits.output_bytes,
                kill=lambda _proc: _docker_kill(name),
                cancel_event=cancel_event,
            )
        except FileNotFoundError:
            raise SandboxError("Docker is not installed or not on PATH.") from None

        # exit code 125 means `docker run` itself failed before the program started
        if run.exit_code == 125 and b"docker:" in run.stderr:
            raise SandboxError(run.stderr.decode(errors="replace").strip())

        oom_killed = _was_oom_killed(name)
    finally:
        _docker_remove(name)
        shutil.rmtree(code_dir, ignore_errors=True)

    stdout = run.stdout.decode(errors="replace")
    stderr = run.stderr.decode(errors="replace")
    verdict, message = classify(
        exit_code=run.exit_code,
        stderr=stderr,
        limits=limits,
        timed_out=run.timed_out,
        output_exceeded=run.output_exceeded,
        oom_killed=oom_killed,
        cancelled=run.cancelled,
    )
    return ExecutionResult(
        stdout=stdout,
        stderr=stderr,
        exit_code=run.exit_code,
        verdict=verdict,
        message=message,
        duration_ms=run.duration_ms,
        truncated=run.output_exceeded,
    )


async def execute_code(
    language: str,
    source_code: str,
    stdin: str = "",
    cancel_event: threading.Event | None = None,
) -> dict:
    """Run one program. Called by the worker (Feature 12), never by the web server."""
    runner = RUNNERS.get(language)
    if not runner:
        raise UnsupportedLanguage(language)
    if len(source_code) > MAX_CODE:
        raise CodeTooLarge()
    if len(stdin.encode()) > MAX_STDIN_BYTES:
        raise InputTooLarge()

    limits = limits_for(language)
    try:
        # Docker calls block, so run them in a thread and keep the server responsive
        result = await asyncio.to_thread(
            _run_sync, runner, limits, source_code, stdin, cancel_event
        )
    except SandboxError as e:
        result = ExecutionResult(
            stdout="",
            stderr=str(e),
            exit_code=-1,
            verdict=Verdict.SYSTEM_ERROR,
            message=f"The code runner is not working: {e}",
            duration_ms=0,
            truncated=False,
        )
    return {"language": language, "run": result.to_dict(), "limits": limits.to_dict()}


def prepare_sandbox() -> None:
    """Called once when the worker starts (Feature 12)."""
    try:
        # stopped containers left behind if a worker crashed in the middle of a run
        _docker("container", "prune", "-f", "--filter", f"label={SANDBOX_LABEL}", timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        log.error("Docker is not available; every run will fail until it is.")
        return
    # download the language images now, so users' first runs are not slow
    for image in sorted({r.image for r in RUNNERS.values()}):
        try:
            _ensure_image(image)
        except SandboxError as e:
            log.error("%s", e)
