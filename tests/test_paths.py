import os

import pytest

from computer_assistant.paths import app_dir, ensure_app_dir


def test_the_override_is_used(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPUTER_ASSISTANT_HOME", str(tmp_path / "home"))
    assert app_dir() == tmp_path / "home"


def test_the_default_folder_is_named_after_the_app(monkeypatch):
    monkeypatch.delenv("COMPUTER_ASSISTANT_HOME", raising=False)
    assert app_dir().name == "computer-assistant"


def test_ensure_app_dir_creates_the_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPUTER_ASSISTANT_HOME", str(tmp_path / "a" / "b"))
    assert ensure_app_dir().is_dir()


@pytest.mark.skipif(
    os.name != "posix", reason="file permissions work differently on Windows"
)
def test_the_folder_is_private_on_linux(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPUTER_ASSISTANT_HOME", str(tmp_path / "private"))
    assert ensure_app_dir().stat().st_mode & 0o777 == 0o700
