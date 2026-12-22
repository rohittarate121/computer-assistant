from computer_assistant.models import DataKind, Status
from computer_assistant.security.consent import ConsentStore, Scope
from computer_assistant.security.policy import DEFAULT_ALLOWED_TOOLS, Policy
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.limits import CallLimiter
from computer_assistant.tools.registry import (
    HandlerOutput,
    ToolRegistry,
    ToolSpec,
    ToolTimeout,
)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class AlwaysConsent:
    def allows(self, scope, *, provider=None, model=None):
        return True


def build(kind, limiter, consent=None, handler=None):
    calls = []

    def default_handler(_):
        calls.append("run")
        return HandlerOutput(data={"run": len(calls)})

    def counting(_):
        calls.append("run")
        return handler(_)

    registry = ToolRegistry()
    use = counting if handler else default_handler
    registry.register(ToolSpec("get_cpu_info", "fake", kind, "fake", use))
    executor = ToolExecutor(
        registry, Policy(DEFAULT_ALLOWED_TOOLS), consent or AlwaysConsent(), limiter
    )
    return executor, calls


def test_static_results_are_reused_for_the_session():
    executor, calls = build(DataKind.STATIC, CallLimiter(clock=Clock()))
    first = executor.execute("get_cpu_info")
    second = executor.execute("get_cpu_info")
    assert len(calls) == 1
    assert second == first
    assert second.collected_at == first.collected_at


def test_live_results_are_reused_only_within_the_gap():
    clock = Clock()
    executor, calls = build(DataKind.LIVE, CallLimiter(live_min_gap_s=5, clock=clock))
    executor.execute("get_cpu_info")
    clock.advance(4)
    executor.execute("get_cpu_info")
    assert len(calls) == 1
    clock.advance(2)
    assert executor.execute("get_cpu_info").data == {"run": 2}


def test_a_tool_can_have_its_own_longer_gap():
    clock = Clock()
    limiter = CallLimiter(
        live_min_gap_s=5, gap_overrides={"get_cpu_info": 60}, clock=clock
    )
    executor, calls = build(DataKind.LIVE, limiter)
    executor.execute("get_cpu_info")
    clock.advance(59)
    executor.execute("get_cpu_info")
    assert len(calls) == 1
    clock.advance(2)
    executor.execute("get_cpu_info")
    assert len(calls) == 2


def test_failures_are_remembered_briefly():
    clock = Clock()

    def slow(_):
        raise ToolTimeout("the command took too long")

    executor, calls = build(DataKind.LIVE, CallLimiter(clock=clock), handler=slow)
    assert executor.execute("get_cpu_info").status is Status.TIMEOUT
    assert executor.execute("get_cpu_info").status is Status.TIMEOUT
    assert len(calls) == 1
    clock.advance(31)
    executor.execute("get_cpu_info")
    assert len(calls) == 2


def test_too_many_runs_in_a_minute_are_blocked():
    clock = Clock()
    limiter = CallLimiter(max_runs_per_minute=3, live_min_gap_s=0, clock=clock)
    executor, calls = build(DataKind.LIVE, limiter)
    for _ in range(3):
        assert executor.execute("get_cpu_info").status is Status.OK
    blocked = executor.execute("get_cpu_info")
    assert (blocked.status, blocked.source) == (Status.BLOCKED, "limits")
    assert len(calls) == 3
    clock.advance(61)
    assert executor.execute("get_cpu_info").status is Status.OK


def test_a_cached_result_cannot_outlive_consent(tmp_path):
    store = ConsentStore(tmp_path / "consent.json")
    store.grant(Scope.COMPUTER_DATA)
    executor, calls = build(DataKind.STATIC, CallLimiter(), consent=store)
    assert executor.execute("get_cpu_info").status is Status.OK
    store.revoke(Scope.COMPUTER_DATA)
    again = executor.execute("get_cpu_info")
    assert (again.status, again.source) == (Status.BLOCKED, "consent")
    assert len(calls) == 1


def test_a_crashing_limiter_blocks_the_call():
    class Broken(CallLimiter):
        def before(self, spec, args_key):
            raise RuntimeError("boom")

    executor, calls = build(DataKind.STATIC, Broken())
    result = executor.execute("get_cpu_info")
    assert (result.status, result.source) == (Status.BLOCKED, "limits")
    assert calls == []


def test_a_failure_in_bookkeeping_still_returns_the_result():
    class Sloppy(CallLimiter):
        def after(self, spec, args_key, result):
            raise RuntimeError("boom")

    executor, _ = build(DataKind.STATIC, Sloppy())
    assert executor.execute("get_cpu_info").status is Status.OK


def test_an_executor_without_an_explicit_limiter_still_has_limits():
    executor, calls = build(DataKind.STATIC, None)
    executor.execute("get_cpu_info")
    executor.execute("get_cpu_info")
    assert len(calls) == 1
