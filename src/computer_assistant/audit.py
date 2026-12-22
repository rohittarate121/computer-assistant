"""The audit log: a private, metadata-only record of what the assistant did.

It never holds messages, tool data or free text. Every field is a number, a date,
an enum value or a short identifier.
"""

import logging
import os
import re
import threading
import time
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from computer_assistant.models import Status, ToolResult
from computer_assistant.paths import app_dir
from computer_assistant.tools.executor import ToolExecutor

log = logging.getLogger(__name__)

_IDENT = r"^[A-Za-z0-9_.:-]{1,64}$"
_NOT_IDENT = re.compile(r"[^A-Za-z0-9_.:-]")


class EventType(StrEnum):
    TOOL_CALL = "tool_call"
    CONSENT_CHANGE = "consent_change"
    CLOUD_SEND = "cloud_send"


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    event: EventType
    tool: str | None = Field(default=None, pattern=_IDENT)
    status: Status | None = None
    source: str | None = Field(default=None, pattern=_IDENT)
    duration_ms: int | None = Field(default=None, ge=0)
    detail: str | None = Field(default=None, pattern=_IDENT)


def default_audit_path() -> Path:
    return app_dir() / "audit.jsonl"


class AuditLog:
    def __init__(
        self, path: Path, retention_days: int = 30, max_lines: int = 10_000
    ) -> None:
        self._path = path
        self._retention = timedelta(days=retention_days)
        self._max_lines = max_lines
        self._lock = threading.Lock()

    def record(self, event: AuditEvent) -> bool:
        """Append one event. Never raises: returns False if it could not be saved."""
        try:
            line = event.model_dump_json() + "\n"
            with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line)
            return True
        except Exception:
            log.exception("the audit log could not be written")
            return False

    def read(self) -> list[AuditEvent]:
        """All valid events, oldest first. Damaged lines are skipped."""
        with self._lock:
            lines = self._read_lines()
        events = []
        for line in lines:
            try:
                events.append(AuditEvent.model_validate_json(line))
            except ValidationError:
                continue
        return events

    def prune(self, now: datetime | None = None) -> int:
        """Drop events past the retention period, damaged lines, and the oldest
        events beyond the size cap. Never raises. Returns how many lines went."""
        cutoff = (now or datetime.now(UTC)) - self._retention
        try:
            with self._lock:
                lines = self._read_lines()
                kept = []
                for line in lines:
                    try:
                        event = AuditEvent.model_validate_json(line)
                    except ValidationError:
                        continue
                    if event.ts >= cutoff:
                        kept.append(line)
                kept = kept[-self._max_lines :]
                if kept != lines:
                    self._rewrite(kept)
                return len(lines) - len(kept)
        except Exception:
            log.exception("the audit log could not be pruned")
            return 0

    def _read_lines(self) -> list[str]:
        try:
            return self._path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            log.warning("the audit log could not be read")
            return []

    def _rewrite(self, lines: list[str]) -> None:
        temp = self._path.with_name(self._path.name + ".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
        os.replace(temp, self._path)


def _ident(value: str | None) -> str | None:
    return _NOT_IDENT.sub("_", value)[:64] if value else None


class AuditedExecutor:
    """Runs tools through the executor and records what happened: no data, no text."""

    def __init__(self, executor: ToolExecutor, audit: AuditLog) -> None:
        self._executor = executor
        self._audit = audit

    def execute(self, tool_name: object, arguments: object = None) -> ToolResult:
        start = time.monotonic()
        result = self._executor.execute(tool_name, arguments)
        try:
            saved = self._audit.record(
                AuditEvent(
                    event=EventType.TOOL_CALL,
                    tool=_ident(result.tool),
                    status=result.status,
                    source=_ident(result.source),
                    duration_ms=int((time.monotonic() - start) * 1000),
                )
            )
            if not saved:
                log.warning("a tool call could not be recorded in the audit log")
        except Exception:
            log.exception("a tool call could not be recorded in the audit log")
        return result
