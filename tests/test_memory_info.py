from types import SimpleNamespace

import psutil
import pytest

from computer_assistant.collectors.memory_info import (
    MemoryInfo,
    collect_memory_info,
    memory_facts,
)
from computer_assistant.tools.registry import NoArguments, ToolFailure

GIB = 1024**3


def test_bytes_become_gigabytes_and_a_percentage():
    output = memory_facts(16 * GIB, 4 * GIB)
    assert output.data == {"usable_gb": 16.0, "available_gb": 4.0, "used_percent": 75.0}
    assert output.missing_fields == ()


@pytest.mark.parametrize("available", [-1, 17 * GIB])
def test_impossible_numbers_are_reported_as_missing(available):
    output = memory_facts(16 * GIB, available)
    assert output.data == {"usable_gb": 16.0}
    assert output.missing_fields == ("available_gb", "used_percent")


@pytest.mark.parametrize("total", [0, -5])
def test_a_bad_total_fails(total):
    with pytest.raises(ToolFailure):
        memory_facts(total, 0)


def test_a_psutil_error_is_reported(monkeypatch):
    def broken():
        raise OSError("no access")

    monkeypatch.setattr(psutil, "virtual_memory", broken)
    with pytest.raises(ToolFailure):
        collect_memory_info(NoArguments())


def test_the_collector_uses_what_psutil_reports(monkeypatch):
    fake = SimpleNamespace(total=8 * GIB, available=2 * GIB)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: fake)
    assert collect_memory_info(NoArguments()).data["used_percent"] == 75.0


def test_the_real_collector_reads_this_machine():
    output = collect_memory_info(NoArguments())
    assert MemoryInfo(**output.data).usable_gb > 0
