import sys

import pytest

from computer_assistant.collectors.cpu_info import CpuInfo
from computer_assistant.collectors.disk_info import DiskInfo
from computer_assistant.collectors.memory_info import MemoryInfo
from computer_assistant.collectors.memory_slots import MemorySlots
from computer_assistant.collectors.os_info import OsInfo
from computer_assistant.models import Status
from computer_assistant.security.field_rules import SAFE_FIELDS
from computer_assistant.security.policy import DEFAULT_ALLOWED_TOOLS, default_policy
from computer_assistant.security.redaction import redact_for_ai
from computer_assistant.tools.builtin import BUILTIN_TOOLS, build_registry
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.registry import NoArguments


class AlwaysConsent:
    def allows(self, scope, *, provider=None, model=None):
        return True


NAMES = [spec.name for spec in BUILTIN_TOOLS]


def test_the_registry_builds_with_every_builtin_tool():
    registry = build_registry()
    assert all(registry.get(name) is not None for name in NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_every_builtin_tool_is_allowed_by_gate_1(name):
    assert name in DEFAULT_ALLOWED_TOOLS


@pytest.mark.parametrize("name", NAMES)
def test_every_builtin_tool_has_gate_2_rules(name):
    assert SAFE_FIELDS.get(name)


@pytest.mark.parametrize("spec", BUILTIN_TOOLS, ids=NAMES)
def test_every_builtin_tool_is_read_only_and_takes_no_arguments(spec):
    assert spec.name.startswith("get_")
    assert spec.input_model is NoArguments


def test_gate_2_has_no_rules_for_tools_that_do_not_exist():
    assert set(SAFE_FIELDS) <= set(NAMES)


def test_gate_2_only_names_fields_the_data_model_has():
    assert set(SAFE_FIELDS["get_os_info"]) <= set(OsInfo.model_fields)
    assert set(SAFE_FIELDS["get_cpu_info"]) <= set(CpuInfo.model_fields)
    assert set(SAFE_FIELDS["get_memory_info"]) <= set(MemoryInfo.model_fields)
    assert set(SAFE_FIELDS["get_memory_slots"]) <= set(MemorySlots.model_fields)
    assert set(SAFE_FIELDS["get_disks"]) <= set(DiskInfo.model_fields)


@pytest.mark.skipif(
    not (sys.platform == "win32" or sys.platform.startswith("linux")),
    reason="only Windows and Linux are supported",
)
def test_the_real_os_tool_works_through_the_executor_and_gate_2():
    executor = ToolExecutor(build_registry(), default_policy(), AlwaysConsent())
    result = executor.execute("get_os_info")
    assert result.status in (Status.OK, Status.PARTIAL)
    view = redact_for_ai(result)
    assert view.status is result.status
    assert view.data["system"] == result.data["system"]
    assert set(view.data) <= set(SAFE_FIELDS["get_os_info"])
