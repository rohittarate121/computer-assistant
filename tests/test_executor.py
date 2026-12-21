import logging

import pytest

from computer_assistant.models import Status
from computer_assistant.security.policy import DEFAULT_ALLOWED_TOOLS, Policy
from computer_assistant.tools.executor import ToolExecutor


def test_allowed_tool_returns_ok(executor, calls):
    result = executor.execute("get_cpu_info")
    assert result.status is Status.OK
    assert result.data == {"cores": 8}
    assert result.source == "fake"
    assert calls == ["get_cpu_info"]


def test_missing_fields_make_a_partial_result(executor):
    result = executor.execute("get_memory_slots")
    assert result.status is Status.PARTIAL
    assert result.missing_fields == ("slots_free",)


@pytest.mark.parametrize(
    ("name", "status"),
    [("get_disks", Status.UNAVAILABLE), ("get_gpu_info", Status.PERMISSION_DENIED)],
)
def test_tool_failures_keep_their_status(executor, name, status):
    result = executor.execute(name)
    assert result.status is status
    assert result.data is None


def test_unexpected_errors_are_generic_and_logged(executor, caplog):
    with caplog.at_level(logging.ERROR):
        result = executor.execute("get_battery_info")
    assert result.status is Status.ERROR
    assert "secret" not in (result.reason or "")
    assert "failed unexpectedly" in caplog.text


def test_unlisted_tool_is_blocked_and_never_runs(executor, calls):
    result = executor.execute("run_shell")
    assert result.status is Status.BLOCKED
    assert calls == []


def test_a_crashing_policy_blocks_everything(registry, calls, consent):
    class Broken(Policy):
        def authorize(self, tool_name):
            raise RuntimeError("boom")

    result = ToolExecutor(registry, Broken(DEFAULT_ALLOWED_TOOLS), consent).execute(
        "get_cpu_info"
    )
    assert result.status is Status.BLOCKED
    assert calls == []


@pytest.mark.parametrize("bad", [None, 42, ["get_cpu_info"]])
def test_non_string_tool_names_are_blocked(executor, bad):
    assert executor.execute(bad).status is Status.BLOCKED


def test_allowed_but_unregistered_tool_is_unavailable(executor):
    assert executor.execute("get_os_info").status is Status.UNAVAILABLE


def test_extra_arguments_are_blocked_and_never_run(executor, calls):
    result = executor.execute("get_cpu_info", {"username": "rohit"})
    assert result.status is Status.BLOCKED
    assert calls == []


def test_arguments_must_be_an_object(executor, calls):
    assert executor.execute("get_cpu_info", "all").status is Status.BLOCKED
    assert calls == []


def test_a_handler_returning_the_wrong_type_is_an_error(executor):
    assert executor.execute("get_board_info").status is Status.ERROR


def test_the_executor_never_raises(registry, consent):
    def broken_get(name):
        raise RuntimeError("registry exploded")

    registry.get = broken_get
    result = ToolExecutor(registry, Policy(DEFAULT_ALLOWED_TOOLS), consent).execute(
        "get_cpu_info"
    )
    assert result.status is Status.ERROR
