"""Memory facts: total, available and percentage used. No command is run: we ask
psutil, which reads these numbers from the operating system."""

import psutil
from pydantic import BaseModel, ConfigDict, Field

from computer_assistant.models import DataKind
from computer_assistant.tools.registry import HandlerOutput, ToolFailure, ToolSpec

_GIB = 1024**3
_UNREADABLE = "the memory information could not be read"


class MemoryInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    usable_gb: float = Field(gt=0)
    available_gb: float | None = Field(default=None, ge=0)
    used_percent: float | None = Field(default=None, ge=0, le=100)


def memory_facts(total: int, available: int) -> HandlerOutput:
    """Turn two byte counts into facts. Impossible numbers are never shown."""
    if total <= 0:
        raise ToolFailure(_UNREADABLE)
    sensible = 0 <= available <= total
    info = MemoryInfo(
        usable_gb=round(total / _GIB, 1),
        available_gb=round(available / _GIB, 1) if sensible else None,
        used_percent=round((total - available) * 100 / total, 1) if sensible else None,
    )
    missing = () if sensible else ("available_gb", "used_percent")
    return HandlerOutput(
        data=info.model_dump(exclude_none=True), missing_fields=missing
    )


def collect_memory_info(_tool_input: BaseModel) -> HandlerOutput:
    try:
        memory = psutil.virtual_memory()
    except (OSError, RuntimeError, psutil.Error) as exc:
        raise ToolFailure(_UNREADABLE) from exc
    return memory_facts(memory.total, memory.available)


SPEC = ToolSpec(
    name="get_memory_info",
    description=(
        "Read how much memory (RAM) this computer can use, how much is available "
        "now and the percentage in use. Read-only."
    ),
    kind=DataKind.LIVE,
    source="psutil",
    handler=collect_memory_info,
)
