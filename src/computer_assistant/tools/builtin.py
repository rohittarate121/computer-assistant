"""The tools this assistant ships with."""

from computer_assistant.collectors import cpu_info, memory_info, os_info
from computer_assistant.tools.registry import ToolRegistry, ToolSpec

BUILTIN_TOOLS: tuple[ToolSpec, ...] = (os_info.SPEC, memory_info.SPEC, cpu_info.SPEC)


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for spec in BUILTIN_TOOLS:
        registry.register(spec)
    return registry
