"""A pretend model for tests. It returns prepared replies and uses no network."""

from collections.abc import Iterable

from computer_assistant.llm.base import LLMError, Message, Reply, ToolOffer


class FakeLLM:
    name = "fake"
    model = "scripted"
    is_local = True

    def __init__(self, replies: Iterable[Reply]) -> None:
        self._replies = list(replies)
        self.requests: list[tuple[tuple[Message, ...], tuple[ToolOffer, ...]]] = []

    def chat(
        self, messages: tuple[Message, ...], tools: tuple[ToolOffer, ...]
    ) -> Reply:
        self.requests.append((messages, tools))
        if not self._replies:
            raise LLMError("the pretend model has no more replies")
        return self._replies.pop(0)
