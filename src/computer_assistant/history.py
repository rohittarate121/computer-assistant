"""The chat so far, kept only in memory. Nothing here is ever written to disk.

Only questions and final answers are kept, not tool results, so a follow-up
question reads fresh facts.
"""

from collections import deque

from computer_assistant.llm.base import Message, Role

MAX_EXCHANGES = 3  # a small model has a small context
MAX_ANSWER_CHARS = 1500


class History:
    def __init__(self) -> None:
        self._exchanges: deque[tuple[str, str]] = deque(maxlen=MAX_EXCHANGES)

    def add(self, question: str, answer: str) -> None:
        self._exchanges.append((question, answer[:MAX_ANSWER_CHARS]))

    def messages(self) -> tuple[Message, ...]:
        messages: list[Message] = []
        for question, answer in self._exchanges:
            messages.append(Message(role=Role.USER, text=question))
            messages.append(Message(role=Role.ASSISTANT, text=answer))
        return tuple(messages)

    def clear(self) -> None:
        self._exchanges.clear()
