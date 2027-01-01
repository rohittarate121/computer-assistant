"""The command line. This is the only module that prints."""

import argparse
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TextIO

from computer_assistant.advice.ram import ram_advice, sampled_advice
from computer_assistant.agent import Answer, ask
from computer_assistant.audit import AuditedExecutor, AuditLog, default_audit_path
from computer_assistant.evaluation import CASES, run_case
from computer_assistant.grounding import claims_an_action
from computer_assistant.history import History
from computer_assistant.llm.base import LLMError, Reply, Role, ToolCall, ToolOffer
from computer_assistant.llm.fake import FakeLLM
from computer_assistant.llm.ollama import DEFAULT_MODEL, OllamaLLM
from computer_assistant.logging_setup import configure_logging
from computer_assistant.models import Status, ToolResult
from computer_assistant.paths import ensure_app_dir
from computer_assistant.security.consent import (
    ConsentError,
    ConsentStore,
    Scope,
    default_consent_path,
)
from computer_assistant.security.field_rules import SAFE_FIELDS
from computer_assistant.security.policy import default_policy
from computer_assistant.security.redaction import redact_for_ai
from computer_assistant.tools.builtin import BUILTIN_TOOLS, build_registry
from computer_assistant.tools.executor import ToolExecutor
from computer_assistant.tools.limits import CallLimiter, QuestionBudget

