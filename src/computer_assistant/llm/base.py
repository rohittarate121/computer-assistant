"""The one interface every model provider follows.

The rest of the program only knows these types. A tool call is just a name: there
is no field for arguments or commands, so the model cannot send any.
"""

from enum import StrEnum
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

_TOOL_NAME = r"^[a-z_]{1,64}$"
_MAX_TEXT = 20_000
_MAX_TOOL_CALLS = 8


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolOffer(_Frozen):
    """One entry of the menu shown to the model."""

    name: str = Field(pattern=_TOOL_NAME)
    description: str = Field(min_length=1)


class ToolCall(_Frozen):
    name: str = Field(pattern=_TOOL_NAME)


class Message(_Frozen):
    role: Role
    text: str = Field(default="", max_length=_MAX_TEXT)
    tool_calls: tuple[ToolCall, ...] = ()  # only on assistant messages
    tool_name: str | None = None  # only on tool messages

    @model_validator(mode="after")
    def _check_role(self) -> Self:
        if self.tool_calls and self.role is not Role.ASSISTANT:
            raise ValueError("only the assistant can call tools")
        if (self.tool_name is not None) != (self.role is Role.TOOL):
            raise ValueError("tool messages, and only they, name a tool")
        return self


class Reply(_Frozen):
    text: str = Field(default="", max_length=_MAX_TEXT)
    tool_calls: tuple[ToolCall, ...] = Field(default=(), max_length=_MAX_TOOL_CALLS)

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.text.strip() and not self.tool_calls:
            raise ValueError("a reply needs text or a tool call")
        return self


class LLMError(Exception):
    """The model could not be reached, or its answer could not be used."""


class LLMProvider(Protocol):
    name: str
    model: str
    is_local: bool  # False means cloud consent is needed before every send

    def chat(
        self, messages: tuple[Message, ...], tools: tuple[ToolOffer, ...]
    ) -> Reply: ...
