from pathlib import Path

import computer_assistant

SRC = Path(__file__).resolve().parents[1] / "src"


def test_package_has_version():
    assert computer_assistant.__version__ == "0.1.0"


def test_no_shell_true_anywhere_in_source():
    offenders = [
        str(path)
        for path in SRC.rglob("*.py")
        if "shell=True" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
