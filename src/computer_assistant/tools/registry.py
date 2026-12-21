"""What a tool is, and the registry that holds them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from computer_assistant.models import DataKind, Status


class NoArguments(BaseModel):
    """Input model for tools that take no arguments. Extra fields are rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolFailure(Exception):
    """A tool could not produce data. Its reason is shown to the user and the AI."""

    status = Status.ERROR

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ToolUnavailable(ToolFailure):
    status = Status.UNAVAILABLE


class ToolPermissionDenied(ToolFailure):
    status = Status.PERMISSION_DENIED


class ToolTimeout(ToolFailure):
    status = Status.TIMEOUT


@dataclass(frozen=True)
class HandlerOutput:
    data: dict[str, Any]
    missing_fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    kind: DataKind
    source: str
    handler: Callable[[BaseModel], HandlerOutput]
    input_model: type[BaseModel] = NoArguments


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"tool already registered: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)
