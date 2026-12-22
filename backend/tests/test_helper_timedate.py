# SPDX-License-Identifier: GPL-3.0-only
"""Clock, time zone, restart and power off in the system helper (step 3.5)."""

from pathlib import Path

import pytest

from fakesystem import FakeSystem
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind
from reifeos.helper.timedate import Clock

NOW = 1766400000.0
OFFLINE = "Timezone=Europe/Berlin\nLocalRTC=no\nCanNTP=yes\nNTP=yes\nNTPSynchronized=no\n"


@pytest.fixture
def fake() -> FakeSystem:
    return FakeSystem().on("timedatectl", "show", stdout=OFFLINE)


@pytest.fixture
def zones(tmp_path: Path) -> Path:
    (tmp_path / "Europe").mkdir()
    (tmp_path / "Europe" / "Berlin").write_bytes(b"TZif")
    return tmp_path


@pytest.fixture
def clock(fake: FakeSystem, zones: Path) -> Clock:
    return Clock(fake, zoneinfo_dir=zones, clock=lambda: NOW, sleep=lambda seconds: None)


def test_status(clock: Clock) -> None:
    assert clock.status({}, []).result == {
        "time": int(NOW),
        "timezone": "Europe/Berlin",
        "ntp": True,
        "synchronized": False,
    }


def test_set_the_clock_without_internet(clock: Clock, fake: FakeSystem) -> None:
    fake.on("timedatectl", "set-ntp").on("timedatectl", "set-time")
    assert clock.set_time({"time": 1766403600}, []).result == {"time": 1766403600}
    assert fake.calls[1:] == [
        ["timedatectl", "set-ntp", "false"],
        ["timedatectl", "set-time", "@1766403600"],
        ["timedatectl", "set-ntp", "true"],
    ]


def test_ntp_comes_back_on_even_if_setting_fails(clock: Clock, fake: FakeSystem) -> None:
    fake.on("timedatectl", "set-ntp")
    fake.on("timedatectl", "set-time", returncode=1, stderr="Failed to set time: Access denied")
    with pytest.raises(HelperError, match="Access denied"):
        clock.set_time({"time": 1766403600}, [])
    assert fake.calls[-1] == ["timedatectl", "set-ntp", "true"]


def test_no_setting_while_the_internet_sets_the_clock(clock: Clock, fake: FakeSystem) -> None:
    fake.on(
        "timedatectl", "show", stdout=OFFLINE.replace("NTPSynchronized=no", "NTPSynchronized=yes")
    )
    with pytest.raises(HelperError, match="Internet") as error:
        clock.set_time({"time": 1766403600}, [])
    assert error.value.kind is Kind.CONFLICT
    assert fake.calls == [["timedatectl", "show"]]


def test_without_ntp_the_clock_is_just_set(clock: Clock, fake: FakeSystem) -> None:
    fake.on("timedatectl", "show", stdout=OFFLINE.replace("NTP=yes", "NTP=no"))
    fake.on("timedatectl", "set-time")
    clock.set_time({"time": 1766403600}, [])
    assert fake.calls[1:] == [["timedatectl", "set-time", "@1766403600"]]


@pytest.mark.parametrize("value", [None, "1766403600", True, 1600000000, 4102444800])
def test_impossible_times(clock: Clock, value: object) -> None:
    with pytest.raises(InvalidRequestError):
        clock.set_time({"time": value}, [])


def test_time_zone(clock: Clock, fake: FakeSystem) -> None:
    fake.on("timedatectl", "set-timezone")
    assert clock.set_zone({"zone": "Europe/Berlin"}, []).result == {"timezone": "Europe/Berlin"}
    assert fake.calls == [["timedatectl", "set-timezone", "Europe/Berlin"]]
    for zone in ("Europe/Paris", "../etc/passwd", "Europe/../../x", "", "-x"):
        with pytest.raises(InvalidRequestError, match="gibt es nicht"):
            clock.set_zone({"zone": zone}, [])


@pytest.mark.parametrize("command", ["reboot", "poweroff"])
def test_restart_and_power_off_go_after_the_answer(
    fake: FakeSystem, zones: Path, command: str
) -> None:
    slept: list[float] = []
    clock = Clock(fake, zoneinfo_dir=zones, sleep=slept.append)
    fake.on("systemctl")
    outcome = getattr(clock, command)({}, [])
    assert outcome.result == {"in_s": 2.0}
    assert fake.calls == []
    assert outcome.after is not None
    outcome.after()
    assert slept == [2.0]
    assert fake.calls == [["systemctl", command]]
