import pytest

from computer_assistant.models import DataKind, Status, ToolResult
from computer_assistant.tools.limits import CallLimiter, QuestionBudget
from computer_assistant.tools.registry import ToolSpec


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def spec(name="get_cpu_info", kind=DataKind.STATIC):
    return ToolSpec(name, "fake", kind, "fake", lambda _: None)


def ok(name="get_cpu_info"):
    return ToolResult(
        tool=name, status=Status.OK, kind=DataKind.STATIC, source="x", data={"a": 1}
    )


def test_limits_must_be_positive():
    with pytest.raises(ValueError):
        CallLimiter(max_runs_per_minute=0)
    with pytest.raises(ValueError):
        CallLimiter(live_min_gap_s=-1)
    with pytest.raises(ValueError):
        CallLimiter(failure_gap_s=-1)


def test_the_cache_is_bounded():
    limiter = CallLimiter(max_runs_per_minute=10_000)
    for number in range(250):
        limiter.after(spec(), str(number), ok())
    assert limiter.cache_size() <= 200


def test_clear_forgets_everything():
    limiter = CallLimiter()
    limiter.after(spec(), "{}", ok())
    limiter.clear()
    assert limiter.before(spec(), "{}").result is None


def test_blocked_results_are_never_kept():
    limiter = CallLimiter()
    blocked = ToolResult(tool="x", status=Status.BLOCKED, source="gate1", reason="no")
    limiter.after(spec(), "{}", blocked)
    assert limiter.cache_size() == 0


def test_budget_must_be_positive():
    for bad in ({"max_rounds": 0}, {"max_calls_per_round": 0}, {"deadline_s": 0}):
        with pytest.raises(ValueError):
            QuestionBudget(**bad)


def test_rounds_are_limited():
    budget = QuestionBudget(max_rounds=2)
    assert [budget.start_round() for _ in range(3)] == [True, True, False]


def test_calls_per_round_are_limited_and_reset_each_round():
    budget = QuestionBudget(max_calls_per_round=2)
    budget.start_round()
    assert [budget.allow_call() for _ in range(3)] == [True, True, False]
    budget.start_round()
    assert budget.allow_call() is True
    assert budget.calls_made == 3


def test_no_call_is_allowed_before_a_round_starts():
    assert QuestionBudget().allow_call() is False


def test_the_deadline_stops_everything():
    clock = Clock()
    budget = QuestionBudget(deadline_s=10, clock=clock)
    assert budget.start_round() is True
    clock.advance(11)
    assert budget.allow_call() is False
    assert budget.start_round() is False
