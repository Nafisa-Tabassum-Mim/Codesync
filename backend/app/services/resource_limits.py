"""Feature 11: execution resource limits.

Every language has one ResourceLimits object. execution_service turns it into
`docker run` flags, so the Linux kernel enforces most of the limits:

    limit          enforced by                        what happens when it is hit
    -------------  ---------------------------------  ------------------------------------
    cpus           docker --cpus                      the program only runs slower
    cpu_time_s     ulimit cpu (RLIMIT_CPU)            kernel sends SIGXCPU -> exit code 152
    memory_mb      docker --memory, no swap           kernel OOM killer -> exit code 137
    pids           docker --pids-limit                starting a process/thread fails
    wall_time_s    watchdog in execution_service      we `docker kill` the container
    output_bytes   output reader in execution_service we `docker kill` the container

After a run, classify() works out which limit (if any) stopped the program
and writes the message the user sees.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from enum import Enum

SIGXCPU = 24  # Linux signal number (the code always runs in a Linux container)
EXIT_CPU_TIME_LIMIT = 128 + SIGXCPU  # 152: killed by SIGXCPU
EXIT_SIGKILL = 128 + 9  # 137: killed by SIGKILL (the OOM killer uses it)


@dataclass(frozen=True)
class ResourceLimits:
    cpus: float = 0.5  # share of one CPU core
    memory_mb: int = 128  # RAM; swap is turned off, so this is a hard cap
    pids: int = 64  # processes + threads inside the container
    cpu_time_s: int = 3  # CPU seconds the program may actually use
    wall_time_s: int = 10  # real seconds, including container start-up
    output_bytes: int = 64 * 1024  # stdout + stderr together
    open_files: int = 64

    def summary(self) -> str:
        """One line for the UI, shown under the output panel."""
        return " · ".join(
            [
                f"{self.cpus:g} CPU",
                f"{self.memory_mb} MB memory",
                f"{self.pids} processes",
                f"{self.cpu_time_s} s CPU time",
                f"{self.wall_time_s} s total",
                f"{self.output_bytes // 1024} KB output",
            ]
        )

    def to_dict(self) -> dict:
        return {**asdict(self), "summary": self.summary()}


DEFAULT_LIMITS = ResourceLimits()

LANGUAGE_LIMITS: dict[str, ResourceLimits] = {
    "python": DEFAULT_LIMITS,
    "javascript": DEFAULT_LIMITS,
    "typescript": DEFAULT_LIMITS,
    # the JVM compiles the file first and starts many threads, so Java gets more room
    "java": replace(
        DEFAULT_LIMITS,
        cpus=1.0,
        memory_mb=512,
        pids=128,
        cpu_time_s=10,
        wall_time_s=20,
        open_files=256,
    ),
}


def limits_for(language: str) -> ResourceLimits:
    return LANGUAGE_LIMITS.get(language, DEFAULT_LIMITS)


def docker_limit_flags(limits: ResourceLimits) -> list[str]:
    """The part of the `docker run` command that applies the limits."""
    return [
        "--cpus", f"{limits.cpus:g}",
        "--memory", f"{limits.memory_mb}m",
        "--memory-swap", f"{limits.memory_mb}m",  # same as --memory = no swap
        "--pids-limit", str(limits.pids),
        # soft limit sends SIGXCPU; the hard limit one second later sends SIGKILL
        "--ulimit", f"cpu={limits.cpu_time_s}:{limits.cpu_time_s + 1}",
        "--ulimit", f"nofile={limits.open_files}:{limits.open_files}",
        "--ulimit", "core=0",  # no core dump files when a program crashes
    ]


class Verdict(str, Enum):
    OK = "ok"
    RUNTIME_ERROR = "runtime_error"  # the program itself failed (exception, exit 1...)
    TIME_LIMIT = "time_limit"
    CPU_TIME_LIMIT = "cpu_time_limit"
    MEMORY_LIMIT = "memory_limit"
    PROCESS_LIMIT = "process_limit"
    OUTPUT_LIMIT = "output_limit"
    CANCELLED = "cancelled"  # the user pressed Cancel (Feature 12)
    SYSTEM_ERROR = "system_error"  # our side failed, e.g. Docker is not running


# which limit each verdict stands for (None = no limit was hit)
LIMIT_NAMES = {
    Verdict.TIME_LIMIT: "total_time",
    Verdict.CPU_TIME_LIMIT: "cpu_time",
    Verdict.MEMORY_LIMIT: "memory",
    Verdict.PROCESS_LIMIT: "processes",
    Verdict.OUTPUT_LIMIT: "output",
}

# error text programs print when they cannot start another process or thread
_PROCESS_PATTERNS = re.compile(
    r"Resource temporarily unavailable"  # fork() failed (Python, shell)
    r"|can't start new thread"  # Python threading
    r"|unable to create (new )?native thread"  # Java
    r"|spawn \S+ EAGAIN"  # Node child_process
    r"|uv_thread_create",  # Node internals
)
# error text programs print when a memory allocation fails
_MEMORY_PATTERNS = re.compile(
    r"\bMemoryError\b"  # Python
    r"|java\.lang\.OutOfMemoryError"  # Java heap
    r"|JavaScript heap out of memory"  # Node
    r"|Cannot allocate memory",  # any C library call (ENOMEM)
)


def message_for(verdict: Verdict, limits: ResourceLimits) -> str:
    """The text the user sees when a limit stopped the program."""
    return {
        Verdict.TIME_LIMIT: (
            f"Time limit exceeded: the program did not finish within "
            f"{limits.wall_time_s} s, so it was stopped."
        ),
        Verdict.CPU_TIME_LIMIT: (
            f"CPU time limit exceeded: more than {limits.cpu_time_s} s of CPU time. "
            "Check for an infinite loop."
        ),
        Verdict.MEMORY_LIMIT: f"Memory limit exceeded: more than {limits.memory_mb} MB.",
        Verdict.PROCESS_LIMIT: (
            f"Process limit exceeded: more than {limits.pids} processes or threads."
        ),
        Verdict.OUTPUT_LIMIT: (
            f"Output limit exceeded: more than {limits.output_bytes // 1024} KB of output. "
            f"The program was stopped and only the first "
            f"{limits.output_bytes // 1024} KB is shown."
        ),
        Verdict.CANCELLED: "The run was cancelled.",
    }.get(verdict, "")


def classify(
    *,
    exit_code: int,
    stderr: str,
    limits: ResourceLimits,
    timed_out: bool = False,
    output_exceeded: bool = False,
    oom_killed: bool = False,
    cancelled: bool = False,
) -> tuple[Verdict, str]:
    """Decide why the program stopped. Returns (verdict, message for the user).

    The order matters: the things we do ourselves (cancel, output, total time)
    are checked first, because our `docker kill` also produces exit code 137.
    """
    if cancelled:
        verdict = Verdict.CANCELLED
    elif output_exceeded:
        verdict = Verdict.OUTPUT_LIMIT
    elif timed_out:
        verdict = Verdict.TIME_LIMIT
    elif oom_killed:
        verdict = Verdict.MEMORY_LIMIT
    elif exit_code == EXIT_CPU_TIME_LIMIT:
        verdict = Verdict.CPU_TIME_LIMIT
    elif exit_code != 0 and _PROCESS_PATTERNS.search(stderr):
        verdict = Verdict.PROCESS_LIMIT
    elif exit_code != 0 and _MEMORY_PATTERNS.search(stderr):
        verdict = Verdict.MEMORY_LIMIT
    elif exit_code == EXIT_SIGKILL:
        # killed by SIGKILL and we did not do it: almost always the OOM killer
        verdict = Verdict.MEMORY_LIMIT
    elif exit_code != 0:
        verdict = Verdict.RUNTIME_ERROR
    else:
        verdict = Verdict.OK
    return verdict, message_for(verdict, limits)
