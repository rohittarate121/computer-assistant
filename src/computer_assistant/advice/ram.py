"""RAM advice from fixed rules. The AI will explain it, but never decides it.

One reading shows how busy the memory is now, not how it usually is, so the
wording never goes further than that.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from statistics import median
from typing import Any

BUSY_PERCENT = 70.0
TIGHT_PERCENT = 85.0


class Pressure(StrEnum):
    UNKNOWN = "unknown"
    COMFORTABLE = "comfortable"
    BUSY = "busy"
    TIGHT = "tight"


class Upgrade(StrEnum):
    UNKNOWN = "unknown"
    ADD_MODULE = "add_module"
    REPLACE_MODULES = "replace_modules"
    AT_MAXIMUM = "at_maximum"


_VERDICTS = {
    Pressure.TIGHT: (
        "Verdict: NOT PROVEN that you need more RAM. It is very full now, "
        "but one reading is not enough."
    ),
    Pressure.BUSY: (
        "Verdict: NOT PROVEN that you need more RAM. It is fairly busy now, "
        "but one reading is not enough."
    ),
    Pressure.COMFORTABLE: "Verdict: this reading gives no reason to buy more RAM.",
    Pressure.UNKNOWN: "Verdict: I CANNOT TELL, because memory usage is missing.",
}


@dataclass(frozen=True)
class RamAdvice:
    pressure: Pressure
    upgrade: Upgrade
    lines: tuple[str, ...]


def _pressure(memory: Mapping[str, Any]) -> tuple[Pressure, str]:
    used = memory.get("used_percent")
    if used is None:
        return Pressure.UNKNOWN, "I could not read how much memory is in use."
    now = f"Memory in use right now: {used}%."
    usable, available = memory.get("usable_gb"), memory.get("available_gb")
    if usable is not None and available is not None:
        # "GB" follows both numbers, so the figure check can read each one.
        in_use = round(usable - available, 1)
        now = f"{now[:-1]} ({in_use} GB used of {usable} GB usable)."
    if used >= TIGHT_PERCENT:
        return Pressure.TIGHT, f"{now} That is very high."
    if used >= BUSY_PERCENT:
        return Pressure.BUSY, f"{now} That is fairly busy."
    return Pressure.COMFORTABLE, f"{now} There is room to spare."


def _upgrade(slots: Mapping[str, Any]) -> tuple[Upgrade, str]:
    """A plain yes or no first, so there is nothing for a model to work out."""
    total = slots.get("slots_total")
    used = slots.get("slots_used")
    installed = slots.get("modules_total_gb")
    maximum = slots.get("reported_max_gb")
    if total is None or used is None or installed is None or maximum is None:
        return Upgrade.UNKNOWN, "I could not tell whether this computer can take more."
    if installed >= maximum:
        return Upgrade.AT_MAXIMUM, (
            f"Can you add more RAM? NO. The reported maximum of {maximum} GB "
            "is already installed."
        )
    limit = (
        f"The firmware reports up to {maximum} GB in total ({installed} GB installed "
        "now), but the computer maker's limit can be lower."
    )
    question = "Can you add RAM without removing any?"
    if used < total:
        free = f"Free slots: {total - used} of {total}."
        return Upgrade.ADD_MODULE, f"{question} YES. {free} {limit}"
    return Upgrade.REPLACE_MODULES, (
        f"{question} NO. No slot is free, so modules would have to be replaced. {limit}"
    )


def ram_advice(
    memory: Mapping[str, Any] | None, slots: Mapping[str, Any] | None
) -> RamAdvice:
    """Missing facts give an "unknown" answer, never a guess."""
    pressure, pressure_line = _pressure(memory or {})
    upgrade, upgrade_line = _upgrade(slots or {})
    lines = [_VERDICTS[pressure], pressure_line, upgrade_line]
    if pressure in (Pressure.BUSY, Pressure.TIGHT):
        lines.append(
            "This is a single reading. Check again later while you work as usual, "
            "with your normal programs open."
        )
    if upgrade in (Upgrade.ADD_MODULE, Upgrade.REPLACE_MODULES):
        lines.append(
            "Confirm the limit and the module type with the computer maker first."
        )
    return RamAdvice(pressure, upgrade, tuple(lines))


def _fact(label: str, value: float | None, note: str) -> str:
    """One labelled line. A value that was not read is "unknown", never a guess."""
    shown = "unknown" if value is None else f"{value} GB ({note})"
    return f"{label:<11}{shown}"


def memory_fact_lines(
    memory: Mapping[str, Any] | None, slots: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """The memory figures for the user, each under its own label.

    "Installed" is the physical modules. "Usable" is what the operating system can
    use, which is often a little less. The AI never writes these lines.
    """
    memory, slots = memory or {}, slots or {}
    usable, available = memory.get("usable_gb"), memory.get("available_gb")
    percent = memory.get("used_percent")
    in_use = None
    if usable is not None and available is not None:
        in_use = round(usable - available, 1)
    share = "now" if percent is None else f"now, {percent}% of usable"
    return (
        _fact("Installed:", slots.get("modules_total_gb"), "the memory modules"),
        _fact("Usable:", usable, "what the operating system can use"),
        _fact("In use:", in_use, share),
        _fact("Available:", available, "now"),
        _fact(
            "Maximum:",
            slots.get("reported_max_gb"),
            "firmware's figure; the maker's limit can be lower",
        ),
    )


MIN_READINGS = 12  # two minutes, at one reading every 10 seconds


def sampled_advice(
    percents: Sequence[float], slots: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """The verdict for memory readings taken over a few minutes of normal work."""
    if not percents:
        return ("Verdict: I CANNOT TELL. No memory reading worked.",)
    total = len(percents)
    full = sum(percent >= TIGHT_PERCENT for percent in percents)
    typical = round(median(percents), 1)
    if total < MIN_READINGS:
        verdict = "NOT PROVEN. There are too few readings; measure 2 minutes or more."
    elif full * 4 >= total * 3:  # three readings in four, or more
        verdict = (
            "LIKELY YES, more RAM would help. Memory was very full most of the time."
        )
    elif full:
        verdict = "NOT CLEAR. Memory was very full only some of the time."
    elif typical >= BUSY_PERCENT:
        verdict = (
            "NO SIGN YET that you need more RAM. Memory was busy, but never very full."
        )
    else:
        verdict = "NO SIGN that you need more RAM in this period."
    return (
        f"Verdict: {verdict}",
        (
            f"Readings: {total}. Lowest {min(percents)}%, typical {typical}%, "
            f"highest {max(percents)}%."
        ),
        f"Very full ({TIGHT_PERCENT}% or more) in {full} of {total} readings.",
        _upgrade(slots or {})[1],
        "This covers only the minutes measured, so measure during your normal work.",
        "Confirm the limit and the module type with the computer maker first.",
    )
