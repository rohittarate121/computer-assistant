import pytest

from computer_assistant.security import message_screen
from computer_assistant.security.message_screen import (
    MAX_CHARS,
    Finding,
    screen_message,
)

FAKE = "FAKE" * 8
CASES = {
    "private key": ("-----BEGIN RSA PRIVATE KEY----- abc", Finding.PRIVATE_KEY),
    "openai style": ("use sk-" + FAKE + " please", Finding.API_KEY),
    "google style": ("key AIza" + "A" * 35, Finding.API_KEY),
    "github style": ("ghp_" + "a1B2" * 9, Finding.API_KEY),
    "aws style": ("AKIA" + "ABCD1234EFGH5678", Finding.API_KEY),
    "jwt style": (
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlMTIz",
        Finding.API_KEY,
    ),
    "bearer": ("Authorization: Bearer abcdefgh12345678xyz", Finding.API_KEY),
    "password phrase": ("my password is hunter2", Finding.PASSWORD),
    "password equals": ("password=abc123", Finding.PASSWORD),
    "pwd colon": ("pwd: xyz", Finding.PASSWORD),
    "api key phrase": ("the api key is zzz", Finding.PASSWORD),
    "credential url": ("postgres://user:pass@host/db", Finding.CREDENTIAL_URL),
    "card spaces": ("pay with 4111 1111 1111 1111", Finding.CARD_NUMBER),
    "card dashes": ("4111-1111-1111-1111", Finding.CARD_NUMBER),
    "long code": ("a1b2c3d4" * 5, Finding.LONG_CODE),
}


@pytest.mark.parametrize(
    "message",
    [
        "How much RAM do I have?",
        "I have 16 GB RAM and an Intel Core i7-1165G7. Can I upgrade to 32 GB?",
        "My Dell Inspiron 15 3511 has 8 GB RAM and a 512 GB SSD. Can I add more RAM?",
        "Is my SSD NVMe or SATA? It was bought in 2023 for 4500 rupees.",
        "Call me on +91 98765 43210 about the laptop",
        "pneumonoultramicroscopicsilicovolcanoconiosis" * 2,
        "",
    ],
)
def test_normal_questions_pass(message):
    result = screen_message(message)
    assert result.allowed is True
    assert result.findings == ()
    assert result.user_message() == ""


@pytest.mark.parametrize("name", CASES)
def test_obvious_secrets_are_blocked(name):
    message, expected = CASES[name]
    result = screen_message(message)
    assert result.allowed is False
    assert expected in result.findings


@pytest.mark.parametrize("name", CASES)
def test_the_answer_never_repeats_the_secret(name):
    message, _ = CASES[name]
    result = screen_message(message)
    shown = result.user_message() + repr(result)
    for piece in ("hunter2", "abc123", "4111", "pass@", FAKE, "xyz", "zzz", "AKIA"):
        if piece in message:
            assert piece not in shown


def test_a_card_like_number_that_fails_the_checksum_is_allowed():
    assert screen_message("order 4111 1111 1111 1112").allowed is True


def test_invisible_characters_do_not_hide_a_secret():
    hidden = "sk-" + "FAKE\u200b" * 8 + "FAKEFAKE"
    assert Finding.API_KEY in screen_message(hidden).findings


def test_look_alike_digits_do_not_hide_a_card_number():
    wide = "".join(
        chr(ord(c) + 0xFEE0) if c.isdigit() else c for c in "4111 1111 1111 1111"
    )
    assert Finding.CARD_NUMBER in screen_message(wide).findings


def test_several_findings_are_all_reported_once():
    result = screen_message("password=abc and card 4111111111111111")
    assert result.findings == (Finding.PASSWORD, Finding.CARD_NUMBER)
    text = result.user_message()
    assert "a password or secret" in text
    assert "a payment card number" in text


def test_a_message_that_is_too_long_is_blocked():
    result = screen_message("a" * (MAX_CHARS + 1))
    assert result.findings == (Finding.TOO_LONG,)
    assert "too long" in result.user_message()


@pytest.mark.parametrize("bad", [None, 42, b"bytes", ["list"]])
def test_something_that_is_not_text_is_blocked(bad):
    assert screen_message(bad).findings == (Finding.CHECK_FAILED,)


def test_a_crash_inside_the_screen_blocks_the_message(monkeypatch):
    def broken(text):
        raise RuntimeError("boom")

    monkeypatch.setattr(message_screen, "_find", broken)
    result = screen_message("hello")
    assert result.allowed is False
    assert "could not check" in result.user_message()
