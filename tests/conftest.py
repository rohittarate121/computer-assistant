import logging

import pytest

from computer_assistant.models import DataKind
from computer_assistant.security.policy import DEFAULT_ALLOWED_TOOLS, Policy
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.registry import (
    HandlerOutput,
    ToolPermissionDenied,
    ToolRegistry,
    ToolSpec,
    ToolUnavailable,
)


@pytest.fixture
def calls():
    """Records which fake handlers actually ran."""
    return []


@pytest.fixture
def registry(calls):
    def ok(_):
        calls.append("get_cpu_info")
        return HandlerOutput(data={"cores": 8})

    def partial(_):
        calls.append("get_memory_slots")
        return HandlerOutput(data={"usable_gb": 16}, missing_fields=("slots_free",))

    def unavailable(_):
        raise ToolUnavailable("lsblk is not installed")

    def denied(_):
        raise ToolPermissionDenied("administrator rights are needed")

    def explodes(_):
        raise RuntimeError(r"secret C:\Users\rohit\.env")

    def wrong_type(_):
        return {"cores": 8}

    def shell(_):
        calls.append("run_shell")
        return HandlerOutput(data={})

    fakes = {
        "get_cpu_info": ok,
        "get_memory_slots": partial,
        "get_disks": unavailable,
        "get_gpu_info": denied,
        "get_battery_info": explodes,
        "get_board_info": wrong_type,
        "run_shell": shell,
    }
    reg = ToolRegistry()
    for name, handler in fakes.items():
        reg.register(ToolSpec(name, f"fake {name}", DataKind.STATIC, "fake", handler))
    return reg


class AlwaysConsent:
    """A stand-in for tests that are not about consent."""

    def allows(self, scope, *, provider=None, model=None):
        return True


@pytest.fixture
def consent():
    return AlwaysConsent()


@pytest.fixture
def executor(registry, consent):
    return ToolExecutor(registry, Policy(DEFAULT_ALLOWED_TOOLS), consent)


@pytest.fixture(autouse=True)
def restore_logging():
    """Tests that configure logging must not leave it changed for other tests."""
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_computer_assistant_safe_handler", False):
            root.removeHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger("computer_assistant").setLevel(logging.NOTSET)
