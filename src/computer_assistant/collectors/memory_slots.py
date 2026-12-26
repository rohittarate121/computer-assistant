"""Memory slots, modules and the largest amount the firmware says it supports.

Windows answers without administrator rights. Linux needs root for this, and the
assistant never asks for root, so there it is reported as unavailable. Serial and
part numbers are never requested.
"""

import json
import sys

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
    "$m=@(Get-CimInstance -ClassName Win32_PhysicalMemory | "
    "Select-Object Capacity,ConfiguredClockSpeed,SMBIOSMemoryType); "
    "$a=@(Get-CimInstance -ClassName Win32_PhysicalMemoryArray | "
    "Select-Object Use,MemoryDevices,MaxCapacity,MaxCapacityEx); "
    "ConvertTo-Json -Compress -Depth 3 -InputObject @{modules=$m; arrays=$a}"
)
_TYPES = {24: "DDR3", 26: "DDR4", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
_SYSTEM_MEMORY = 3  # the "Use" code for the computer's main memory
_GIB = 1024**3
_KIB_PER_GIB = 1024**2
_UNREADABLE = "the memory slot information could not be understood"


class MemoryModule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    size_gb: float = Field(gt=0)
    speed_mhz: int | None = Field(default=None, gt=0)
    memory_type: str | None = None


class MemorySlots(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slots_total: int | None = Field(default=None, ge=1, le=256)
    slots_used: int | None = Field(default=None, ge=1, le=256)
    modules_total_gb: float | None = Field(default=None, gt=0)
    reported_max_gb: float | None = Field(default=None, gt=0)
    modules: list[MemoryModule] = []


def _positive(value: object) -> int | None:
    return value if type(value) is int and value > 0 else None


def _objects(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ToolFailure(_UNREADABLE)
    return value


def _module(raw: dict) -> MemoryModule | None:
    size = _positive(raw.get("Capacity"))
    if size is None:
        return None
    code = raw.get("SMBIOSMemoryType")
    return MemoryModule(
        size_gb=round(size / _GIB, 1),
        speed_mhz=_positive(raw.get("ConfiguredClockSpeed")),
        memory_type=_TYPES.get(code) if type(code) is int else None,
    )


def _max_kib(array: dict) -> int | None:
    extended = _positive(array.get("MaxCapacityEx"))
    if extended is not None:
        return extended
    old = _positive(array.get("MaxCapacity"))
    # 0x80000000 means "too big for this field, see MaxCapacityEx".
    return None if old == 0x8000_0000 else old


def _total(values: list[int | None]) -> int | None:
    """A sum, or None if any part is unknown. A partial sum would be wrong."""
    if not values or any(v is None for v in values):
        return None
    return sum(v for v in values if v is not None)


def parse_windows_memory(text: str) -> HandlerOutput:
    try:
        parsed = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError) as exc:
        raise ToolFailure(_UNREADABLE) from exc
    if not isinstance(parsed, dict):
        raise ToolFailure(_UNREADABLE)
    raw_modules = _objects(parsed.get("modules"))
    arrays = [
        a for a in _objects(parsed.get("arrays")) if a.get("Use") == _SYSTEM_MEMORY
    ]
    modules = [_module(raw) for raw in raw_modules]
    known = [m for m in modules if m is not None]
    complete = bool(known) and len(known) == len(modules)

    slots = _total([_positive(a.get("MemoryDevices")) for a in arrays])
    used = len(known) if complete else None
    installed = round(sum(m.size_gb for m in known), 1) if complete else None
    max_kib = _total([_max_kib(a) for a in arrays])
    maximum = None if max_kib is None else round(max_kib / _KIB_PER_GIB, 1)
    # Firmware is sometimes wrong. Never show numbers that contradict each other.
    if maximum is not None and installed is not None and maximum < installed:
        maximum = None
    if slots is not None and used is not None and slots < used:
        slots = None

    if slots is None and not known and maximum is None:
        raise ToolUnavailable("this computer does not report its memory slots")
    info = MemorySlots(
        slots_total=slots,
        slots_used=used,
        modules_total_gb=installed,
        reported_max_gb=maximum,
        modules=known,
    )
    missing = tuple(name for name, value in info if value is None)
    return HandlerOutput(
        data=info.model_dump(exclude_none=True), missing_fields=missing
    )


def collect_memory_slots(_tool_input: BaseModel) -> HandlerOutput:
    if sys.platform != "win32":
        raise ToolUnavailable(
            "memory slot details need administrator rights on this system, "
            "which this assistant never asks for"
        )
    argv = (powershell_path(), "-NoProfile", "-NonInteractive", "-Command", _QUERY)
    output = run_command(argv, timeout_s=20.0)
    if output.truncated or output.returncode != 0:
        raise ToolFailure("the memory slot query failed")
    return parse_windows_memory(output.stdout)


SPEC = ToolSpec(
    name="get_memory_slots",
    description=(
        "Read the number of memory slots, the installed modules and the maximum "
        "memory the firmware reports. Read-only."
    ),
    kind=DataKind.STATIC,
    source="Win32_PhysicalMemory",
    handler=collect_memory_slots,
)
