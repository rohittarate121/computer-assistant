import json
import os
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from computer_assistant.audit import AuditedExecutor, AuditEvent, AuditLog, EventType
from computer_assistant.models import DataKind, Status
from computer_assistant.security.policy import Policy
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.registry import HandlerOutput, ToolRegistry, ToolSpec

FAKE_SECRET = "FAKE-SECRET-8f3a91"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "audit.jsonl"


@pytest.fixture
def audit(path):
    return AuditLog(path)


def event(**overrides):
    fields = {"event": EventType.TOOL_CALL, "tool": "get_cpu_info", "status": Status.OK}
    fields.update(overrides)
    return AuditEvent(**fields)


def test_an_event_can_be_recorded_and_read_back(audit):
    assert audit.record(event(duration_ms=12, source="psutil")) is True
    (stored,) = audit.read()
    assert stored.tool == "get_cpu_info"
    assert stored.status is Status.OK
    assert stored.duration_ms == 12


def test_each_event_is_one_line_of_json(audit, path):
    audit.record(event())
    audit.record(event(tool="get_disks"))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert set(json.loads(lines[0])) == {
        "ts",
        "event",
        "tool",
        "status",
        "source",
        "duration_ms",
        "detail",
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"tool": "has spaces"},
        {"tool": "x" * 65},
        {"source": "a;b"},
        {"detail": "multi\nline"},
        {"duration_ms": -1},
        {"message": "free text"},
    ],
)
def test_free_text_cannot_enter_the_log(bad):
    with pytest.raises(ValidationError):
        event(**bad)


def test_recording_never_raises(path):
    path.mkdir()
    assert AuditLog(path).record(event()) is False


def test_old_events_and_damaged_lines_are_pruned(audit, path):
    now = datetime(2026, 12, 22, tzinfo=UTC)
    audit.record(event(ts=now - timedelta(days=40), tool="get_old"))
    audit.record(event(ts=now - timedelta(days=5), tool="get_recent"))
    with path.open("a", encoding="utf-8") as handle:
        handle.write("this line is damaged\n")
    assert audit.prune(now=now) == 2
    assert [e.tool for e in audit.read()] == ["get_recent"]


def test_the_log_is_capped_to_its_newest_lines(path):
    audit = AuditLog(path, max_lines=3)
    for number in range(6):
        audit.record(event(tool=f"get_{number}"))
    audit.prune()
    assert [e.tool for e in audit.read()] == ["get_3", "get_4", "get_5"]


def test_damaged_lines_are_skipped_when_reading(audit, path):
    audit.record(event())
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{broken\n")
    assert len(audit.read()) == 1


@pytest.mark.skipif(
    os.name != "posix", reason="file permissions work differently on Windows"
)
def test_the_file_is_private_to_the_user(audit, path):
    audit.record(event())
    assert path.stat().st_mode & 0o777 == 0o600


class AlwaysConsent:
    def allows(self, scope, *, provider=None, model=None):
        return True


def audited(audit, handler):
    registry = ToolRegistry()
    registry.register(
        ToolSpec("get_cpu_info", "fake", DataKind.STATIC, "my fake source", handler)
    )
    inner = ToolExecutor(registry, Policy(frozenset({"get_cpu_info"})), AlwaysConsent())
    return AuditedExecutor(inner, audit), inner


def test_tool_calls_are_recorded_without_any_data(audit, path):
    def handler(_):
        return HandlerOutput(data={"model": "Intel", "serial": FAKE_SECRET})

    executor, _ = audited(audit, handler)
    result = executor.execute("get_cpu_info")
    assert result.status is Status.OK
    (stored,) = audit.read()
    assert (stored.tool, stored.status) == ("get_cpu_info", Status.OK)
    assert stored.source == "my_fake_source"
    assert stored.duration_ms >= 0
    text = path.read_text(encoding="utf-8")
    assert FAKE_SECRET not in text
    assert "Intel" not in text


def test_blocked_requests_are_recorded_too(audit):
    executor, _ = audited(audit, lambda _: HandlerOutput(data={"a": 1}))
    result = executor.execute("run_shell")
    assert result.status is Status.BLOCKED
    (stored,) = audit.read()
    assert (stored.tool, stored.status, stored.source) == (
        "unknown",
        Status.BLOCKED,
        "gate1",
    )


def test_the_result_is_the_same_as_without_auditing(audit):
    executor, inner = audited(audit, lambda _: HandlerOutput(data={"a": 1}))
    wrapped = executor.execute("get_cpu_info")
    plain = inner.execute("get_cpu_info")
    ignore = {"collected_at"}
    assert wrapped.model_dump(exclude=ignore) == plain.model_dump(exclude=ignore)


def test_a_broken_audit_log_does_not_change_the_result(path):
    path.mkdir()
    executor, _ = audited(AuditLog(path), lambda _: HandlerOutput(data={"a": 1}))
    assert executor.execute("get_cpu_info").status is Status.OK
