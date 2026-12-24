"""Operating system facts. No command is run: we use Python's platform module and,
on Linux, the standard /etc/os-release file. The computer's name is never read."""

import platform
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from computer_assistant.models import DataKind
from computer_assistant.tools.registry import HandlerOutput, ToolSpec, ToolUnavailable

_OS_RELEASE_PATHS = (Path("/etc/os-release"), Path("/usr/lib/os-release"))
_MAX_FILE_BYTES = 65_536
_KEY = re.compile(r"^[A-Z0-9_]+$")
_WINDOWS_EDITIONS = {
    "Professional": "Pro",
    "ProfessionalWorkstation": "Pro for Workstations",
    "Core": "Home",
    "CoreSingleLanguage": "Home Single Language",
    "Enterprise": "Enterprise",
    "Education": "Education",
    "IoTEnterprise": "IoT Enterprise",
}


class OsInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system: Literal["Windows", "Linux"]
    name: str
    version: str | None = None
    architecture: str | None = None
    kernel: str | None = None


def parse_os_release(text: str) -> dict[str, str]:
    """Read the KEY=value lines of an os-release file."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        value = raw.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if _KEY.match(key.strip()):
            values[key.strip()] = value
    return values


def linux_info(
    os_release: Mapping[str, str] | None, kernel: str, machine: str
) -> HandlerOutput:
    release = os_release or {}
    name = release.get("PRETTY_NAME") or release.get("NAME")
    info = OsInfo(
        system="Linux",
        name=name or "Linux",
        version=release.get("VERSION_ID") or None,
        architecture=machine or None,
        kernel=kernel or None,
    )
    missing = () if name else ("distribution",)
    return HandlerOutput(
        data=info.model_dump(exclude_none=True), missing_fields=missing
    )


def windows_info(
    version: tuple[int, int, int], edition: str | None, machine: str
) -> HandlerOutput:
    major, minor, build = version
    if major == 10:
        base = "Windows 11" if build >= 22000 else "Windows 10"
    else:
        base = f"Windows {major}.{minor}"
    label = _WINDOWS_EDITIONS.get(edition or "", edition)
    info = OsInfo(
        system="Windows",
        name=f"{base} {label}" if label else base,
        version=f"{major}.{minor}.{build}",
        architecture=machine or None,
    )
    return HandlerOutput(data=info.model_dump(exclude_none=True))


def _read_os_release() -> dict[str, str] | None:
    for path in _OS_RELEASE_PATHS:
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                continue
            return parse_os_release(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return None


def collect_os_info(_tool_input: BaseModel) -> HandlerOutput:
    if sys.platform == "win32":
        win = sys.getwindowsversion()
        edition = platform.win32_edition() or None
        return windows_info(
            (win.major, win.minor, win.build), edition, platform.machine()
        )
    if sys.platform.startswith("linux"):
        return linux_info(_read_os_release(), platform.release(), platform.machine())
    raise ToolUnavailable("this operating system is not supported yet")


SPEC = ToolSpec(
    name="get_os_info",
    description=(
        "Read the operating system name and version and the CPU architecture of this "
        "computer. Read-only."
    ),
    kind=DataKind.STATIC,
    source="platform",
    handler=collect_os_info,
)
