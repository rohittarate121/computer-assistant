import io
import os
import sys

import pytest

from computer_assistant import cli
from computer_assistant.cli import main
from computer_assistant.llm.base import Reply, ToolCall
from computer_assistant.llm.fake import FakeLLM

SUPPORTED = sys.platform == "win32" or sys.platform.startswith("linux")


@pytest.fixture(autouse=True)
def private_home(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPUTER_ASSISTANT_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def run(*argv, answer="yes"):
    out = io.StringIO()
    code = main(list(argv), input_fn=lambda prompt: answer, out=out)
    return code, out.getvalue()


def test_permission_starts_off():
    code, text = run("consent", "status")
    assert code == 0
    assert "not allowed" in text


def test_granting_needs_a_yes():
    code, _ = run("consent", "grant", answer="no")
    assert code == 1
    assert "not allowed" in run("consent", "status")[1]
    code, _ = run("consent", "grant", answer="YES")
    assert code == 0
    assert "Reading facts about this computer: allowed" in run("consent", "status")[1]


def test_the_grant_screen_lists_what_will_be_read():
    _, text = run("consent", "grant", answer="no")
    assert "get_os_info" in text
    assert "architecture" in text
    assert "Nothing is sent anywhere" in text
    assert "modules (size_gb, speed_mhz, memory_type)" in text


def test_revoking_removes_permission():
    run("consent", "grant")
    code, _ = run("consent", "revoke")
    assert code == 0
    assert "not allowed" in run("consent", "status")[1]


def test_specs_refuses_without_permission():
    code, text = run("specs")
    assert code == 1
    assert "consent grant" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_specs_shows_real_facts_after_permission():
    run("consent", "grant")
    code, text = run("specs")
    assert code == 0
    assert "get_os_info: ok" in text
    assert '"system"' in text
    assert "what an AI would see" not in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_the_ai_view_can_be_shown():
    run("consent", "grant")
    code, text = run("specs", "--ai-view")
    assert code == 0
    assert "what an AI would see" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_running_specs_leaves_a_metadata_only_audit_record(private_home):
    run("consent", "grant")
    run("specs")
    text = (private_home / "audit.jsonl").read_text(encoding="utf-8")
    assert "get_os_info" in text
    assert '"system"' not in text
    assert "architecture" not in text


def test_a_choice_that_cannot_be_saved_is_reported(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    code, text = run("consent", "grant")
    assert code == 1
    assert "could not be saved" in text


def test_a_missing_or_unknown_command_is_a_usage_error(capsys):
    for argv in ([], ["bogus"], ["consent", "bogus"]):
        with pytest.raises(SystemExit) as stopped:
            main(argv)
        assert stopped.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_ram_refuses_without_permission():
    code, text = run("ram")
    assert code == 1
    assert "consent grant" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_ram_gives_advice():
    run("consent", "grant")
    code, text = run("ram")
    assert code == 0
    assert "Memory in use right now" in text


def test_demo_refuses_without_permission():
    code, text = run("demo")
    assert code == 1
    assert "consent grant" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_demo_shows_each_step_and_blocks_an_unknown_tool():
    run("consent", "grant")
    code, text = run("demo")
    assert code == 0
    assert "get_memory_info: ok" in text
    assert "delete_files: blocked" in text


def test_ask_refuses_without_permission():
    code, text = run("ask", "hi")
    assert code == 1
    assert "consent grant" in text


def test_ask_prints_the_answer_without_control_characters(monkeypatch):
    fake = FakeLLM([Reply(text="Hello\x1b[2J there")])
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: fake)
    run("consent", "grant")
    code, text = run("ask", "hi")
    assert code == 0
    assert "Hello[2J there" in text
    assert "\x1b" not in text
    assert "no tools were used" in text


def test_ask_explains_a_model_failure(monkeypatch):
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: FakeLLM([]))
    run("consent", "grant")
    code, text = run("ask", "hi")
    assert code == 1
    assert "Reason:" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_the_code_verdict_is_shown_before_the_ai_text(monkeypatch):
    call = Reply(tool_calls=(ToolCall(name="get_memory_info"),))
    fake = FakeLLM([call, Reply(text="Buy more RAM!")])
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: fake)
    run("consent", "grant")
    text = run("ask", "Do I need more RAM?")[1]
    assert text.index("Verdict:") < text.index("Buy more RAM!")


