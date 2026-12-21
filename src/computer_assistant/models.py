"""Typed results returned by every tool.

A result can only be built in a consistent state: "ok" always carries data, and
every failure carries a reason and no data. This keeps the assistant honest.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Status(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    PERMISSION_DENIED = "permission_denied"
    TIMEOUT = "timeout"
    ERROR = "error"
    BLOCKED = "blocked"


class DataKind(StrEnum):
    STATIC = "static"
    LIVE = "live"


_CARRIES_DATA = {Status.OK, Status.PARTIAL}


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool: str = Field(min_length=1)
    status: Status
    kind: DataKind | None = None
    source: str = Field(min_length=1)
    data: dict[str, Any] | None = None
    reason: str | None = None
    missing_fields: tuple[str, ...] = ()
    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.status in _CARRIES_DATA:
            if self.data is None:
                raise ValueError("ok and partial results must carry data")
            if self.kind is None:
                raise ValueError(
                    "ok and partial results must say if data is static or live"
                )
        else:
            if self.data is not None:
                raise ValueError("a failed result must not carry data")
            if not self.reason:
                raise ValueError("a failed result needs a reason")
        if self.status is Status.PARTIAL and not self.missing_fields:
            raise ValueError("a partial result must list its missing fields")
        if self.status is not Status.PARTIAL and self.missing_fields:
            raise ValueError("only a partial result may list missing fields")
        return self
