"""The tool executor: the single door every tool call goes through."""

import logging

from pydantic import BaseModel

from computer_assistant.models import Status, ToolResult
from computer_assistant.security.consent import ConsentChecker, Scope
from computer_assistant.security.policy import Policy, check_gate1
from computer_assistant.tools.limits import CallLimiter
from computer_assistant.tools.registry import (
    HandlerOutput,
    ToolFailure,
    ToolRegistry,
    ToolSpec,
)

log = logging.getLogger(__name__)

_UNKNOWN = "unknown"
_NO_CONSENT = "permission to read computer information has not been given"
_LIMITS_FAILED = "the usage limits could not be checked"


def _failure(tool: str, status: Status, reason: str, source: str) -> ToolResult:
    return ToolResult(tool=tool, status=status, source=source, reason=reason)


def _validate_arguments(spec: ToolSpec, arguments: object) -> BaseModel:
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise TypeError("arguments must be an object")
    return spec.input_model.model_validate(arguments)


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: Policy,
        consent: ConsentChecker,
        limiter: CallLimiter | None = None,
    ) -> None:
        self._registry = registry
        self._policy = policy
        self._consent = consent
        self._limiter = limiter if limiter is not None else CallLimiter()

    def execute(self, tool_name: object, arguments: object = None) -> ToolResult:
        """Run a tool request. This never raises: every outcome is a ToolResult."""
        try:
            return self._execute(tool_name, arguments)
        except Exception:
            log.exception("executor failed unexpectedly")
            return _failure(
                _UNKNOWN, Status.ERROR, "the request could not be processed", "executor"
            )

    def _execute(self, tool_name: object, arguments: object) -> ToolResult:
        decision = check_gate1(self._policy, tool_name)
        if not decision.allowed:
            return _failure(_UNKNOWN, Status.BLOCKED, decision.reason, "gate1")
        name = str(tool_name)  # Gate 1 only lets plain strings through
        if not self._consent_given():
            return _failure(name, Status.BLOCKED, _NO_CONSENT, "consent")
        spec = self._registry.get(name)
        if spec is None:
            return _failure(
                name, Status.UNAVAILABLE, "this tool is not available here", "registry"
            )
        try:
            tool_input = _validate_arguments(spec, arguments)
        except (TypeError, ValueError):  # pydantic's ValidationError is a ValueError
            return _failure(
                name, Status.BLOCKED, "the tool input is not valid", "validation"
            )
        args_key = tool_input.model_dump_json()
        try:
            verdict = self._limiter.before(spec, args_key)
        except Exception:
            log.exception("limit check crashed; denying")
            return _failure(name, Status.BLOCKED, _LIMITS_FAILED, "limits")
        if verdict.result is not None:
            return verdict.result
        if verdict.deny_reason is not None:
            return _failure(name, Status.BLOCKED, verdict.deny_reason, "limits")
        result = self._run(spec, tool_input)
        try:
            self._limiter.after(spec, args_key, result)
        except Exception:
            log.exception("limit bookkeeping failed; the result is still returned")
        return result

    def _consent_given(self) -> bool:
        try:
            return self._consent.allows(Scope.COMPUTER_DATA) is True
        except Exception:
            log.exception("consent check crashed; denying")
            return False

    def _run(self, spec: ToolSpec, tool_input: BaseModel) -> ToolResult:
        try:
            output = spec.handler(tool_input)
            if not isinstance(output, HandlerOutput):
                raise TypeError("a handler must return HandlerOutput")
            return ToolResult(
                tool=spec.name,
                status=Status.PARTIAL if output.missing_fields else Status.OK,
                kind=spec.kind,
                source=spec.source,
                data=output.data,
                missing_fields=output.missing_fields,
            )
        except ToolFailure as failure:
            return _failure(spec.name, failure.status, failure.reason, spec.source)
        except Exception:
            log.exception("tool %s failed unexpectedly", spec.name)
            return _failure(
                spec.name, Status.ERROR, "the tool failed unexpectedly", spec.source
            )
