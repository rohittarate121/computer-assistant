import io
import logging

import pytest

from computer_assistant import logging_setup
from computer_assistant.logging_setup import configure_logging

DEMO = logging.getLogger("computer_assistant.demo")


@pytest.fixture(autouse=True)
def clean_logging():
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_computer_assistant_safe_handler", False):
            root.removeHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger("computer_assistant").setLevel(logging.NOTSET)


def fail_and_log(message):
    try:
        raise RuntimeError(message)
    except RuntimeError:
        DEMO.exception("something failed")


def test_tracebacks_are_replaced_by_the_error_type():
    stream = io.StringIO()
    configure_logging(stream=stream)
    fail_and_log("FAKE-SECRET-8f3a91 in C:\\Users\\rohit\\x")
    out = stream.getvalue()
    assert "something failed" in out
    assert "RuntimeError" in out
    assert "Traceback" not in out
    assert "FAKE-SECRET" not in out


def test_debug_mode_shows_tracebacks_but_still_cleans_them():
    stream = io.StringIO()
    configure_logging(debug=True, stream=stream)
    fail_and_log("password=hunter2")
    out = stream.getvalue()
    assert "Traceback" in out
    assert "hunter2" not in out
    assert "<redacted>" in out


def test_messages_are_cleaned():
    stream = io.StringIO()
    configure_logging(stream=stream)
    DEMO.warning("opened %s", "C:\\Users\\someone\\notes.txt")
    assert "someone" not in stream.getvalue()


def test_other_libraries_are_cleaned_too():
    stream = io.StringIO()
    configure_logging(stream=stream)
    logging.getLogger("thirdparty").error("token=abc123")
    assert "abc123" not in stream.getvalue()


def test_only_warnings_are_shown_unless_debugging():
    stream = io.StringIO()
    configure_logging(stream=stream)
    DEMO.info("quiet detail")
    assert "quiet detail" not in stream.getvalue()
    configure_logging(debug=True, stream=stream)
    DEMO.debug("loud detail")
    assert "loud detail" in stream.getvalue()


def test_a_failure_while_cleaning_withholds_the_entry(monkeypatch):
    def broken(text):
        raise RuntimeError("boom")

    stream = io.StringIO()
    configure_logging(stream=stream)
    monkeypatch.setattr(logging_setup, "scrub", broken)
    DEMO.warning("this must not appear")
    out = stream.getvalue()
    assert "withheld" in out
    assert "this must not appear" not in out


def test_configuring_twice_keeps_one_handler():
    configure_logging(stream=io.StringIO())
    configure_logging(stream=io.StringIO())
    marked = [
        h
        for h in logging.getLogger().handlers
        if getattr(h, "_computer_assistant_safe_handler", False)
    ]
    assert len(marked) == 1
