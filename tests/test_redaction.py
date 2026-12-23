from computer_assistant.models import DataKind, Status, ToolResult
from computer_assistant.security.policy import Policy
from computer_assistant.security.redaction import (
    MAX_AI_BYTES,
    AiView,
    redact_for_ai,
)
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.registry import HandlerOutput, ToolRegistry, ToolSpec

FAKE_SECRET = "FAKE-SECRET-8f3a91"
CPU_RULES = {"get_cpu_info": {"model": True, "cores": True}}


def ok_result(data, tool="get_cpu_info"):
    return ToolResult(
        tool=tool, status=Status.OK, kind=DataKind.STATIC, source="fake", data=data
    )


def assert_blocked_and_clean(view):
    assert view.status is Status.BLOCKED
    assert view.data is None
    assert FAKE_SECRET not in view.model_dump_json()


def test_listed_fields_pass_and_unlisted_fields_are_dropped():
    data = {"model": "Intel", "cores": 8, "serial": FAKE_SECRET, "username": "rohit"}
    view = redact_for_ai(ok_result(data), CPU_RULES)
    assert view.status is Status.OK
    assert view.data == {"model": "Intel", "cores": 8}
    assert FAKE_SECRET not in view.model_dump_json()


def test_unlisted_fields_inside_lists_are_dropped_too():
    rules = {"get_disks": {"disks": {"type": True, "size_bytes": True}}}
    data = {"disks": [{"type": "NVMe", "size_bytes": 5, "serial": FAKE_SECRET}]}
    view = redact_for_ai(ok_result(data, tool="get_disks"), rules)
    assert view.data == {"disks": [{"type": "NVMe", "size_bytes": 5}]}
    assert FAKE_SECRET not in view.model_dump_json()


def test_a_tool_without_rules_shares_nothing():
    view = redact_for_ai(
        ok_result({"model": "Intel", "serial": FAKE_SECRET}, tool="get_new_tool")
    )
    assert_blocked_and_clean(view)


def test_the_default_rules_share_nothing_yet():
    assert_blocked_and_clean(redact_for_ai(ok_result({"serial": FAKE_SECRET})))


def test_a_result_with_no_approved_field_is_blocked():
    view = redact_for_ai(ok_result({"serial": FAKE_SECRET}), CPU_RULES)
    assert_blocked_and_clean(view)


def test_an_allowed_field_holding_the_wrong_type_is_blocked():
    view = redact_for_ai(ok_result({"model": {"serial": FAKE_SECRET}}), CPU_RULES)
    assert_blocked_and_clean(view)


def test_invalid_rules_are_blocked():
    view = redact_for_ai(
        ok_result({"model": FAKE_SECRET}), {"get_cpu_info": {"model": "yes"}}
    )
    assert_blocked_and_clean(view)


def test_a_result_that_is_too_large_is_blocked():
    rules = {"get_cpu_info": {"items": True}}
    view = redact_for_ai(ok_result({"items": ["y" * 200] * 400}), rules)
    assert view.status is Status.BLOCKED
    assert 400 * 200 > MAX_AI_BYTES


def test_data_nested_too_deeply_is_blocked():
    deep = {"a": {"a": {"a": {"a": {"a": {"a": {"a": 1}}}}}}}
    rules = {"get_cpu_info": {"a": {"a": {"a": {"a": {"a": {"a": {"a": True}}}}}}}}
    assert redact_for_ai(ok_result(deep), rules).status is Status.BLOCKED


def test_failed_results_pass_their_status_and_reason_through():
    failed = ToolResult(
        tool="get_disks",
        status=Status.UNAVAILABLE,
        source="fake",
        reason="lsblk is not installed",
    )
    view = redact_for_ai(failed, CPU_RULES)
    assert view.status is Status.UNAVAILABLE
    assert view.reason == "lsblk is not installed"
    assert view.data is None


def test_a_crash_inside_redaction_shares_nothing():
    class Exploding(dict):
        def get(self, key, default=None):
            raise RuntimeError("boom")

    assert_blocked_and_clean(
        redact_for_ai(ok_result({"model": FAKE_SECRET}), Exploding())
    )


def test_something_that_is_not_a_tool_result_is_blocked():
    view = redact_for_ai("not a result", CPU_RULES)
    assert view.status is Status.BLOCKED
    assert view.tool == "unknown"


def test_the_ai_view_leaves_out_internal_fields():
    assert "source" not in AiView.model_fields


def test_a_secret_in_tool_output_never_reaches_the_ai_view(consent):
    def handler(_):
        return HandlerOutput(data={"model": "Intel", "cores": 8, "serial": FAKE_SECRET})

    registry = ToolRegistry()
    registry.register(
        ToolSpec("get_cpu_info", "fake", DataKind.STATIC, "fake", handler)
    )
    executor = ToolExecutor(registry, Policy(frozenset({"get_cpu_info"})), consent)

    result = executor.execute("get_cpu_info")
    assert (
        FAKE_SECRET in result.model_dump_json()
    )  # the raw result does hold the secret
    view = redact_for_ai(result, CPU_RULES)
    assert FAKE_SECRET not in view.model_dump_json()
    assert FAKE_SECRET not in repr(view)
