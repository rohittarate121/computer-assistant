import json
import sys

import pytest

from computer_assistant.collectors import memory_slots
from computer_assistant.collectors.memory_slots import (
    collect_memory_slots,
    parse_windows_memory,
)
from computer_assistant.collectors.runner import CommandOutput
from computer_assistant.tools.registry import (
    NoArguments,
    ToolFailure,
    ToolUnavailable,
)

GIB = 1024**3
STICK = {"Capacity": 8 * GIB, "ConfiguredClockSpeed": 4800, "SMBIOSMemoryType": 34}
BOARD = {"Use": 3, "MemoryDevices": 2, "MaxCapacityEx": 64 * 1024**2}


def sample(modules=(STICK, STICK), arrays=(BOARD,)):
    return json.dumps({"modules": list(modules), "arrays": list(arrays)})


def test_two_modules_are_parsed():
    output = parse_windows_memory(sample())
    module = {"size_gb": 8.0, "speed_mhz": 4800, "memory_type": "DDR5"}
    assert output.data == {
        "slots_total": 2,
        "slots_used": 2,
        "modules_total_gb": 16.0,
        "reported_max_gb": 64.0,
        "modules": [module, module],
    }
    assert output.missing_fields == ()


def test_the_old_maximum_field_is_used_as_a_fallback():
    board = {"Use": 3, "MemoryDevices": 2, "MaxCapacity": 32 * 1024**2}
    assert parse_windows_memory(sample(arrays=[board])).data["reported_max_gb"] == 32


@pytest.mark.parametrize(
    "board",
    [
        BOARD | {"MaxCapacityEx": 8 * 1024**2},  # less than what is installed
        {"Use": 3, "MemoryDevices": 2, "MaxCapacity": 0x8000_0000},
    ],
)
def test_an_impossible_or_unknown_maximum_is_missing(board):
    output = parse_windows_memory(sample(arrays=[board]))
    assert output.missing_fields == ("reported_max_gb",)


def test_other_kinds_of_memory_arrays_are_ignored():
    video = {"Use": 4, "MemoryDevices": 8, "MaxCapacityEx": 1024}
    output = parse_windows_memory(sample(arrays=[BOARD, video]))
    assert output.data["slots_total"] == 2


def test_an_unknown_module_size_means_no_total():
    output = parse_windows_memory(sample(modules=[STICK, {"Capacity": None}]))
    assert output.missing_fields == ("slots_used", "modules_total_gb")


def test_serial_numbers_are_never_copied():
    stick = STICK | {"SerialNumber": "FAKE-SERIAL", "PartNumber": "FAKE-PART"}
    output = parse_windows_memory(sample(modules=[stick]))
    assert "FAKE" not in json.dumps(output.data)


def test_a_machine_that_reports_nothing_is_unavailable():
    with pytest.raises(ToolUnavailable):
        parse_windows_memory(sample(modules=[], arrays=[]))


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"modules": 1, "arrays": []}'])
def test_unreadable_output_fails(text):
    with pytest.raises(ToolFailure):
        parse_windows_memory(text)


def test_windows_runs_the_fixed_query(monkeypatch):
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return CommandOutput(sample(), "", 0, False)

    monkeypatch.setattr(memory_slots, "run_command", run)
    monkeypatch.setattr(sys, "platform", "win32")
    collect_memory_slots(NoArguments())
    assert seen[0][0].endswith("powershell.exe")


def test_linux_is_honest_that_it_needs_root(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(ToolUnavailable, match="administrator"):
        collect_memory_slots(NoArguments())


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_the_real_query_runs_on_windows():
    try:
        output = collect_memory_slots(NoArguments())
    except ToolUnavailable:
        return  # some virtual machines report no slots
    assert output.data
