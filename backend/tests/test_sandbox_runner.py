"""Limit enforcement in the runner (Feature 11).

run_process() is tested with plain local Python processes, so Docker is not
needed: the output cap, the total-time limit and stdin are checked for real.
"""
import asyncio
import sys
import threading
import time

import pytest

from app.services import execution_service
from app.services.execution_service import run_process

PY = sys.executable


def run(code, stdin=b"", wall=10.0, output_limit=64 * 1024):
    return run_process(
        [PY, "-u", "-c", code],
        stdin,
        wall_time_s=wall,
        output_limit=output_limit,
        kill=lambda proc: proc.kill(),
    )


def test_normal_program_runs_to_the_end():
    r = run("import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)")
    assert r.stdout.strip() == b"out"
    assert r.stderr.strip() == b"err"
    assert r.exit_code == 3
    assert not (r.timed_out or r.output_exceeded)


def test_endless_output_is_capped_and_the_program_stopped_immediately():
    started = time.monotonic()
    r = run("while True: print('spam' * 100)", output_limit=10_000)
    assert r.output_exceeded
    assert len(r.stdout) + len(r.stderr) <= 10_000
    assert r.stdout.startswith(b"spam")
    assert time.monotonic() - started < 5


def test_output_cap_counts_stdout_and_stderr_together():
    r = run(
        "import sys\nwhile True:\n    print('a' * 100)\n    print('b' * 100, file=sys.stderr)",
        output_limit=5_000,
    )
    assert r.output_exceeded
    assert len(r.stdout) + len(r.stderr) <= 5_000


def test_output_exactly_at_the_cap_is_kept_whole():
    r = run("import sys; sys.stdout.buffer.write(b'x' * 1000)", output_limit=1_000)
    assert not r.output_exceeded
    assert r.stdout == b"x" * 1000


def test_one_byte_over_the_cap_is_stopped():
    r = run("import sys; sys.stdout.buffer.write(b'x' * 1001)", output_limit=1_000)
    assert r.output_exceeded
    assert r.stdout == b"x" * 1000


def test_slow_program_hits_the_total_time_limit():
    started = time.monotonic()
    r = run("print('before', flush=True)\nimport time\ntime.sleep(30)", wall=1)
    assert r.timed_out
    assert r.stdout.strip() == b"before"  # output printed before the kill is kept
    assert time.monotonic() - started < 5


def test_cancel_stops_a_running_program():
    """Feature 12: pressing Cancel sets cancel_event, and the runner stops the program."""
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    started = time.monotonic()
    r = run_process(
        [PY, "-u", "-c", "import time; time.sleep(30)"],
        b"",
        wall_time_s=10,
        output_limit=64 * 1024,
        kill=lambda proc: proc.kill(),
        cancel_event=cancel,
    )
    assert r.cancelled and not r.timed_out
    assert time.monotonic() - started < 5


def test_stdin_reaches_the_program():
    r = run("a = input(); b = input(); print(int(a) + int(b))", stdin=b"2\n40\n")
    assert r.stdout.strip() == b"42"


def test_program_that_ignores_a_large_stdin_does_not_hang():
    r = run("print('done')", stdin=b"x" * 2_000_000)
    assert r.stdout.strip() == b"done"


# ---- execute_code(): what the API returns ------------------------------------------


def test_unsupported_language_and_oversized_input_are_rejected():
    with pytest.raises(execution_service.UnsupportedLanguage):
        asyncio.run(execution_service.execute_code("cobol", "x"))
    with pytest.raises(execution_service.CodeTooLarge):
        asyncio.run(execution_service.execute_code("python", "x" * (execution_service.MAX_CODE + 1)))
    with pytest.raises(execution_service.InputTooLarge):
        asyncio.run(
            execution_service.execute_code(
                "python", "x", stdin="x" * (execution_service.MAX_STDIN_BYTES + 1)
            )
        )


def test_missing_docker_is_reported_clearly_with_the_active_limits(monkeypatch):
    monkeypatch.setattr(execution_service, "DOCKER", "no-such-docker-command")
    monkeypatch.setattr(execution_service, "_ready_images", set())
    response = asyncio.run(execution_service.execute_code("python", "print(1)"))

    run = response["run"]
    assert run["verdict"] == "system_error"
    assert run["limitExceeded"] is None
    assert "Docker is not installed" in run["message"]
    assert response["limits"]["memory_mb"] == 128
    assert response["limits"]["summary"].startswith("0.5 CPU")


def test_response_has_the_old_fields_the_frontend_already_uses(monkeypatch):
    """Simulate a Docker run that hit the output cap, without Docker."""

    def fake_run_process(args, stdin_data, **kwargs):
        return execution_service.ProcessRun(
            stdout=b"spam\n" * 10, stderr=b"", exit_code=137,
            timed_out=False, output_exceeded=True, duration_ms=50,
        )

    monkeypatch.setattr(execution_service, "_ensure_image", lambda image: None)
    monkeypatch.setattr(execution_service, "run_process", fake_run_process)
    monkeypatch.setattr(execution_service, "_was_oom_killed", lambda name: False)
    monkeypatch.setattr(execution_service, "_docker_remove", lambda name: None)

    response = asyncio.run(execution_service.execute_code("python", "while True: print('spam')"))
    run = response["run"]
    assert {"stdout", "stderr", "output", "code"} <= set(run)  # unchanged fields
    assert run["verdict"] == "output_limit"
    assert run["limitExceeded"] == "output"
    assert run["truncated"] is True
    assert run["message"].startswith("Output limit exceeded")
