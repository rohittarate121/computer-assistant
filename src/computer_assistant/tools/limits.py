"""Limits on how much the tools may be used: reuse, a rate limit, a question budget."""

import math
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from computer_assistant.models import DataKind, Status, ToolResult
from computer_assistant.tools.registry import ToolSpec

_MAX_CACHE_ENTRIES = 200
_WINDOW_S = 60.0
_HAS_DATA = {Status.OK, Status.PARTIAL}
_FAILED = {Status.UNAVAILABLE, Status.PERMISSION_DENIED, Status.TIMEOUT, Status.ERROR}


@dataclass(frozen=True)
class Verdict:
    result: ToolResult | None = None  # reuse this earlier result
    deny_reason: str | None = None  # or refuse, for this reason


class CallLimiter:
    """Decides if a tool really needs to run again, and caps how often tools run.

    Static facts are reused for the whole session. Live facts are reused for a short
    gap. Failures are remembered briefly so a broken tool is not hammered.
    """

    def __init__(
        self,
        *,
        max_runs_per_minute: int = 30,
        live_min_gap_s: float = 5.0,
        failure_gap_s: float = 30.0,
        gap_overrides: Mapping[str, float] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_runs_per_minute < 1 or live_min_gap_s < 0 or failure_gap_s < 0:
            raise ValueError("the limits must be positive numbers")
        self._max_runs = max_runs_per_minute
        self._live_gap = live_min_gap_s
        self._failure_gap = failure_gap_s
        self._gaps = dict(gap_overrides or {})
        self._clock = clock
        self._runs: deque[float] = deque()
        self._cache: dict[str, tuple[ToolResult, float, float]] = {}

    def before(self, spec: ToolSpec, args_key: str) -> Verdict:
        now = self._clock()
        cache_key = f"{spec.name}:{args_key}"
        entry = self._cache.get(cache_key)
        if entry is not None:
            result, stored_at, ttl = entry
            if now - stored_at < ttl:
                return Verdict(result=result)
            del self._cache[cache_key]
        while self._runs and now - self._runs[0] >= _WINDOW_S:
            self._runs.popleft()
        if len(self._runs) >= self._max_runs:
            return Verdict(deny_reason="too many tools were run in the last minute")
        return Verdict()

    def after(self, spec: ToolSpec, args_key: str, result: ToolResult) -> None:
        now = self._clock()
        self._runs.append(now)
        ttl = self._ttl(spec, result)
        if ttl <= 0:
            return
        if len(self._cache) >= _MAX_CACHE_ENTRIES:
            self._cache.pop(next(iter(self._cache)))  # drop the oldest entry
        self._cache[f"{spec.name}:{args_key}"] = (result, now, ttl)

    def _ttl(self, spec: ToolSpec, result: ToolResult) -> float:
        if result.status in _HAS_DATA:
            if spec.kind is DataKind.STATIC:
                return math.inf
            return self._gaps.get(spec.name, self._live_gap)
        if result.status in _FAILED:
            return self._failure_gap
        return 0.0  # never keep blocked results

    def cache_size(self) -> int:
        return len(self._cache)

    def clear(self) -> None:
        self._cache.clear()


class QuestionBudget:
    """What one user question may spend. The agent loop makes one per question."""

    def __init__(
        self,
        *,
        max_rounds: int = 4,
        max_calls_per_round: int = 3,
        deadline_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_rounds < 1 or max_calls_per_round < 1 or deadline_s <= 0:
            raise ValueError("the budget must be positive numbers")
        self._max_rounds = max_rounds
        self._max_calls = max_calls_per_round
        self._clock = clock
        self._deadline = clock() + deadline_s
        self._rounds = 0
        self._calls_in_round = 0
        self.calls_made = 0

    def _in_time(self) -> bool:
        return self._clock() < self._deadline

    def start_round(self) -> bool:
        """Ask before each round of tool calls. False means: stop and answer now."""
        if self._rounds >= self._max_rounds or not self._in_time():
            return False
        self._rounds += 1
        self._calls_in_round = 0
        return True

    def allow_call(self) -> bool:
        """Ask before each single tool call. False means: skip it."""
        if (
            self._rounds == 0
            or self._calls_in_round >= self._max_calls
            or not self._in_time()
        ):
            return False
        self._calls_in_round += 1
        self.calls_made += 1
        return True
