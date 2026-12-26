"""CPU facts: model, cores, logical processors and architecture.

Linux uses lscpu and Windows asks for three named properties of Win32_Processor.
Both commands are fixed. The processor ID and serial number are never requested.
"""

import json
import os
import platform
import sys
from pathlib import PureWindowsPath

from pydantic import BaseModel, ConfigDict, Field

from computer_assistant.collectors.runner import run_command
from computer_assistant.models import DataKind
from computer_assistant.tools.registry import (
    HandlerOutput,
    ToolFailure,
    ToolSpec,
    ToolUnavailable,
)

# lscpu translates its labels, so ask for the plain English ones.
_LINUX_COMMAND = ("/usr/bin/env", "LC_ALL=C", "lscpu")
_COMMAND_NOT_FOUND = 127  # what env returns when lscpu is missing
_POWERSHELL_QUERY = (
    "$ErrorActionPreference='Stop'; "
    "Get-CimInstance -ClassName Win32_Processor | "
    "Select-Object Name,NumberOfCores,NumberOfLogicalProcessors | "
    "ConvertTo-Json -Compress"
)
_TIMEOUT_S = 20.0  # PowerShell can be slow to start
_MAX_COUNT = 4096
_UNREADABLE = "the CPU information could not be understood"


class CpuInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str | None = None
    physical_cores: int | None = Field(default=None, ge=1, le=_MAX_COUNT)
    logical_processors: int | None = Field(default=None, ge=1, le=_MAX_COUNT)
    architecture: str | None = None


def _count(value: object) -> int | None:
    """A sensible positive whole number, or None. Never guesses."""
    if isinstance(value, str):
        text = value.strip()
        value = int(text) if text.isascii() and text.isdigit() else None
    if type(value) is int and 1 <= value <= _MAX_COUNT:
        return value
    return None


def _join_names(names: list[object]) -> str | None:
    cleaned = [n.strip() for n in names if isinstance(n, str)]
    unique = dict.fromkeys(n for n in cleaned if n and n != "-")
    return ", ".join(unique) or None


def _build(
    model: str | None, cores: int | None, logical: int | None, machine: str
) -> HandlerOutput:
    if model is None and cores is None and logical is None:
        raise ToolFailure(_UNREADABLE)
    info = CpuInfo(
        model=model,
        physical_cores=cores,
        logical_processors=logical,
        architecture=machine or None,
    )
    missing = tuple(name for name, value in info if value is None)
    return HandlerOutput(
        data=info.model_dump(exclude_none=True), missing_fields=missing
    )


def parse_lscpu(text: str, machine: str) -> HandlerOutput:
    values: dict[str, list[str]] = {}
    for line in text.splitlines():
        key, separator, value = line.partition(":")
        if separator:
            values.setdefault(key.strip(), []).append(value.strip())

    def first(key: str) -> int | None:
        return _count(values.get(key, [""])[0])

    names = values.get("Model name", [])
    cores = None
    # Mixed CPUs (some ARM chips) list several models. We do not guess their total.
    if len(names) <= 1:
        per_socket, sockets = first("Core(s) per socket"), first("Socket(s)")
        if per_socket is None or sockets is None:
            per_socket, sockets = first("Core(s) per cluster"), first("Cluster(s)")
        if per_socket is not None and sockets is not None:
            cores = _count(per_socket * sockets)
    return _build(_join_names(list(names)), cores, first("CPU(s)"), machine)


def parse_windows_cpu(text: str, machine: str) -> HandlerOutput:
    try:
        parsed = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError) as exc:
        raise ToolFailure(_UNREADABLE) from exc
    # One processor gives an object, several give a list.
    processors = parsed if isinstance(parsed, list) else [parsed]
    if not processors or not all(isinstance(p, dict) for p in processors):
        raise ToolFailure(_UNREADABLE)

    def total(key: str) -> int | None:
        counts = [_count(p.get(key)) for p in processors]
        if any(c is None for c in counts):
            return None  # a partial sum would be a wrong number
        return _count(sum(c for c in counts if c is not None))

    return _build(
        _join_names([p.get("Name") for p in processors]),
        total("NumberOfCores"),
        total("NumberOfLogicalProcessors"),
        machine,
    )


def _powershell_path() -> str:
    """The full path, so a powershell.exe in the current folder is never run."""
    root = PureWindowsPath(os.environ.get("SystemRoot") or r"C:\Windows")
    return str(root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def _run(argv: tuple[str, ...]) -> str:
    output = run_command(argv, timeout_s=_TIMEOUT_S)
    if output.returncode == _COMMAND_NOT_FOUND:
        raise ToolUnavailable("the command is not installed")
    if output.truncated or output.returncode != 0:
        raise ToolFailure("the CPU query failed")
    return output.stdout


def collect_cpu_info(_tool_input: BaseModel) -> HandlerOutput:
    if sys.platform == "win32":
        command = (_powershell_path(), "-NoProfile", "-NonInteractive", "-Command")
        text = _run((*command, _POWERSHELL_QUERY))
        return parse_windows_cpu(text, platform.machine())
    if sys.platform.startswith("linux"):
        return parse_lscpu(_run(_LINUX_COMMAND), platform.machine())
    raise ToolUnavailable("this operating system is not supported yet")


SPEC = ToolSpec(
    name="get_cpu_info",
    description=(
        "Read the CPU model name, physical cores, logical processors (threads) and "
        "architecture of this computer. Read-only."
    ),
    kind=DataKind.STATIC,
    source="Win32_Processor" if sys.platform == "win32" else "lscpu",
    handler=collect_cpu_info,
)
