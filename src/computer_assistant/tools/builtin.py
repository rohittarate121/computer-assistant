"""The tools this assistant ships with."""

from computer_assistant.collectors import (
    cpu_info,
    disk_info,
    memory_info,
    memory_slots,
    os_info,
)
from computer_assistant.tools.registry import ToolRegistry, ToolSpec

BUILTIN_TOOLS: tuple[ToolSpec, ...] = (
    os_info.SPEC,
    cpu_info.SPEC,
    memory_info.SPEC,
    memory_slots.SPEC,
    disk_info.SPEC,
)


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for spec in BUILTIN_TOOLS:
        registry.register(spec)
    return registry
