from computer_assistant.history import MAX_ANSWER_CHARS, MAX_EXCHANGES, History
from computer_assistant.llm.base import Role


def test_questions_and_answers_are_kept_in_order():
    history = History()
    history.add("q1", "a1")
    assert [(m.role, m.text) for m in history.messages()] == [
        (Role.USER, "q1"),
        (Role.ASSISTANT, "a1"),
    ]


def test_only_the_latest_exchanges_are_kept():
    history = History()
    for number in range(MAX_EXCHANGES + 2):
        history.add(f"q{number}", "a")
    assert len(history.messages()) == MAX_EXCHANGES * 2
    assert history.messages()[0].text == "q2"


def test_a_long_answer_is_shortened():
    history = History()
    history.add("q", "x" * 10_000)
    assert len(history.messages()[1].text) == MAX_ANSWER_CHARS


def test_forgetting_removes_everything():
    history = History()
    history.add("q", "a")
    history.clear()
    assert history.messages() == ()


def test_figures_are_kept_only_as_long_as_their_exchange():
    history = History()
    history.add("q0", "a", frozenset({(64.0, "gb")}))
    assert history.figures() == {(64.0, "gb")}
    for number in range(MAX_EXCHANGES):
        history.add(f"q{number + 1}", "a")
    assert history.figures() == frozenset()


def test_forgetting_also_forgets_the_figures():
    history = History()
    history.add("q", "a", frozenset({(64.0, "gb")}))
    history.clear()
    assert history.figures() == frozenset()
