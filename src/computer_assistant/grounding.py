"""Finds figures in the model's text that are not in the facts it was given.

This catches invented numbers only. It cannot tell that a real number was given
the wrong label, or that a sentence without numbers is wrong.
"""

import re
from collections.abc import Iterable, Mapping

Figures = frozenset[tuple[float, str]]  # (number, unit), such as (64.0, "gb")
_FIGURE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(GB|GiB|MHz|%)", re.IGNORECASE)
_KEY_UNITS = {"_gb": "gb", "_percent": "%", "_mhz": "mhz"}
# "I will restart", "I have deleted". "I will not" and "I cannot" do not match.
_ACTION_CLAIM = re.compile(
    r"\bI(?: will|'ll| am|'m| have|'ve)(?: now)?(?: going to)? "
    r"(?:clos|delet|restart|shut|remov|install|uninstall|clear|clean|chang|stop|kill)",
    re.IGNORECASE,
)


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


def known_figures(data: Iterable[object], texts: Iterable[str] = ()) -> Figures:
    """The figures that tool data and the given texts support."""
    known: set[tuple[float, str]] = set()
    for item in data:
        known |= _from_data(item)
    for text in texts:
        known |= _from_text(text)
    return frozenset(known)


def unverified_figures(
    answer: str,
    data: Iterable[object],
    texts: Iterable[str] = (),
    earlier: Figures = frozenset(),
) -> tuple[str, ...]:
    """Figures in the answer that no data, text or earlier reading supports."""
    known = known_figures(data, texts) | earlier
    unknown = {
        number + ("%" if unit == "%" else f" {unit}"): None
        for number, unit in _FIGURE.findall(answer)
        if not any(
            _unit(unit) == other and _matches(number, fact) for fact, other in known
        )
    }
    return tuple(unknown)


def claims_an_action(answer: str) -> bool:
    """True if the text says the assistant acts on the computer, which it never does."""
    return _ACTION_CLAIM.search(answer.replace("\u2019", "'")) is not None
