"""Feature 11: per-language limits, the docker flags that apply them,
which limit stopped a program, and the message the user sees."""
import pytest

from app.services.execution_service import RUNNERS, build_docker_args
from app.services.resource_limits import (
    DEFAULT_LIMITS,
    EXIT_CPU_TIME_LIMIT,
    EXIT_SIGKILL,
    LIMIT_NAMES,
    Verdict,
    classify,
    docker_limit_flags,
    limits_for,
    message_for,
)


def verdict(**kwargs):
    kwargs.setdefault("exit_code", 0)
    kwargs.setdefault("stderr", "")
    return classify(limits=DEFAULT_LIMITS, **kwargs)


# ---- per-language limits ------------------------------------------------------


def test_every_language_has_limits():
    for language in RUNNERS:
        limits = limits_for(language)
        assert limits.memory_mb > 0 and limits.pids > 0
        assert limits.cpu_time_s > 0 and limits.wall_time_s > 0 and limits.output_bytes > 0


def test_java_gets_more_resources():
    java = limits_for("java")
    assert java.memory_mb > DEFAULT_LIMITS.memory_mb
    assert java.wall_time_s > DEFAULT_LIMITS.wall_time_s
    assert limits_for("python") == DEFAULT_LIMITS


def test_total_time_is_longer_than_cpu_time_at_the_cpu_share():
    # a busy loop must reach the CPU-time limit before the total-time limit,
    # otherwise the user would always see "Time limit" for an infinite loop
    for language in RUNNERS:
        limits = limits_for(language)
        assert limits.cpu_time_s / limits.cpus < limits.wall_time_s


def test_active_limits_summary_for_the_ui():
    assert DEFAULT_LIMITS.summary() == (
        "0.5 CPU · 128 MB memory · 64 processes · 3 s CPU time · 10 s total · 64 KB output"
    )
    assert DEFAULT_LIMITS.to_dict()["summary"] == DEFAULT_LIMITS.summary()


# ---- docker flags -----------------------------------------------------------------


def _flag(args, name):
    """Values that follow a flag, e.g. every --ulimit value."""
    return [args[i + 1] for i, a in enumerate(args) if a == name]


def test_limit_flags():
    flags = docker_limit_flags(DEFAULT_LIMITS)
    assert _flag(flags, "--cpus") == ["0.5"]
    assert _flag(flags, "--memory") == ["128m"]
    assert _flag(flags, "--memory-swap") == ["128m"]  # no swap
    assert _flag(flags, "--pids-limit") == ["64"]
    assert "cpu=3:4" in _flag(flags, "--ulimit")


@pytest.mark.parametrize("language", sorted(RUNNERS))
def test_docker_command_applies_the_language_limits(language):
    runner, limits = RUNNERS[language], limits_for(language)
    args = build_docker_args("sandbox-test", runner, limits, "/tmp/codesync-x")
    assert _flag(args, "--memory") == [f"{limits.memory_mb}m"]
    assert _flag(args, "--pids-limit") == [str(limits.pids)]
    assert _flag(args, "--network") == ["none"]
    assert _flag(args, "--user") == ["65534:65534"]
    assert "--read-only" in args and "--init" in args
    assert _flag(args, "--mount") == ["type=bind,source=/tmp/codesync-x,target=/code,readonly"]
    # the program is started directly, never through a shell
    command = args[args.index(runner.image) + 1 :]
    assert command[0] not in ("sh", "bash")
    assert command[-1] == f"/code/{runner.file_name}"


# ---- which limit stopped the program ----------------------------------------------


def test_normal_program_is_ok():
    assert verdict() == (Verdict.OK, "")


def test_program_error_is_not_a_limit():
    v, message = verdict(exit_code=1, stderr="ZeroDivisionError: division by zero")
    assert v == Verdict.RUNTIME_ERROR and message == ""
    assert LIMIT_NAMES.get(v) is None


def test_total_time_limit():
    v, message = verdict(exit_code=EXIT_SIGKILL, timed_out=True)
    assert v == Verdict.TIME_LIMIT
    assert message.startswith("Time limit exceeded") and "10 s" in message


def test_cpu_time_limit():
    v, message = verdict(exit_code=EXIT_CPU_TIME_LIMIT)
    assert v == Verdict.CPU_TIME_LIMIT
    assert message.startswith("CPU time limit exceeded: more than 3 s")


def test_memory_limit_reported_by_docker():
    v, message = verdict(exit_code=EXIT_SIGKILL, oom_killed=True)
    assert v == Verdict.MEMORY_LIMIT
    assert message == "Memory limit exceeded: more than 128 MB."


def test_sigkill_we_did_not_send_means_memory():
    assert verdict(exit_code=EXIT_SIGKILL)[0] == Verdict.MEMORY_LIMIT


@pytest.mark.parametrize(
    "stderr",
    [
        "MemoryError",
        'Exception in thread "main" java.lang.OutOfMemoryError: Java heap space',
        "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory",
    ],
)
def test_memory_errors_printed_by_the_language(stderr):
    assert verdict(exit_code=1, stderr=stderr)[0] == Verdict.MEMORY_LIMIT


@pytest.mark.parametrize(
    "stderr",
    [
        "BlockingIOError: [Errno 11] Resource temporarily unavailable",
        "RuntimeError: can't start new thread",
        "java.lang.OutOfMemoryError: unable to create native thread: possibly out of memory",
        "Error: spawn /bin/sh EAGAIN",
    ],
)
def test_process_limit(stderr):
    v, message = verdict(exit_code=1, stderr=stderr)
    assert v == Verdict.PROCESS_LIMIT
    assert message == "Process limit exceeded: more than 64 processes or threads."


def test_output_limit_wins_over_the_kill_it_caused():
    v, message = verdict(exit_code=EXIT_SIGKILL, output_exceeded=True, timed_out=True)
    assert v == Verdict.OUTPUT_LIMIT
    assert message.startswith("Output limit exceeded: more than 64 KB")


def test_cancel_wins_over_the_kill_it_caused():
    v, message = verdict(exit_code=EXIT_SIGKILL, cancelled=True, oom_killed=True)
    assert v == Verdict.CANCELLED
    assert message == "The run was cancelled."
    assert LIMIT_NAMES.get(v) is None  # cancelling is not a limit


def test_limit_words_in_stderr_do_not_matter_if_the_program_succeeded():
    assert verdict(exit_code=0, stderr="print('MemoryError')")[0] == Verdict.OK


def test_every_limit_has_a_name_and_a_message():
    assert set(LIMIT_NAMES.values()) == {"total_time", "cpu_time", "memory", "processes", "output"}
    for v in LIMIT_NAMES:
        assert "limit exceeded" in message_for(v, DEFAULT_LIMITS)
