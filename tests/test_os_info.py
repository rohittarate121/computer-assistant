import platform
import sys

import pytest

from computer_assistant.collectors.os_info import (
    OsInfo,
    collect_os_info,
    linux_info,
    parse_os_release,
    windows_info,
)
from computer_assistant.tools.registry import NoArguments, ToolUnavailable

UBUNTU = """\
PRETTY_NAME="Ubuntu 24.04.1 LTS"
NAME="Ubuntu"
VERSION_ID="24.04"
VERSION="24.04.1 LTS (Noble Numbat)"
ID=ubuntu
# a comment
HOME_URL="https://www.ubuntu.com/"
"""


def test_an_os_release_file_is_parsed():
    values = parse_os_release(UBUNTU)
    assert values["PRETTY_NAME"] == "Ubuntu 24.04.1 LTS"
    assert values["ID"] == "ubuntu"
    assert values["VERSION_ID"] == "24.04"


def test_odd_lines_in_an_os_release_file_are_ignored():
    values = parse_os_release(
        "no equals sign\nlower=case\n=novalue\nNAME='Fedora Linux'\n"
    )
    assert values == {"NAME": "Fedora Linux"}


def test_linux_facts_are_built_from_the_file():
    output = linux_info(parse_os_release(UBUNTU), "6.8.0-45-generic", "x86_64")
    assert output.data == {
        "system": "Linux",
        "name": "Ubuntu 24.04.1 LTS",
        "version": "24.04",
        "architecture": "x86_64",
        "kernel": "6.8.0-45-generic",
    }
    assert output.missing_fields == ()


def test_linux_without_an_os_release_file_is_honest_about_it():
    output = linux_info(None, "6.8.0", "aarch64")
    assert output.data["name"] == "Linux"
    assert output.missing_fields == ("distribution",)


@pytest.mark.parametrize(
    ("version", "edition", "name"),
    [
        ((10, 0, 26100), "Professional", "Windows 11 Pro"),
        ((10, 0, 22621), "Core", "Windows 11 Home"),
        ((10, 0, 19045), "Core", "Windows 10 Home"),
        ((10, 0, 19045), "Enterprise", "Windows 10 Enterprise"),
        ((10, 0, 22000), None, "Windows 11"),
        ((10, 0, 19045), "SomethingNew", "Windows 10 SomethingNew"),
    ],
)
def test_windows_names_are_worked_out_from_the_build(version, edition, name):
    output = windows_info(version, edition, "AMD64")
    assert output.data["name"] == name
    assert output.data["architecture"] == "AMD64"


def test_windows_version_is_the_full_build_number():
    assert windows_info((10, 0, 26100), "Core", "AMD64").data["version"] == "10.0.26100"


def test_the_computer_and_user_names_are_never_part_of_the_facts():
    assert set(OsInfo.model_fields) == {
        "system",
        "name",
        "version",
        "architecture",
        "kernel",
    }


@pytest.mark.skipif(
    not (sys.platform == "win32" or sys.platform.startswith("linux")),
    reason="only Windows and Linux are supported",
)
def test_the_real_collector_reads_this_machine():
    output = collect_os_info(NoArguments())
    assert output.data["system"] == platform.system()
    assert output.data["name"]
    OsInfo(**output.data)  # the data matches the model


def test_other_systems_are_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(ToolUnavailable):
        collect_os_info(NoArguments())
