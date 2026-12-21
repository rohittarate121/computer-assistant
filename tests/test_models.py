import pytest
from pydantic import ValidationError

from computer_assistant.models import DataKind, Status, ToolResult

FAILURES = [
    Status.UNAVAILABLE,
    Status.PERMISSION_DENIED,
    Status.TIMEOUT,
    Status.ERROR,
    Status.BLOCKED,
]


def make(**overrides):
    fields = {
        "tool": "get_memory_info",
        "status": Status.OK,
        "kind": DataKind.STATIC,
        "source": "psutil",
        "data": {"total_bytes": 17179869184},
    }
    fields.update(overrides)
    return ToolResult(**fields)


def test_ok_result_with_data_is_valid():
    result = make()
    assert result.status is Status.OK
    assert result.data == {"total_bytes": 17179869184}


def test_collected_at_is_timezone_aware():
    assert make().collected_at.tzinfo is not None


def test_ok_without_data_is_rejected():
    with pytest.raises(ValidationError):
        make(data=None)


@pytest.mark.parametrize("status", FAILURES)
def test_failed_result_needs_a_reason(status):
    failed = make(status=status, data=None, reason="because")
    assert failed.reason == "because"
    with pytest.raises(ValidationError):
        make(status=status, data=None)


@pytest.mark.parametrize("status", FAILURES)
def test_failed_result_cannot_carry_data(status):
    with pytest.raises(ValidationError):
        make(status=status, reason="because")


def test_partial_must_list_missing_fields():
    with pytest.raises(ValidationError):
        make(status=Status.PARTIAL)
    partial = make(status=Status.PARTIAL, missing_fields=("slots_free",))
    assert partial.missing_fields == ("slots_free",)


def test_only_partial_may_list_missing_fields():
    with pytest.raises(ValidationError):
        make(missing_fields=("slots_free",))


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        make(username="rohit")


def test_unknown_status_is_rejected():
    with pytest.raises(ValidationError):
        make(status="mostly_ok")


def test_tool_name_cannot_be_empty():
    with pytest.raises(ValidationError):
        make(tool="")


def test_result_is_immutable():
    result = make()
    with pytest.raises(ValidationError):
        result.status = Status.ERROR


def test_ok_result_needs_a_kind():
    with pytest.raises(ValidationError):
        make(kind=None)


def test_failed_result_may_omit_kind():
    failed = make(status=Status.ERROR, data=None, kind=None, reason="because")
    assert failed.kind is None
