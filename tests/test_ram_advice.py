import pytest

from computer_assistant.advice.ram import (
    Pressure,
    Upgrade,
    memory_fact_lines,
    ram_advice,
    sampled_advice,
)

SLOTS = {
    "slots_total": 2,
    "slots_used": 1,
    "modules_total_gb": 16.0,
    "reported_max_gb": 64.0,
}


@pytest.mark.parametrize(
    ("used", "pressure"),
    [
        (0.0, Pressure.COMFORTABLE),
        (69.9, Pressure.COMFORTABLE),
        (70.0, Pressure.BUSY),
        (84.9, Pressure.BUSY),
        (85.0, Pressure.TIGHT),
        (100.0, Pressure.TIGHT),
    ],
)
def test_the_usage_levels(used, pressure):
    assert ram_advice({"used_percent": used}, SLOTS).pressure is pressure


@pytest.mark.parametrize(
    ("change", "upgrade"),
    [
        ({}, Upgrade.ADD_MODULE),
        ({"slots_used": 2}, Upgrade.REPLACE_MODULES),
        ({"reported_max_gb": 16.0}, Upgrade.AT_MAXIMUM),
    ],
)
def test_the_upgrade_options(change, upgrade):
    assert ram_advice({"used_percent": 50.0}, SLOTS | change).upgrade is upgrade


@pytest.mark.parametrize("missing", list(SLOTS))
def test_a_missing_slot_fact_means_unknown(missing):
    slots = {key: value for key, value in SLOTS.items() if key != missing}
    assert ram_advice({"used_percent": 50.0}, slots).upgrade is Upgrade.UNKNOWN


def test_no_facts_at_all_gives_no_guess():
    advice = ram_advice(None, None)
    assert advice.pressure is Pressure.UNKNOWN
    assert advice.upgrade is Upgrade.UNKNOWN


def test_high_usage_warns_that_it_is_one_reading():
    text = " ".join(ram_advice({"used_percent": 91.0}, SLOTS).lines)
    assert "91.0%" in text
    assert "single reading" in text
    assert "Free slots: 1 of 2" in text


def test_low_usage_does_not_push_an_upgrade():
    text = " ".join(ram_advice({"used_percent": 30.0}, SLOTS).lines)
    assert "no reason to buy" in text


def test_slot_advice_still_works_without_a_usage_reading():
    advice = ram_advice(None, SLOTS)
    assert advice.pressure is Pressure.UNKNOWN
    assert advice.upgrade is Upgrade.ADD_MODULE


def test_the_verdict_comes_first_and_high_usage_proves_nothing():
    lines = ram_advice({"used_percent": 99.0}, SLOTS).lines
    assert lines[0].startswith("Verdict: NOT PROVEN")


def test_the_code_does_the_subtraction_so_the_model_need_not():
    memory = {"usable_gb": 7.7, "available_gb": 3.1, "used_percent": 59.7}
    text = " ".join(ram_advice(memory, SLOTS).lines)
    assert "4.6 GB used of 7.7 GB" in text


@pytest.mark.parametrize(
    ("slots_used", "answer"),
    [(1, "without removing any? YES."), (2, "without removing any? NO.")],
)
def test_code_answers_yes_or_no_about_adding_ram(slots_used, answer):
    lines = ram_advice({"used_percent": 50.0}, SLOTS | {"slots_used": slots_used}).lines
    assert answer in " ".join(lines)


def test_every_memory_fact_has_its_own_label():
    memory = {"usable_gb": 15.3, "available_gb": 1.4, "used_percent": 90.8}
    assert memory_fact_lines(memory, SLOTS) == (
        "Installed: 16.0 GB (the memory modules)",
        "Usable:    15.3 GB (what the operating system can use)",
        "In use:    13.9 GB (now, 90.8% of usable)",
        "Available: 1.4 GB (now)",
        "Maximum:   64.0 GB (firmware's figure; the maker's limit can be lower)",
    )


def test_the_firmware_maximum_is_not_presented_as_certain():
    text = " ".join(ram_advice({"used_percent": 50.0}, SLOTS).lines)
    assert "firmware reports up to 64.0 GB" in text
    assert "maker's limit can be lower" in text
    assert "48.0 GB more" not in text


def test_a_fact_that_was_not_read_says_unknown():
    installed, usable, in_use, available, maximum = memory_fact_lines(
        {"usable_gb": 7.7}, None
    )
    assert "7.7 GB" in usable
    for line in (installed, in_use, available, maximum):
        assert line.endswith("unknown")


@pytest.mark.parametrize(
    ("percents", "verdict"),
    [
        ([90.0] * 12, "LIKELY YES"),
        ([90.0] * 9 + [60.0] * 3, "LIKELY YES"),  # exactly three in four
        ([90.0] * 8 + [60.0] * 4, "very full only some of the time"),
        ([90.0] + [60.0] * 11, "very full only some of the time"),
        ([75.0] * 12, "busy, but never very full"),
        ([40.0] * 12, "NO SIGN that"),
        ([99.0] * 11, "NOT PROVEN"),  # too few readings
        ([], "CANNOT TELL"),
    ],
)
def test_the_verdict_for_readings_over_time(percents, verdict):
    assert verdict in sampled_advice(percents, SLOTS)[0]


def test_readings_over_time_are_summed_up_by_code():
    lines = sampled_advice([60.0] * 6 + [90.0] * 6, SLOTS)
    assert "Lowest 60.0%, typical 75.0%, highest 90.0%" in lines[1]
    assert "in 6 of 12 readings" in lines[2]
    assert "without removing any? YES." in lines[3]
