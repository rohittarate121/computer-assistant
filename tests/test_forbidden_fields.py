"""Forbidden data (PROJECT_STATE section 4) must have no field to travel in.

This is a backstop for review mistakes. The real protection is the Gate 2 allow-list.
"""

import importlib
import pkgutil
import re

import pytest
from pydantic import BaseModel

from computer_assistant import collectors
from computer_assistant.security.field_rules import SAFE_FIELDS

_WORDS = """
    password passwords passwd key keys token tokens secret secrets file files
    path paths browser cookie cookies history user username hostname host serial
    uuid guid mac ip ssid wifi installed programs process processes clipboard
    screenshot location latitude longitude
"""
FORBIDDEN_WORDS = frozenset(_WORDS.split())
# Names that are only a problem when the words are together.
FORBIDDEN_PHRASES = ("computername", "machinename", "processorid", "deviceid")


def is_forbidden(name: str) -> bool:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    words = [w for w in re.split(r"[^a-z0-9]+", spaced.lower()) if w]
    joined = "".join(words)
    return bool(FORBIDDEN_WORDS & set(words)) or any(
        phrase in joined for phrase in FORBIDDEN_PHRASES
    )


def rule_names(rules):
    for name, rule in rules.items():
        yield name
        if not isinstance(rule, bool):
            yield from rule_names(rule)


def tool_models() -> list[type[BaseModel]]:
    """Every data model in collectors/, found automatically."""
    found = []
    for info in pkgutil.iter_modules(collectors.__path__, collectors.__name__ + "."):
        module = importlib.import_module(info.name)
        found += [
            value
            for value in vars(module).values()
            if isinstance(value, type)
            and issubclass(value, BaseModel)
            and value.__module__ == info.name
        ]
    return found


def test_the_models_are_found():
    assert {"OsInfo", "CpuInfo"} <= {model.__name__ for model in tool_models()}


def test_no_gate_2_rule_names_forbidden_data():
    assert [n for n in rule_names(SAFE_FIELDS) if is_forbidden(n)] == []


def test_no_tool_model_has_a_forbidden_field():
    bad = [
        f"{model.__name__}.{field}"
        for model in tool_models()
        for field in model.model_fields
        if is_forbidden(field)
    ]
    assert bad == []


@pytest.mark.parametrize(
    "name",
    ["serial_number", "SerialNumber", "bios_uuid", "ComputerName", "ProcessorId"]
    + ["user_name", "username", "mac_address", "ip", "wifi_ssid", "api_key"],
)
def test_the_guard_catches_forbidden_names(name):
    assert is_forbidden(name)


@pytest.mark.parametrize(
    "name",
    ["model", "name", "physical_cores", "logical_processors", "kernel", "shipped"],
)
def test_the_guard_allows_ordinary_names(name):
    assert not is_forbidden(name)
