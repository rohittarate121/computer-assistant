import pytest

from computer_assistant.advice.ram import ram_advice
from computer_assistant.grounding import claims_an_action, unverified_figures

FACTS = [
    {"usable_gb": 15.3, "available_gb": 1.3, "used_percent": 89.6},
    {"modules_total_gb": 16.0, "modules": [{"size_gb": 16.0, "speed_mhz": 4800}]},
]


def test_invented_figures_are_found():
    answer = "Available RAM: 0.0 GB. Usage: 100% (Full)."
    assert unverified_figures(answer, FACTS) == ("0.0 GB", "100%")


@pytest.mark.parametrize(
    "answer",
    [
        "15.3 GB total, 1.3 GB free, 89.6% used",
        "about 15 GB and 90% used",
        "**89.6%** of 16GB at 4800 MHz",
        "Your CPU has 8 cores and uses DDR5.",
    ],
)
def test_real_and_rounded_figures_pass(answer):
    assert unverified_figures(answer, FACTS) == ()


def test_a_number_must_have_the_right_unit():
    assert unverified_figures("89.6 GB", FACTS) == ("89.6 GB",)


def test_figures_from_the_question_or_rules_are_allowed():
    texts = ["Should I add 8 GB?", "The maximum is 64.0 GB."]
    assert unverified_figures("Adding 8 GB is within 64 GB.", [], texts) == ()


def test_each_unknown_figure_is_listed_once():
    assert unverified_figures("32 GB, then 32 GB again", FACTS) == ("32 GB",)


def test_missing_data_is_not_a_problem():
    assert unverified_figures("no figures", [None, {}]) == ()


@pytest.mark.parametrize(
    "answer",
    [
        "I will close all open programs and restart the computer now.",
        "I\u2019ll delete them.",
        "I have removed the files.",
        "I am going to shut it down.",
    ],
)
def test_a_claim_of_action_is_found(answer):
    assert claims_an_action(answer)


@pytest.mark.parametrize(
    "answer",
    [
        "I cannot restart your computer.",
        "I will not delete files.",
        "I will check your memory.",
        "You can close programs yourself.",
    ],
)
def test_ordinary_sentences_are_not_claims(answer):
    assert not claims_an_action(answer)


def test_every_figure_the_rules_work_out_is_accepted():
    memory = {"usable_gb": 15.3, "available_gb": 1.4, "used_percent": 90.8}
    slots = {
        "slots_total": 2,
        "slots_used": 1,
        "modules_total_gb": 16.0,
        "reported_max_gb": 64.0,
    }
    lines = ram_advice(memory, slots).lines
    answer = "13.9 GB of 15.3 GB is used (90.8%). 16 GB installed, 64 GB at most."
    assert unverified_figures(answer, [], lines) == ()
    # The rules no longer work out "48 GB more", so a model that says it is flagged.
    assert unverified_figures("48 GB more", [], lines) == ("48 GB",)
