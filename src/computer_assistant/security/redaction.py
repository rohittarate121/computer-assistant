"""Gate 2: decides what the AI may see. Only fields on the allow-list get through.

The code walks the RULES, never the data, so a field nobody listed is never even
looked at. If anything goes wrong, the AI is shown a "blocked" view and no data.
"""

import logging
import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ConfigDict

from computer_assistant.models import DataKind, Status, ToolResult

log = logging.getLogger(__name__)

# For each tool: which fields may reach the AI. True means "send this value", and a
# dict means "send only the listed fields inside it". A tool that is not listed here
# sends nothing, so a new tool stays private until its fields are reviewed and added.
SAFE_FIELDS: Mapping[str, Any] = MappingProxyType({})

MAX_AI_BYTES = 32_768
MAX_TEXT_CHARS = 200
_MAX_DEPTH = 5
_DROPPED = {"Cc", "Cf", "Cs", "Co", "Cn"}  # control, invisible, unassigned characters
_LINE_BREAKS = {"Zl", "Zp"}
_SPACES = re.compile(r" {2,}")
_SCALARS = (str, int, float, bool, type(None))
_BLOCKED_REASON = "the result could not be shared safely"


class RedactionError(Exception):
    """The data could not be made safe to share."""


class AiView(BaseModel):
    """The only shape of a result that may be given to an AI model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tool: str
    status: Status
    kind: DataKind | None = None
    data: dict[str, Any] | None = None
    reason: str | None = None
    missing_fields: tuple[str, ...] = ()
    collected_at: datetime


def _clean_text(value: str) -> str:
    """Make free text safe to show an AI: one line, no hidden characters, short."""
    kept = []
    for char in value:
        category = unicodedata.category(char)
        if char in "\r\n\t" or category in _LINE_BREAKS:
            kept.append(" ")
        elif category not in _DROPPED:
            kept.append(char)
    text = _SPACES.sub(" ", "".join(kept)).strip()
    if len(text) > MAX_TEXT_CHARS:
        return text[: MAX_TEXT_CHARS - 3] + "..."
    return text


def _keep(value: object, rule: object, depth: int) -> object:
    if depth > _MAX_DEPTH:
        raise RedactionError("data is nested too deeply")
    if rule is True:
        if isinstance(value, str):
            return _clean_text(value)
        if isinstance(value, _SCALARS):
            return value
        if isinstance(value, list) and all(
            isinstance(item, _SCALARS) for item in value
        ):
            return [
                _clean_text(item) if isinstance(item, str) else item for item in value
            ]
        raise RedactionError("an allowed field holds an unexpected type")
    if isinstance(rule, Mapping):
        if isinstance(value, Mapping):
            return _filter_mapping(value, rule, depth + 1)
        if isinstance(value, list):
            return [_keep(item, rule, depth + 1) for item in value]
        raise RedactionError("an allowed section holds an unexpected type")
    raise RedactionError("the rules are invalid")


def _filter_mapping(
    value: Mapping[str, Any], rules: Mapping[str, Any], depth: int
) -> dict[str, Any]:
    kept: dict[str, Any] = {}
    for key, rule in rules.items():  # walk the rules, never the data
        if rule is False or key not in value:
            continue
        kept[key] = _keep(value[key], rule, depth)
    return kept


def _redact(result: ToolResult, rules: Mapping[str, Any]) -> AiView:
    data = None
    if result.data is not None:
        data = _filter_mapping(result.data, rules.get(result.tool, {}), 0)
        if result.data and not data:
            raise RedactionError("no field of this result is approved for sharing")
    view = AiView(
        tool=result.tool,
        status=result.status,
        kind=result.kind,
        data=data,
        reason=None if result.reason is None else _clean_text(result.reason),
        missing_fields=tuple(_clean_text(name) for name in result.missing_fields),
        collected_at=result.collected_at,
    )
    if len(view.model_dump_json()) > MAX_AI_BYTES:
        raise RedactionError("the result is too large to share")
    return view


def redact_for_ai(result: ToolResult, rules: Mapping[str, Any] | None = None) -> AiView:
    """Build the AI's view of a result. Never raises: on any problem, share nothing."""
    try:
        return _redact(result, SAFE_FIELDS if rules is None else rules)
    except Exception:
        log.exception("redaction failed; sharing nothing")
        is_result = isinstance(result, ToolResult)
        return AiView(
            tool=result.tool if is_result else "unknown",
            status=Status.BLOCKED,
            reason=_BLOCKED_REASON,
            collected_at=result.collected_at if is_result else datetime.now(UTC),
        )
