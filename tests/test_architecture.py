"""Architecture rules, written as tests. They fail if someone breaks a safety rule."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "computer_assistant"

START_PROGRAMS = {
    "import:subprocess",
    "import:pty",
    "call:os.system",
    "call:os.popen",
    "call:os.startfile",
    "call:os.spawn",
    "call:os.exec",
}
UNSAFE = {
    "call:eval",
    "call:exec",
    "call:__import__",
    "call:importlib.import_module",
    "import:pickle",
    "import:marshal",
    "import:shelve",
}
NETWORK = {
    f"import:{name}"
    for name in (
        "socket",
        "ssl",
        "http",
        "urllib",
        "urllib3",
        "requests",
        "httpx",
        "aiohttp",
        "websockets",
        "ftplib",
        "smtplib",
        "imaplib",
        "poplib",
        "xmlrpc",
    )
}
PRINTING = {"call:print"}


def find_tokens(source: str) -> set[str]:
    """List the imports and calls in some code, as short labels like 'import:os'."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {f"import:{alias.name.split('.')[0]}" for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            found.add(f"import:{top}")
            if top == "os":
                found |= {f"call:os.{_family(alias.name)}" for alias in node.names}
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                found.add(f"call:{func.id}")
            elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                found.add(f"call:{func.value.id}.{_family(func.attr)}")
    return found


def _family(name: str) -> str:
    for prefix in ("spawn", "exec"):
        if name.startswith(prefix):
            return prefix
    return name


def source_files():
    return sorted(SRC.rglob("*.py"))


def relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def offenders(banned: set[str], allowed_prefixes: tuple[str, ...] = ()) -> list[str]:
    bad = []
    for path in source_files():
        name = relative(path)
        if name.startswith(allowed_prefixes):
            continue
        hits = find_tokens(path.read_text(encoding="utf-8")) & banned
        if hits:
            bad.append(f"{name}: {sorted(hits)}")
    return bad


# --- the rules -------------------------------------------------------------


def test_only_the_command_runner_may_start_programs():
    assert offenders(START_PROGRAMS, ("collectors/runner.py",)) == []


def test_no_unsafe_code_execution_or_deserialisation():
    assert offenders(UNSAFE) == []


def test_only_the_ai_adapters_may_use_the_network():
    assert offenders(NETWORK, ("llm/",)) == []


def test_only_the_cli_may_print():
    assert offenders(PRINTING, ("cli.py",)) == []


def test_the_rules_look_at_real_files():
    names = {relative(path) for path in source_files()}
    assert {"collectors/runner.py", "security/policy.py", "tools/executor.py"} <= names


# --- tests for the scanner itself, so the rules cannot pass by accident -----


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("import subprocess", "import:subprocess"),
        ("from subprocess import run", "import:subprocess"),
        ("import requests.adapters", "import:requests"),
        ("from os import system", "call:os.system"),
        ("import os\nos.spawnl(1, 2)", "call:os.spawn"),
        ("import os\nos.execv('x', [])", "call:os.exec"),
        ("eval('1')", "call:eval"),
        ("__import__('subprocess')", "call:__import__"),
        (
            "import importlib\nimportlib.import_module('x')",
            "call:importlib.import_module",
        ),
        ("print('hi')", "call:print"),
    ],
)
def test_the_scanner_finds_dangerous_code(code, expected):
    assert expected in find_tokens(code)


def test_the_scanner_stays_quiet_on_harmless_code():
    assert find_tokens("import json\nvalue = json.dumps({'a': 1})") == {
        "import:json",
        "call:json.dumps",
    }
