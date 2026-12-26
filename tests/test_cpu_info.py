import json
import sys

import pytest

from computer_assistant.collectors import cpu_info
from computer_assistant.collectors.cpu_info import (
    CpuInfo,
    collect_cpu_info,
    parse_lscpu,
    parse_windows_cpu,
)
from computer_assistant.collectors.runner import CommandOutput
from computer_assistant.tools.registry import (
    NoArguments,
    ToolFailure,
    ToolUnavailable,
)

# Shortened samples, written in the format of each command.
INTEL = """\
Architecture:             x86_64
CPU(s):                   16
  On-line CPU(s) list:    0-15
Vendor ID:                GenuineIntel
  Model name:             12th Gen Intel(R) Core(TM) i7-12650H
    Thread(s) per core:   2
    Core(s) per socket:   10
    Socket(s):            1
NUMA node0 CPU(s):        0-15
"""
ARM_CLUSTER = """\
CPU(s):                4
Model name:            Cortex-A72
Core(s) per socket:    -
Core(s) per cluster:   4
Socket(s):             -
Cluster(s):            1
"""
MIXED = """\
CPU(s):                8
Model name:            Cortex-A55
Core(s) per socket:    4
Socket(s):             1
Model name:            Cortex-A76
Core(s) per socket:    4
Socket(s):             1
"""


def windows(name="AMD Ryzen 5 5600H  ", cores=6, logical=12):
    return {
        "Name": name,
        "NumberOfCores": cores,
        "NumberOfLogicalProcessors": logical,
    }


def test_lscpu_output_is_parsed():
    output = parse_lscpu(INTEL, "x86_64")
    assert output.data == {
        "model": "12th Gen Intel(R) Core(TM) i7-12650H",
        "physical_cores": 10,
        "logical_processors": 16,
        "architecture": "x86_64",
    }
    assert output.missing_fields == ()


def test_arm_clusters_are_counted():
    assert parse_lscpu(ARM_CLUSTER, "aarch64").data["physical_cores"] == 4


def test_mixed_cpus_do_not_get_a_guessed_core_count():
    output = parse_lscpu(MIXED, "aarch64")
    assert output.data["model"] == "Cortex-A55, Cortex-A76"
    assert output.missing_fields == ("physical_cores",)


def test_one_windows_processor_is_parsed():
    output = parse_windows_cpu("\ufeff" + json.dumps(windows()), "AMD64")
    assert output.data == {
        "model": "AMD Ryzen 5 5600H",
        "physical_cores": 6,
        "logical_processors": 12,
        "architecture": "AMD64",
    }


def test_two_windows_processors_are_added_up():
    output = parse_windows_cpu(json.dumps([windows(), windows()]), "AMD64")
    assert output.data["model"] == "AMD Ryzen 5 5600H"
    assert output.data["physical_cores"] == 12
    assert output.data["logical_processors"] == 24


@pytest.mark.parametrize("bad", [None, 0, -1, True, "six", 10**9])
def test_a_bad_count_is_reported_as_missing(bad):
    output = parse_windows_cpu(json.dumps([windows(), windows(cores=bad)]), "AMD64")
    assert output.missing_fields == ("physical_cores",)
    assert "physical_cores" not in output.data


@pytest.mark.parametrize("text", ["", "not json", "[]", "[1]", "{}", "null"])
def test_unreadable_windows_output_fails(text):
    with pytest.raises(ToolFailure):
        parse_windows_cpu(text, "AMD64")


def test_unreadable_lscpu_output_fails():
    with pytest.raises(ToolFailure):
        parse_lscpu("something else entirely", "x86_64")


def test_extra_properties_are_never_copied():
    raw = windows() | {"ProcessorId": "FAKE-ID", "SerialNumber": "FAKE-SERIAL"}
    output = parse_windows_cpu(json.dumps(raw), "AMD64")
    assert "FAKE" not in json.dumps(output.data)


def fake_runner(monkeypatch, stdout="", returncode=0, truncated=False):
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return CommandOutput(stdout, "", returncode, truncated)

    monkeypatch.setattr(cpu_info, "run_command", run)
    return seen


def test_windows_runs_powershell_by_its_full_path(monkeypatch):
    seen = fake_runner(monkeypatch, json.dumps(windows()))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    collect_cpu_info(NoArguments())
    assert seen[0][0] == (r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    assert "-NoProfile" in seen[0]


def test_linux_runs_lscpu_in_english(monkeypatch):
    seen = fake_runner(monkeypatch, INTEL)
    monkeypatch.setattr(sys, "platform", "linux")
    collect_cpu_info(NoArguments())
    assert seen == [("/usr/bin/env", "LC_ALL=C", "lscpu")]


@pytest.mark.parametrize(
    ("returncode", "truncated", "error"),
    [(127, False, ToolUnavailable), (1, False, ToolFailure), (0, True, ToolFailure)],
)
def test_a_failed_command_gives_no_data(monkeypatch, returncode, truncated, error):
    fake_runner(monkeypatch, INTEL, returncode, truncated)
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(error):
        collect_cpu_info(NoArguments())


def test_other_systems_are_unavailable(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(ToolUnavailable):
        collect_cpu_info(NoArguments())


@pytest.mark.skipif(
    not (sys.platform == "win32" or sys.platform.startswith("linux")),
    reason="only Windows and Linux are supported",
)
def test_the_real_collector_reads_this_machine():
    output = collect_cpu_info(NoArguments())
    assert CpuInfo(**output.data).logical_processors >= 1
