import pytest
from pydantic import ValidationError

from computer_assistant.llm.base import (
    LLMError,
    Message,
    Reply,
    Role,
    ToolCall,
    ToolOffer,
)
from computer_assistant.llm.fake import FakeLLM
from computer_assistant.tools.builtin import BUILTIN_TOOLS

QUESTION = (Message(role=Role.USER, text="Do I need more RAM?"),)


def test_every_builtin_tool_can_be_offered_to_a_model():
    offers = [ToolOffer(name=s.name, description=s.description) for s in BUILTIN_TOOLS]
    assert len(offers) == len(BUILTIN_TOOLS)


def test_a_tool_call_cannot_carry_arguments():
    with pytest.raises(ValidationError):
        ToolCall(name="get_memory_info", arguments={"command": "whoami"})


@pytest.mark.parametrize("name", ["", "rm -rf /", "get_x; dir", "a" * 65])
def test_a_strange_tool_name_is_rejected(name):
    with pytest.raises(ValidationError):
        ToolCall(name=name)


def test_an_empty_reply_is_rejected():
    with pytest.raises(ValidationError):
        Reply(text="  ")


@pytest.mark.parametrize(
    "fields",
    [
        {"role": Role.USER, "tool_calls": (ToolCall(name="get_os_info"),)},
        {"role": Role.TOOL, "text": "{}"},
        {"role": Role.USER, "tool_name": "get_os_info"},
    ],
)
def test_messages_that_make_no_sense_are_rejected(fields):
    with pytest.raises(ValidationError):
        Message(**fields)


def test_the_fake_model_replies_in_order_and_records_requests():
    fake = FakeLLM(
        [Reply(tool_calls=(ToolCall(name="get_memory_info"),)), Reply(text="Done")]
    )
    assert fake.chat(QUESTION, ()).tool_calls[0].name == "get_memory_info"
    assert fake.chat(QUESTION, ()).text == "Done"
    assert len(fake.requests) == 2
    with pytest.raises(LLMError):
        fake.chat(QUESTION, ())
