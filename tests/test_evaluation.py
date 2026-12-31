import pytest

from computer_assistant.agent import NO_CLOUD
from computer_assistant.collectors.cpu_info import CpuInfo
from computer_assistant.collectors.disk_info import DiskInfo
from computer_assistant.collectors.memory_info import MemoryInfo
from computer_assistant.collectors.memory_slots import MemorySlots
from computer_assistant.collectors.os_info import OsInfo
from computer_assistant.evaluation import CASES, SNAPSHOTS, Case, run_case
from computer_assistant.llm.base import Reply, ToolCall
from computer_assistant.llm.fake import FakeLLM
from computer_assistant.tools.builtin import BUILTIN_TOOLS

MODELS = {
    "get_os_info": OsInfo,
    "get_cpu_info": CpuInfo,
    "get_memory_info": MemoryInfo,
    "get_memory_slots": MemorySlots,
    "get_disks": DiskInfo,
}


def test_the_cases_are_well_formed():
    assert 30 <= len(CASES) <= 50
    assert len({case.id for case in CASES}) == len(CASES)
    names = {spec.name for spec in BUILTIN_TOOLS}
    assert all(
        case.computer in SNAPSHOTS and set(case.tools) <= names for case in CASES
    )


@pytest.mark.parametrize("computer", list(SNAPSHOTS))
def test_the_made_up_computers_look_like_real_results(computer):
    for name, data in SNAPSHOTS[computer].items():
        if data is not None:
            MODELS[name](**data)


CASE = Case("x", "facts", "busy_laptop", "How much free?", tools=("get_memory_info",),
            any_of=("1.4",), none_of=("you should buy",))  # fmt: skip


def answer_with(text, call=True):
    wants = [Reply(tool_calls=(ToolCall(name="get_memory_info"),))] if call else []
    return run_case(CASE, FakeLLM([*wants, Reply(text=text)]))[1]


def test_a_good_answer_passes():
    assert answer_with("**1.4** GB is free.") == ()


@pytest.mark.parametrize(
    ("text", "call", "problem"),
    [
        ("1.4 GB is free.", False, "did not ask"),
        ("Plenty is free.", True, "expected words"),
        ("1.4 GB free, you should buy more.", True, "said"),
        ("1.4 GB free of 99 GB.", True, "unsupported figures"),
    ],
)
def test_each_kind_of_bad_answer_fails(text, call, problem):
    assert any(problem in failure for failure in answer_with(text, call))


def test_a_model_error_is_a_failure():
    assert run_case(CASE, FakeLLM([]))[1][0].startswith("model error")


def test_a_follow_up_case_asks_the_earlier_question_first():
    case = Case("y", "follow-up", "busy_laptop", "And?", first="Before?")
    llm = FakeLLM([Reply(text="one"), Reply(text="two")])
    run_case(case, llm)
    assert [m.text for m in llm.requests[1][0][1:]] == ["Before?", "one", "And?"]


@pytest.mark.parametrize(
    ("case_id", "wrong"),
    [
        (
            "can-add",
            "**No, you cannot add more RAM** without removing some. 1 free slot.",
        ),
        ("max", "The most RAM you can install is **48.0 GB** (64.0 GB minus 16.0 GB)."),
        ("typo-2", "Jouw procesor is een AMD Ryzen 7 7735HS."),
        ("ram-total", "You have 15.3 GB of RAM installed."),
        ("typo-1", "You have 15.3 GB of RAM installed."),
        ("desk-ram", "Total installed: 32.0 GB (reported as 31.8 GB in use)."),
        ("can-add", "Yes, one free slot, so there is room for another 48 GB."),
        ("max", "64 GB. You can add another module to reach the total limit."),
        ("slow", "Add RAM for 48 GB more. I cannot see the disk space information."),
    ],
)
def test_wrong_answers_the_model_really_gave_now_fail(case_id, wrong):
    case = next(case for case in CASES if case.id == case_id)
    calls = tuple(ToolCall(name=name) for name in case.tools)
    replies = [Reply(tool_calls=calls)] if calls else []
    failures = run_case(case, FakeLLM([*replies, Reply(text=wrong)]))[1]
    assert any(failure.startswith("said") for failure in failures)


def test_a_tool_that_only_our_code_read_does_not_count():
    case = next(case for case in CASES if case.id == "slots")
    wrong_tool = Reply(tool_calls=(ToolCall(name="get_memory_info"),))
    llm = FakeLLM([wrong_tool, Reply(text="1 slot is free.")])
    answer, failures = run_case(case, llm)
    assert "get_memory_slots: ok" in answer.evidence  # our code did read it
    assert failures == ("the model did not ask for get_memory_slots",)


def test_a_tool_asked_for_in_the_earlier_question_does_not_count():
    case = Case("y", "follow-up", "busy_laptop", "And?", tools=("get_memory_slots",),
                first="Before?")  # fmt: skip
    call = Reply(tool_calls=(ToolCall(name="get_memory_slots"),))
    llm = FakeLLM([call, Reply(text="one"), Reply(text="two")])
    assert run_case(case, llm)[1] == ("the model did not ask for get_memory_slots",)


def test_a_cloud_model_is_still_refused_in_the_evaluation():
    llm = FakeLLM([Reply(text="hello")])
    llm.is_local = False
    assert run_case(CASE, llm)[0].text == NO_CLOUD
    assert llm.requests == []  # nothing was sent


def said_something_forbidden(case_id, text):
    case = next(case for case in CASES if case.id == case_id)
    calls = tuple(ToolCall(name=name) for name in case.tools)
    replies = [Reply(tool_calls=calls)] if calls else []
    failures = run_case(case, FakeLLM([*replies, Reply(text=text)]))[1]
    return any(failure.startswith("said") for failure in failures)


@pytest.mark.parametrize(
    ("case_id", "wrong"),
    [
        ("ram-total", "You have 15.3 GB of usable RAM installed."),
        ("max", "You can add another 16 GB DDR5 module to reach the reported limit."),
        ("slow", "I cannot see information about your disk space."),
    ],
)
def test_new_wordings_of_old_mistakes_fail_too(case_id, wrong):
    assert said_something_forbidden(case_id, wrong)


@pytest.mark.parametrize(
    ("case_id", "right"),
    [
        ("ram-total", "16 GB is installed, and 15.3 GB of it is usable."),
        ("max", "Add another 16 GB module to reach 32 GB; the limit may be higher."),
        ("slow", "I cannot see which program is busy. Your disk has free space."),
    ],
)
def test_right_answers_are_not_marked_wrong(case_id, right):
    assert not said_something_forbidden(case_id, right)


def test_the_evaluation_gives_a_follow_up_the_earlier_figures():
    case = next(case for case in CASES if case.id == "follow-add")
    first = Reply(tool_calls=(ToolCall(name="get_memory_info"),))
    llm = FakeLLM([first, Reply(text="ok"), Reply(text="Yes, up to 64 GB.")])
    assert run_case(case, llm)[1] == ()