_MAX_QUESTION_CHARS = 2000
_CHAT_HELP = "Commands: /privacy, /forget, /refresh, /exit"
_NEED_CONSENT = (
    "I do not have permission yet. Run: python -m computer_assistant consent grant"
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="computer-assistant",
        description="A safe, read-only assistant for facts about your computer.",
    )
    parser.add_argument(
        "--debug", action="store_true", help="show detailed (cleaned) logs"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    consent = commands.add_parser(
        "consent", help="see or change what the assistant may do"
    )
    consent.add_argument("action", choices=["status", "grant", "revoke"])
    specs = commands.add_parser(
        "specs", help="show facts about this computer (no AI involved)"
    )
    specs.add_argument(
        "--ai-view", action="store_true", help="also show what an AI may see"
    )
    ram = commands.add_parser("ram", help="memory advice from fixed rules (no AI)")
    ram.add_argument(
        "--minutes", type=int, help="measure for 1 to 30 minutes, not just once"
    )
    commands.add_parser("demo", help="watch the agent loop with a pretend AI model")
    asking = commands.add_parser("ask", help="ask a local AI model (needs Ollama)")
    asking.add_argument("question")
    asking.add_argument(
        "--model", default=DEFAULT_MODEL, help="a downloaded Ollama model"
    )
    chat = commands.add_parser("chat", help="chat with a local AI model (needs Ollama)")
    chat.add_argument(
        "--model", default=DEFAULT_MODEL, help="a downloaded Ollama model"
    )

    evaluate = commands.add_parser(
        "eval", help="score a local model on fixed questions"
    )
    evaluate.add_argument(
        "--show-all", action="store_true", help="print passing answers too"
    )

    evaluate.add_argument(
        "--model", default=DEFAULT_MODEL, help="a downloaded Ollama model"
    )
    evaluate.add_argument(
        "--category", choices=sorted({case.category for case in CASES})
    )
    return parser


def _indent(text: str) -> str:
    return "\n".join("  " + line for line in text.splitlines())


def _describe(rules: Mapping[str, Any]) -> str:
    """List field names, including the ones inside a section."""
    return ", ".join(
        name if rule is True else f"{name} ({_describe(rule)})"
        for name, rule in rules.items()
    )


def _consent(
    action: str, store: ConsentStore, input_fn: Callable[[str], str], out: TextIO
) -> int:
    try:
        if action == "status":
            allowed = store.allows(Scope.COMPUTER_DATA)
            state = "allowed" if allowed else "not allowed"
            print(f"Reading facts about this computer: {state}", file=out)
            print("Sending anything to a cloud AI: not available yet", file=out)
            return 0
        if action == "revoke":
            store.revoke_all()
            print("All permissions were removed.", file=out)
            return 0
        print("If you allow this, the assistant may read these facts:", file=out)
        for spec in BUILTIN_TOOLS:
            fields = _describe(SAFE_FIELDS.get(spec.name, {}))
            print(f"  - {spec.name}: {fields}", file=out)
        print("Nothing is sent anywhere and nothing is changed.", file=out)
        print("You can remove this permission at any time.", file=out)
        if input_fn('Type "yes" to allow: ').strip().lower() != "yes":
            print("Nothing was changed.", file=out)
            return 1
        store.grant(Scope.COMPUTER_DATA)
        print("Allowed.", file=out)
        return 0
    except ConsentError:
        print(
            "Your choice could not be saved. Reading stays blocked until it can be.",
            file=out,
        )
        return 1


def _show(result: ToolResult, ai_view: bool, out: TextIO) -> None:
    print(f"{result.tool}: {result.status.value}", file=out)
    if result.reason:
        print(f"  reason: {result.reason}", file=out)
    if result.data is not None:
        print(_indent(json.dumps(result.data, indent=2, default=str)), file=out)
    if result.missing_fields:
        print(f"  missing: {', '.join(result.missing_fields)}", file=out)
    if ai_view:
        view = redact_for_ai(result)
        print("  what an AI would see:", file=out)
        print(
            _indent(view.model_dump_json(indent=2, exclude={"collected_at"})), file=out
        )


def _executor(
    store: ConsentStore, limiter: CallLimiter | None = None
) -> AuditedExecutor:
    audit = AuditLog(default_audit_path())
    audit.prune()
    return AuditedExecutor(
        ToolExecutor(build_registry(), default_policy(), store, limiter), audit
    )


def _ram(store: ConsentStore, minutes: int | None, out: TextIO) -> int:
    if not store.allows(Scope.COMPUTER_DATA):
        print(_NEED_CONSENT, file=out)
        return 1
    executor = _executor(store)
    if minutes is not None:
        return _ram_over_time(executor, minutes, out)
    memory = executor.execute("get_memory_info")
    slots = executor.execute("get_memory_slots")
    # Advice is built from the AI view, so it only uses approved fields.
    advice = ram_advice(redact_for_ai(memory).data, redact_for_ai(slots).data)
    for line in advice.lines:
        print(line, file=out)
    return 0 if memory.status in (Status.OK, Status.PARTIAL) else 1


def _ram_over_time(executor: AuditedExecutor, minutes: int, out: TextIO) -> int:
    """Read memory use every few seconds, then give one verdict. Nothing is stored."""
    if not 1 <= minutes <= 30:
        print("Choose 1 to 30 minutes.", file=out)
        return 2
    gap_s = 10  # longer than the 5 seconds in which a reading is reused
    count = minutes * 60 // gap_s
    print(f"Reading memory every {gap_s} seconds, {count} times.", file=out)
    print("Use your computer as usual. Ctrl+C stops early.", file=out)
    print(f"A loaded AI model counts too: ollama stop {DEFAULT_MODEL}", file=out)
    percents: list[float] = []
    try:
        for number in range(1, count + 1):
            if number > 1:
                time.sleep(gap_s)
            data = redact_for_ai(executor.execute("get_memory_info")).data or {}
            if (used := data.get("used_percent")) is not None:
                percents.append(used)
                print(f"  {number}/{count}: {used}% in use", file=out, flush=True)
    except KeyboardInterrupt:
        print("Stopped early.", file=out)
    slots = redact_for_ai(executor.execute("get_memory_slots")).data
    for line in sampled_advice(percents, slots):
        print(line, file=out)
    return 0 if percents else 1


def _printable(text: str) -> str:
    """Remove control characters, so model text cannot play tricks on the terminal."""
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


def _offers() -> tuple[ToolOffer, ...]:
    return tuple(
        ToolOffer(name=s.name, description=s.description) for s in BUILTIN_TOOLS
    )


def _ask(question: str, model: str, store: ConsentStore, out: TextIO) -> int:
    if not store.allows(Scope.COMPUTER_DATA):
        print(_NEED_CONSENT, file=out)
        return 1
    try:
        llm = OllamaLLM(model)
    except LLMError as exc:
        print(exc, file=out)
        return 1
    print("Thinking. A local model can take a few minutes.", file=out, flush=True)
    budget = QuestionBudget(deadline_s=300.0)  # local models are slow
    answer = ask(question, llm, _executor(store), _offers(), budget)
    _print_answer(answer, out)
    return 1 if answer.error else 0


def _print_answer(answer: Answer, out: TextIO) -> None:
    if answer.memory_lines:
        print("\nMemory facts (read by code, not by the AI):", file=out)
        for line in answer.memory_lines:
            print(f"  {line}", file=out)
    if answer.rule_check:
        print("\nRule check (worked out by code, this decides):", file=out)
        for line in answer.rule_check:
            print(f"  {line}", file=out)
        print("\nAI explanation (it can be wrong):", file=out)
    print(_printable(answer.text), file=out)
    if claims_an_action(answer.text):
        print(
            "\nWARNING: this assistant is read-only. It has changed nothing.", file=out
        )
    if answer.unverified:
        figures = ", ".join(answer.unverified)
        print(f"\nWARNING: not found in your computer's facts: {figures}", file=out)
    if answer.error:
        print(f"Reason: {answer.error}", file=out)
    print(f"Evidence: {'; '.join(answer.evidence) or 'no tools were used'}", file=out)


def _privacy(model: str, out: TextIO) -> None:
    print(f"The model ({model}) runs on this computer through Ollama.", file=out)
    print("It may be given these facts:", file=out)
    for spec in BUILTIN_TOOLS:
        print(f"  - {spec.name}: {_describe(SAFE_FIELDS.get(spec.name, {}))}", file=out)
    print("The chat is kept in memory only and is gone when you exit.", file=out)
    print(
        "The audit log records which tools ran, never your words or the facts.",
        file=out,
    )


def _chat(
    model: str, store: ConsentStore, input_fn: Callable[[str], str], out: TextIO
) -> int:
    if not store.allows(Scope.COMPUTER_DATA):
        print(_NEED_CONSENT, file=out)
        return 1
    try:
        llm = OllamaLLM(model)
    except LLMError as exc:
        print(exc, file=out)
        return 1
    limiter = CallLimiter()
    executor = _executor(store, limiter)
    history = History()
    print(f"Computer Assistant. {_CHAT_HELP}", file=out)
    while True:
        try:
            line = input_fn("\nYou: ").strip()
            if not line:
                continue
            if line == "/exit":
                return 0
            if line == "/privacy":
                _privacy(llm.model, out)
            elif line == "/forget":
                history.clear()
                print("I forgot our chat.", file=out)
            elif line == "/refresh":
                limiter.clear()
                print("I will read the facts again next time.", file=out)
            elif line.startswith("/"):
                print(f"Unknown command. {_CHAT_HELP}", file=out)
            elif len(line) > _MAX_QUESTION_CHARS:
                print("That question is too long. Please shorten it.", file=out)
            elif not store.allows(Scope.COMPUTER_DATA):
                history.clear()  # permission was removed while we were chatting
                print(_NEED_CONSENT, file=out)
                return 1
            else:
                print("Thinking...", file=out, flush=True)
                budget = QuestionBudget(deadline_s=300.0)
                answer = ask(
                    line,
                    llm,
                    executor,
                    _offers(),
                    budget,
                    history.messages(),
                    history.figures(),
                )
                _print_answer(answer, out)
                if not answer.error:
                    history.add(line, answer.text, answer.figures)
        except (EOFError, KeyboardInterrupt):
            print(file=out)
            return 0


def _eval(model: str, category: str | None, show_all: bool, out: TextIO) -> int:
    """Run the fixed questions against made-up computers and print a score."""
    cases = [case for case in CASES if category in (None, case.category)]
    try:
        llm = OllamaLLM(model)
    except LLMError as exc:
        print(exc, file=out)
        return 1
    print(f"Model: {model}. {len(cases)} questions.", file=out)
    passed = 0
    started = time.monotonic()
    for case in cases:
        answer, failures = run_case(case, llm)
        passed += not failures
        print(f"{'FAIL' if failures else 'pass'}  {case.id}", file=out, flush=True)
        if failures:
            print(f"      {'; '.join(failures)}", file=out)
        if failures or show_all:
            print(f"      Question: {case.question}", file=out)
            print(_indent(_indent(_printable(answer.text))), file=out)
        if answer.error:
            print("Stopped, because the model is not answering.", file=out)
            return 1
    minutes = (time.monotonic() - started) / 60
    print(f"Passed {passed} of {len(cases)} in {minutes:.1f} minutes.", file=out)
    return 0


def _demo(store: ConsentStore, out: TextIO) -> int:
    """Show the agent loop with a pretend model and the real tools."""
    if not store.allows(Scope.COMPUTER_DATA):
        print(_NEED_CONSENT, file=out)
        return 1
    names = ("get_memory_info", "get_memory_slots", "delete_files")
    llm = FakeLLM(
        [
            Reply(tool_calls=tuple(ToolCall(name=name) for name in names)),
            Reply(text="(Pretend answer. A real model would explain the facts here.)"),
        ]
    )
    offers = _offers()
    question = "Do I need more RAM?"
    answer = ask(question, llm, _executor(store), offers)
    print(f"Question: {question}", file=out)
    print(f"1. The model was offered: {', '.join(o.name for o in offers)}", file=out)
    print(f"2. The pretend model asked for: {', '.join(names)}", file=out)
    print("3. The model was given:", file=out)
    for message in llm.requests[-1][0]:
        if message.role is Role.TOOL:
            print(f"  [{message.tool_name}] {message.text}", file=out)
    print(f"4. Answer: {answer.text}", file=out)
    print(f"Evidence: {'; '.join(answer.evidence)}", file=out)
    return 0


def _specs(ai_view: bool, store: ConsentStore, out: TextIO) -> int:
    if not store.allows(Scope.COMPUTER_DATA):
        print(_NEED_CONSENT, file=out)
        return 1
    executor = _executor(store)
    exit_code = 0
    for spec in BUILTIN_TOOLS:
        result = executor.execute(spec.name)
        _show(result, ai_view, out)
        # "unavailable" is an honest answer, not a failure of the program.
        if result.status not in (Status.OK, Status.PARTIAL, Status.UNAVAILABLE):
            exit_code = 1
    return exit_code


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
    out: TextIO | None = None,
) -> int:
    out = out if out is not None else sys.stdout
    args = _parser().parse_args(argv)
    configure_logging(debug=args.debug)
    ensure_app_dir()
    store = ConsentStore(default_consent_path())
    if args.command == "consent":
        return _consent(args.action, store, input_fn, out)
    if args.command == "ram":
        return _ram(store, args.minutes, out)
    if args.command == "ask":
        return _ask(args.question, args.model, store, out)
    if args.command == "chat":
        return _chat(args.model, store, input_fn, out)
    if args.command == "eval":
        return _eval(args.model, args.category, args.show_all, out)
    if args.command == "demo":
        return _demo(store, out)
    return _specs(args.ai_view, store, out)
