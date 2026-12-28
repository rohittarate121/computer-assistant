import json
import sys
from types import SimpleNamespace

import pytest

from computer_assistant.collectors import disk_info
from computer_assistant.collectors.disk_info import (
    DiskInfo,
    PhysicalDisk,
    collect_disks,
    disk_facts,
    linux_disks,
    parse_windows_disks,
)
from computer_assistant.collectors.runner import CommandOutput
from computer_assistant.tools.registry import (
    NoArguments,
    ToolFailure,
    ToolUnavailable,
)

GIB = 1024**3
SSD = {"Size": 477 * GIB, "MediaType": 4, "BusType": 17}
USB = {"Size": 932 * GIB, "MediaType": 3, "BusType": 7}
BUILT_IN = "/sys/devices/pci0000:00/0000:00:17.0/block/sda"


def test_windows_disks_are_parsed_and_external_ones_skipped():
    disks = parse_windows_disks(json.dumps([SSD, USB]))
    assert disks == [PhysicalDisk(size_gb=477.0, media_type="SSD")]


def test_an_unknown_type_is_not_guessed():
    disks = parse_windows_disks(json.dumps([SSD | {"MediaType": 0}]))
    assert disks[0].media_type is None


def test_names_and_serial_numbers_are_never_copied():
    raw = SSD | {"FriendlyName": "FAKE-MODEL", "SerialNumber": "FAKE-SERIAL"}
    assert "FAKE" not in str(parse_windows_disks(json.dumps([raw])))


@pytest.mark.parametrize("text", ["", "{}", "[1]", "null"])
def test_unreadable_windows_output_fails(text):
    with pytest.raises(ToolFailure):
        parse_windows_disks(text)


def test_linux_keeps_only_built_in_disks():
    entries = [
        (BUILT_IN, "1000215216", "0", "0"),
        ("/sys/devices/virtual/block/loop0", "100", "0", "1"),
        ("/sys/devices/pci0000:00/usb1/1-1/block/sdb", "100", "0", "1"),
        ("/sys/devices/pci0000:00/block/sr0", "100", "1", "1"),
    ]
    assert linux_disks(entries) == [PhysicalDisk(size_gb=476.9, media_type="SSD")]


def test_the_sums_are_done_in_code():
    disk = PhysicalDisk(size_gb=400, media_type="SSD")
    output = disk_facts(400 * GIB, 100 * GIB, [disk])
    assert output.data["system_drive_free_gb"] == 100.0
    assert output.data["system_drive_used_percent"] == 75.0
    assert output.missing_fields == ()


@pytest.mark.parametrize(("total", "free"), [(0, 0), (GIB, 2 * GIB), (GIB, -1)])
def test_impossible_space_fails(total, free):
    with pytest.raises(ToolFailure):
        disk_facts(total, free, [])


def test_a_refused_type_query_still_gives_the_space(monkeypatch):
    def refused(argv, **kwargs):
        return CommandOutput("", "Access denied", 1, False)

    usage = SimpleNamespace(total=400 * GIB, free=100 * GIB)
    monkeypatch.setattr(disk_info, "run_command", refused)
    monkeypatch.setattr(disk_info.shutil, "disk_usage", lambda drive: usage)
    monkeypatch.setattr(sys, "platform", "win32")
    output = collect_disks(NoArguments())
    assert output.data["system_drive_free_gb"] == 100.0
    assert output.missing_fields == ("disks",)


def test_other_systems_are_unavailable(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(ToolUnavailable):
        collect_disks(NoArguments())


@pytest.mark.skipif(
    not (sys.platform == "win32" or sys.platform.startswith("linux")),
    reason="only Windows and Linux are supported",
)
def test_the_real_collector_reads_this_machine():
    output = collect_disks(NoArguments())
    assert DiskInfo(**output.data).system_drive_total_gb > 0
