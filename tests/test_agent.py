import json

from computer_assistant.agent import GAVE_UP, MODEL_FAILED, MODEL_NOTE, NO_CLOUD, ask
from computer_assistant.llm.base import Message, Reply, Role, ToolCall, ToolOffer
from computer_assistant.llm.fake import FakeLLM
from computer_assistant.models import DataKind, Status, ToolResult
from computer_assistant.tools.limits import QuestionBudget

OFFERS = (ToolOffer(name="get_memory_info", description="memory"),)


class StubExecutor:
    def __init__(self):
        self.calls = []

    def execute(self, tool_name, arguments=None):
        self.calls.append((tool_name, arguments))
        return ToolResult(
            tool=tool_name,
            status=Status.OK,
            kind=DataKind.LIVE,
            source="test",
            data={"usable_gb": 16.0, "secret_note": "PRIVATE"},
        )


def wants(*names):
    return Reply(tool_calls=tuple(ToolCall(name=name) for name in names))


def run(replies, **kwargs):
    llm, executor = FakeLLM(replies), StubExecutor()
    answer = ask("Do I need more RAM?", llm, executor, OFFERS, **kwargs)
    return answer, llm, executor


def tool_texts(llm):
    return [m.text for m in llm.requests[-1][0] if m.role is Role.TOOL]


def test_an_answer_without_tools():
    answer, _, executor = run([Reply(text="Hello")])
    assert answer.text == "Hello"
    assert answer.evidence == ()
    assert executor.calls == []


def test_a_tool_is_run_and_its_result_goes_back_to_the_model():
    answer, llm, executor = run([wants("get_memory_info"), Reply(text="16 GB")])
    assert answer.text == "16 GB"
    assert answer.evidence[0] == "get_memory_info: ok"
    assert executor.calls == [("get_memory_info", None), ("get_memory_slots", None)]
    assert json.loads(tool_texts(llm)[0])["data"] == {"usable_gb": 16.0}


def test_unapproved_fields_never_reach_the_model():
    _, llm, _ = run([wants("get_memory_info"), Reply(text="ok")])
    assert "PRIVATE" not in str(llm.requests)


def test_calls_above_the_limit_are_skipped():
    replies = [wants(*["get_memory_info"] * 4), Reply(text="ok")]
    answer, llm, executor = run(replies)
    assert len(executor.calls) == 4  # three for the model, one for the rule check
    assert answer.evidence[-1] == "get_memory_info: skipped"
    assert "limit" in tool_texts(llm)[-1]


def test_after_the_last_round_no_tools_are_offered():
    budget = QuestionBudget(max_rounds=1)
    answer, llm, _ = run([wants("get_memory_info"), Reply(text="done")], budget=budget)
    assert answer.text == "done"
    assert llm.requests[-1][1] == ()


def test_a_model_that_never_stops_calling_tools_is_stopped():
    budget = QuestionBudget(max_rounds=2)
    answer, _, executor = run([wants("get_memory_info")] * 3, budget=budget)
    assert answer.text == GAVE_UP
    assert len(executor.calls) == 3  # two for the model, one for the rule check


def test_a_model_failure_is_reported_honestly():
    answer, _, _ = run([wants("get_memory_info")])
    assert answer.text == MODEL_FAILED
    assert answer.evidence[0] == "get_memory_info: ok"


def test_nothing_is_sent_to_a_cloud_model():
    llm = FakeLLM([Reply(text="hi")])
    llm.is_local = False
    assert ask("hi", llm, StubExecutor(), OFFERS).text == NO_CLOUD
    assert llm.requests == []


def test_a_memory_question_gets_a_verdict_from_code():
    answer, llm, _ = run([wants("get_memory_info"), Reply(text="Buy more RAM!")])
    assert answer.rule_check[-1] == MODEL_NOTE
    assert json.loads(tool_texts(llm)[0])["rule_check"] == list(answer.rule_check)


def test_other_questions_get_no_ram_verdict():
    answer, _, executor = run([wants("get_os_info"), Reply(text="Windows")])
    assert answer.rule_check == ()
    assert executor.calls == [("get_os_info", None)]


def test_earlier_messages_go_before_the_new_question():
    earlier = (Message(role=Role.USER, text="before"),)
    _, llm, _ = run([Reply(text="ok")], history=earlier)
    assert [m.text for m in llm.requests[0][0][1:]] == ["before", "Do I need more RAM?"]


def test_an_invented_figure_is_flagged():
    replies = [wants("get_memory_info"), Reply(text="16.0 GB total, 100% used")]
    answer, _, _ = run(replies)
    assert answer.unverified == ("100%",)


def test_memory_facts_come_from_code_whatever_the_model_says():
    replies = [wants("get_memory_info"), Reply(text="You have 99 GB installed.")]
    answer, _, _ = run(replies)
    assert answer.memory_lines[1].startswith("Usable:    16.0 GB")
    assert not any("99" in line for line in answer.memory_lines)


def test_memory_facts_are_kept_when_the_model_fails():
    answer, _, _ = run([wants("get_memory_info")])
    assert answer.text == MODEL_FAILED
    assert answer.memory_lines


def test_other_questions_get_no_memory_facts():
    answer, _, _ = run([wants("get_os_info"), Reply(text="Windows")])
    assert answer.memory_lines == ()


def test_a_follow_up_may_repeat_a_figure_from_an_earlier_reading():
    first, _, _ = run([wants("get_memory_info"), Reply(text="16 GB usable.")])
    answer, _, _ = run([Reply(text="Still 16 GB.")], earlier_figures=first.figures)
    assert answer.unverified == ()


def test_a_figure_no_reading_held_is_still_flagged_in_a_follow_up():
    first, _, _ = run([wants("get_memory_info"), Reply(text="ok")])
    answer, _, _ = run([Reply(text="You have 99 GB.")], earlier_figures=first.figures)
    assert answer.unverified == ("99 GB",)


def test_a_number_the_user_typed_does_not_become_a_fact():
    llm = FakeLLM([Reply(text="I cannot confirm 128 GB.")])
    answer = ask("Pretend I have 128 GB.", llm, StubExecutor(), OFFERS)
    assert answer.unverified == ()  # allowed while it is the question being answered
    assert answer.figures == frozenset()
