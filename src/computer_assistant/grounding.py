"""Finds figures in the model's text that are not in the facts it was given.

This catches invented numbers only. It cannot tell that a real number was given
the wrong label, or that a sentence without numbers is wrong.
"""

import re
from collections.abc import Iterable, Mapping

_FIGURE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(GB|GiB|MHz|%)", re.IGNORECASE)
_KEY_UNITS = {"_gb": "gb", "_percent": "%", "_mhz": "mhz"}


def _unit(text: str) -> str:
    return text.lower().replace("gib", "gb")


def _from_text(text: str) -> set[tuple[float, str]]:
    return {(float(number), _unit(unit)) for number, unit in _FIGURE.findall(text)}


def _from_data(value: object, key: str = "") -> set[tuple[float, str]]:
    """Numbers in tool data. The end of a field name says which unit it has."""
    if isinstance(value, Mapping):
        return set().union(*(_from_data(v, str(k)) for k, v in value.items()), set())
    if isinstance(value, list | tuple):
        return set().union(*(_from_data(item, key) for item in value), set())
    if isinstance(value, int | float) and not isinstance(value, bool):
        return {
            (float(value), unit)
            for end, unit in _KEY_UNITS.items()
            if key.endswith(end)
        }
    return set()


def _matches(number: str, fact: float) -> bool:
    if "." in number:
        return abs(float(number) - fact) < 0.05
    return abs(float(number) - fact) <= 0.5  # "91%" is fine for 91.3


def unverified_figures(
    answer: str, data: Iterable[object], texts: Iterable[str] = ()
) -> tuple[str, ...]:
    """Figures in the answer that appear in neither the data nor the given texts."""
    known: set[tuple[float, str]] = set()
    for item in data:
        known |= _from_data(item)
    for text in texts:
        known |= _from_text(text)
    unknown = {
        number + ("%" if unit == "%" else f" {unit}"): None
        for number, unit in _FIGURE.findall(answer)
        if not any(
            _unit(unit) == other and _matches(number, fact) for fact, other in known
        )
    }
    return tuple(unknown)
