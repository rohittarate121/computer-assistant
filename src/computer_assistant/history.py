"""The chat so far, kept only in memory. Nothing here is ever written to disk.

Only questions and final answers go back to the model, never tool results, so a
follow-up question reads fresh facts. For the figure check, each exchange also keeps
the figures that its computer readings held. Those are never sent to the model.
"""

from collections import deque

from computer_assistant.grounding import Figures
from computer_assistant.llm.base import Message, Role

MAX_EXCHANGES = 3  # a small model has a small context
MAX_ANSWER_CHARS = 1500


class History:
    def __init__(self) -> None:
        self._exchanges: deque[tuple[str, str, Figures]] = deque(maxlen=MAX_EXCHANGES)

    def add(self, question: str, answer: str, figures: Figures = frozenset()) -> None:
        self._exchanges.append((question, answer[:MAX_ANSWER_CHARS], figures))

    def figures(self) -> Figures:
        """Figures from the readings of the exchanges that are still kept."""
        return frozenset().union(*(figures for _, _, figures in self._exchanges))

    def messages(self) -> tuple[Message, ...]:
        messages: list[Message] = []
        for question, answer, _ in self._exchanges:
            messages.append(Message(role=Role.USER, text=question))
            messages.append(Message(role=Role.ASSISTANT, text=answer))
        return tuple(messages)

    def clear(self) -> None:
        self._exchanges.clear()
