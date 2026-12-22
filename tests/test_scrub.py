import pytest

from computer_assistant.security.scrub import scrub

ME = {"home": "C:\\Users\\rohit", "user": "rohit", "host": "LAPTOP-7K2"}


def test_the_home_folder_is_shortened():
    assert scrub("open C:\\Users\\rohit\\study\\x.txt", **ME) == "open ~\\study\\x.txt"


def test_other_user_folders_are_hidden_too():
    none = {"home": "", "user": "", "host": ""}
    assert scrub("C:\\Users\\someone\\file", **none) == "C:\\Users\\<user>\\file"
    assert scrub("/home/someone/file", **none) == "/home/<user>/file"
    assert scrub("/Users/someone/file", **none) == "/Users/<user>/file"


def test_user_and_computer_names_are_replaced_in_any_case():
    text = scrub("hello Rohit from laptop-7k2", **ME)
    assert text == "hello <user> from <host>"


def test_names_inside_longer_words_are_left_alone():
    assert scrub("rohitkumar", **ME) == "rohitkumar"


def test_very_short_names_are_ignored():
    assert scrub("go to pc now", home="", user="pc", host="") == "go to pc now"


@pytest.mark.parametrize(
    "text",
    [
        "header Bearer abcdef1234567890xyz",
        "password=hunter2",
        "API_KEY: abcd1234",
        "token = 12345",
        "key sk-" + "a1b2c3d4" * 5,
    ],
)
def test_secret_looking_text_is_redacted(text):
    result = scrub(text, home="", user="", host="")
    assert "<redacted>" in result
    for secret in (
        "abcdef1234567890xyz",
        "hunter2",
        "abcd1234",
        "12345",
        "a1b2c3d4a1b2c3d4",
    ):
        assert secret not in result


def test_normal_text_is_not_changed():
    text = "the tool failed unexpectedly (3 retries), Python 3.12.10, get_memory_slots"
    assert scrub(text, home="", user="", host="") == text
