import subprocess
import sys
import time

import pytest

from computer_assistant.collectors.runner import run_command
from computer_assistant.models import Status
from computer_assistant.tools.registry import (
    ToolPermissionDenied,
    ToolTimeout,
    ToolUnavailable,
)

PY = sys.executable


def test_runs_a_fixed_command_and_captures_output():
    result = run_command([PY, "-c", "print('hello')"])
    assert result.stdout.strip() == "hello"
    assert result.returncode == 0
    assert result.truncated is False


def test_a_failing_exit_code_is_reported_not_raised():
    assert run_command([PY, "-c", "import sys; sys.exit(3)"]).returncode == 3


def test_stderr_is_captured_separately():
    result = run_command([PY, "-c", "import sys; sys.stderr.write('oops')"])
    assert result.stderr == "oops"
    assert result.stdout == ""


def test_a_slow_command_times_out():
    with pytest.raises(ToolTimeout) as info:
        run_command([PY, "-c", "import time; time.sleep(30)"], timeout_s=0.5)
    assert info.value.status is Status.TIMEOUT


def test_timeout_also_stops_child_processes():
    child = "import subprocess, sys, time; "
    child += "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
    child += "time.sleep(30)"
    start = time.monotonic()
    with pytest.raises(ToolTimeout):
        run_command([PY, "-c", child], timeout_s=0.5)
    assert time.monotonic() - start < 10


def test_too_much_output_is_cut_and_marked():
    result = run_command([PY, "-c", "print('x' * 1_000_000)"], max_output_bytes=1000)
    assert result.truncated is True
    assert len(result.stdout) <= 1000


def test_endless_output_is_stopped_quickly():
    start = time.monotonic()
    result = run_command(
        [PY, "-c", "while True: print('x' * 100)"],
        timeout_s=20,
        max_output_bytes=10_000,
    )
    assert result.truncated is True
    assert time.monotonic() - start < 10


def test_a_missing_command_is_unavailable():
    with pytest.raises(ToolUnavailable):
        run_command(["this-command-does-not-exist-12345"])


def test_a_permission_error_is_reported(monkeypatch):
    def deny(*args, **kwargs):
        raise PermissionError("no")

    monkeypatch.setattr(subprocess, "Popen", deny)
    with pytest.raises(ToolPermissionDenied):
        run_command([PY, "-c", "pass"])


@pytest.mark.parametrize("bad", ["python -c pass", [], [""], ["python", 3], None])
def test_a_bad_argv_is_rejected(bad):
    with pytest.raises((TypeError, ValueError)):
        run_command(bad)