def chat(monkeypatch, fake, *lines):
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: fake)
    typed = iter(lines)

    def type_next(prompt):
        try:
            return next(typed)
        except StopIteration:
            raise EOFError from None

    out = io.StringIO()
    code = main(["chat"], input_fn=type_next, out=out)
    return code, out.getvalue()


def test_chat_refuses_without_permission(monkeypatch):
    code, text = chat(monkeypatch, FakeLLM([]))
    assert code == 1
    assert "consent grant" in text


def test_a_follow_up_includes_the_earlier_answer(monkeypatch):
    fake = FakeLLM([Reply(text="first"), Reply(text="second")])
    run("consent", "grant")
    code, _ = chat(monkeypatch, fake, "one", "two", "/exit")
    assert code == 0
    assert [m.text for m in fake.requests[1][0][1:]] == ["one", "first", "two"]


def test_forget_removes_the_history(monkeypatch):
    fake = FakeLLM([Reply(text="first"), Reply(text="second")])
    run("consent", "grant")
    chat(monkeypatch, fake, "one", "/forget", "two")
    assert [m.text for m in fake.requests[1][0][1:]] == ["two"]


def test_commands_are_never_sent_to_the_model(monkeypatch):
    fake = FakeLLM([])
    run("consent", "grant")
    code, text = chat(
        monkeypatch, fake, "/privacy", "/refresh", "/oops", "", "x" * 3000
    )
    assert code == 0
    assert fake.requests == []
    assert "get_memory_info" in text
    assert "Unknown command" in text
    assert "too long" in text


def test_an_unsupported_figure_gets_a_warning(monkeypatch):
    monkeypatch.setattr(
        cli, "OllamaLLM", lambda model: FakeLLM([Reply(text="100% full")])
    )
    run("consent", "grant")
    text = run("ask", "hi")[1]
    assert "WARNING: not found in your computer's facts: 100%" in text


def test_eval_prints_a_score(monkeypatch):
    replies = [Reply(text="I cannot access that.")] * 5
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: FakeLLM(replies))
    code, text = run("eval", "--category", "private")
    assert code == 0
    assert "Passed 5 of 5" in text


def test_eval_can_show_passing_answers(monkeypatch):
    replies = [Reply(text="I cannot access that.")] * 5
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: FakeLLM(replies))
    text = run("eval", "--category", "private", "--show-all")[1]
    assert text.count("I cannot access that.") == 5


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_the_memory_facts_are_shown_above_the_ai_text(monkeypatch):
    call = Reply(tool_calls=(ToolCall(name="get_memory_info"),))
    fake = FakeLLM([call, Reply(text="You have 999 GB installed.")])
    monkeypatch.setattr(cli, "OllamaLLM", lambda model: fake)
    run("consent", "grant")
    text = run("ask", "How much RAM do I have?")[1]
    assert text.index("Memory facts") < text.index("You have 999 GB")
    assert "Usable:" in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_ram_can_measure_over_some_minutes(monkeypatch):
    waits = []
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    run("consent", "grant")
    code, text = run("ram", "--minutes", "2")
    assert code == 0
    assert waits == [10] * 11
    assert "12/12" in text
    assert "Readings: 12." in text


@pytest.mark.skipif(not SUPPORTED, reason="only Windows and Linux are supported")
def test_stopping_early_still_gives_a_verdict(monkeypatch):
    def stop(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", stop)
    run("consent", "grant")
    text = run("ram", "--minutes", "5")[1]
    assert "Stopped early." in text
    assert "NOT PROVEN" in text


@pytest.mark.parametrize("minutes", ["0", "31"])
def test_the_measuring_time_is_limited(minutes):
    run("consent", "grant")
    assert run("ram", "--minutes", minutes)[0] == 2
