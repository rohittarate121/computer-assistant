"""Disk facts: space on the system drive, and whether each built-in disk is SSD or HDD.

The space comes from Python itself. The type comes from one fixed query on Windows
and from /sys/block on Linux. If Windows refuses it to a normal user, the type is
reported as missing. File names, drive labels, model names and serial numbers are
never read.
"""

import json
import os
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from computer_assistant.collectors.powershell import powershell_path
from computer_assistant.collectors.runner import run_command
from computer_assistant.models import DataKind
from computer_assistant.tools.registry import (
    HandlerOutput,
    ToolFailure,
    ToolSpec,
    ToolUnavailable,
)

_QUERY = (
    "$ErrorActionPreference='Stop'; "
    "ConvertTo-Json -Compress -InputObject "
    "@(Get-CimInstance -Namespace root/Microsoft/Windows/Storage "
    "-ClassName MSFT_PhysicalDisk | Select-Object Size,MediaType,BusType)"
)
_WINDOWS_MEDIA = {3: "HDD", 4: "SSD"}
_LINUX_MEDIA = {"0": "SSD", "1": "HDD"}  # the "rotational" flag
_USB = 7  # an external drive is not part of the computer
_GIB = 1024**3
_SECTOR_BYTES = 512  # the unit of /sys/block/*/size
_SYS_BLOCK = Path("/sys/block")
_UNREADABLE = "the disk information could not be read"


class PhysicalDisk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    size_gb: float = Field(gt=0)
    media_type: str | None = None


class DiskInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system_drive_total_gb: float = Field(gt=0)
    system_drive_free_gb: float = Field(ge=0)
    system_drive_used_percent: float = Field(ge=0, le=100)
    disks: list[PhysicalDisk] = []


def parse_windows_disks(text: str) -> list[PhysicalDisk]:
    try:
        parsed = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError) as exc:
        raise ToolFailure(_UNREADABLE) from exc
    if not isinstance(parsed, list) or not all(isinstance(d, dict) for d in parsed):
        raise ToolFailure(_UNREADABLE)
    disks = []
    for raw in parsed:
        size, media = raw.get("Size"), raw.get("MediaType")
        if raw.get("BusType") == _USB or type(size) is not int or size <= 0:
            continue
        name = _WINDOWS_MEDIA.get(media) if type(media) is int else None
        disks.append(PhysicalDisk(size_gb=round(size / _GIB, 1), media_type=name))
    return disks


def linux_disks(entries: Iterable[tuple[str, str, str, str]]) -> list[PhysicalDisk]:
    """Each entry is (real device path, size in sectors, removable, rotational)."""
    disks = []
    for device, sectors, removable, rotational in entries:
        parts = device.split("/")
        external = removable == "1" or any(part.startswith("usb") for part in parts)
        if external or "virtual" in parts or not sectors.isdigit() or int(sectors) == 0:
            continue
        size_gb = round(int(sectors) * _SECTOR_BYTES / _GIB, 1)
        if size_gb > 0:
            media = _LINUX_MEDIA.get(rotational)
            disks.append(PhysicalDisk(size_gb=size_gb, media_type=media))
    return disks


def disk_facts(total: int, free: int, disks: list[PhysicalDisk]) -> HandlerOutput:
    """The sums are done here, so a model never has to do them."""
    if total <= 0 or not 0 <= free <= total:
        raise ToolFailure(_UNREADABLE)
    info = DiskInfo(
        system_drive_total_gb=round(total / _GIB, 1),
        system_drive_free_gb=round(free / _GIB, 1),
        system_drive_used_percent=round((total - free) * 100 / total, 1),
        disks=disks,
    )
    missing: tuple[str, ...] = ()
    if not disks:
        missing = ("disks",)
    elif any(disk.media_type is None for disk in disks):
        missing = ("media_type",)
    return HandlerOutput(
        data=info.model_dump(exclude_none=True), missing_fields=missing
    )


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _linux_entries() -> list[tuple[str, str, str, str]]:
    try:
        devices = sorted(_SYS_BLOCK.iterdir())
    except OSError:
        return []
    return [
        (
            str(device.resolve()),
            _read(device / "size"),
            _read(device / "removable"),
            _read(device / "queue" / "rotational"),
        )
        for device in devices
    ]


def _windows_disks() -> list[PhysicalDisk]:
    argv = (powershell_path(), "-NoProfile", "-NonInteractive", "-Command", _QUERY)
    output = run_command(argv, timeout_s=20.0)
    if output.truncated or output.returncode != 0:
        raise ToolFailure(_UNREADABLE)
    return parse_windows_disks(output.stdout)


def collect_disks(_tool_input: BaseModel) -> HandlerOutput:
    if sys.platform == "win32":
        drive = os.environ.get("SystemDrive", "C:") + "\\"
    elif sys.platform.startswith("linux"):
        drive = "/"
    else:
        raise ToolUnavailable("this operating system is not supported yet")
    try:
        usage = shutil.disk_usage(drive)
    except OSError as exc:
        raise ToolFailure(_UNREADABLE) from exc
    try:
        if sys.platform == "win32":
            disks = _windows_disks()
        else:
            disks = linux_disks(_linux_entries())
    except ToolFailure:
        disks = []  # the free space is still useful without the disk type
    return disk_facts(usage.total, usage.free, disks)


SPEC = ToolSpec(
    name="get_disks",
    description=(
        "Read the storage disk: total and free space on the drive that holds the "
        "operating system, and whether each built-in disk is an SSD or a hard disk. "
        "This is storage space, not memory (RAM). Read-only."
    ),
    kind=DataKind.LIVE,
    source="disk_usage",
    handler=collect_disks,
)
