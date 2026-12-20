"""Gate 1: decides whether a requested tool may run. It fails closed."""

import logging
from dataclasses import dataclass
from typing import Self

log = logging.getLogger(__name__)

DEFAULT_ALLOWED_TOOLS = frozenset(
    {
        "get_os_info",
        "get_cpu_info",
        "get_memory_info",
        "get_memory_slots",
        "get_disks",
        "get_gpu_info",
        "get_battery_info",
        "get_board_info",
    }
)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str

    @classmethod
    def allow(cls) -> Self:
        return cls(allowed=True, reason="allowed by policy")

    @classmethod
    def deny(cls, reason: str) -> Self:
        return cls(allowed=False, reason=reason)


class Policy:
    """The rules. A tool can only run if its exact name is listed here."""

    def __init__(self, allowed_tools: frozenset[str]) -> None:
        self._allowed_tools = allowed_tools

    def authorize(self, tool_name: object) -> Decision:
        if not isinstance(tool_name, str) or not tool_name:
            return Decision.deny("the tool name is not valid")
        if tool_name not in self._allowed_tools:
            return Decision.deny("the tool is not on the allow-list")
        return Decision.allow()


def default_policy() -> Policy:
    return Policy(DEFAULT_ALLOWED_TOOLS)


def check_gate1(policy: Policy, tool_name: object) -> Decision:
    """Ask the policy, and fail closed: only a clear, exact "allow" gets through."""
    try:
        decision = policy.authorize(tool_name)
    except Exception:
        log.exception("policy check crashed; denying")
        return Decision.deny("the security check failed")
    if not isinstance(decision, Decision):
        log.error("policy returned an unexpected value; denying")
        return Decision.deny("the security check failed")
    if decision.allowed is True:
        return Decision.allow()
    return Decision.deny(decision.reason)
