# SPDX-License-Identifier: GPL-3.0-only
"""When the Pi opens its hotspot and when it tries its WLAN again (step 5.1)."""

import asyncio
import copy
from typing import Any

import pytest

from reifeos.helper.protocol import HelperError
from reifeos.netwatch import NetworkWatch, online

OFFLINE: dict[str, Any] = {
    "wifi": {"device": "wlan0", "state": "disconnected", "connection": ""},
    "hotspot": {"configured": False, "active": False, "open": False, "clients": 0},
    "ethernet": [{"device": "eth0", "state": "unavailable", "addresses": []}],
    "saved": [],
}


class FakeHelper:
    def __init__(self) -> None:
        self.status = copy.deepcopy(OFFLINE)
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.fail: str | None = None

    async def call(self, action: str, args: dict[str, Any] | None = None) -> Any:
        if self.fail:
            raise HelperError(self.fail)
        self.calls.append((action, args))
        if action == "network.status":
            return copy.deepcopy(self.status)
        if action == "hotspot.fallback":
            assert args is not None
            ssid = "ReifeOS-Einrichtung" if args["open"] else "Reifeschrank"
            self.status["hotspot"] |= {"active": True, "open": args["open"]}
            self.status["wifi"]["state"] = "connected"
            return {"switching": True, "address": "10.42.0.1", "ssid": ssid}
        if action == "wifi.retry":
            self.status["hotspot"] |= {"active": False, "open": False}
            self.status["wifi"]["state"] = "disconnected"
            return {"switching": True}
        raise AssertionError(action)

    def actions(self) -> list[str]:
        return [action for action, _ in self.calls if action != "network.status"]


class FakeEvents:
    def __init__(self) -> None:
        self.emitted: list[tuple[str, str, str]] = []

    async def emit(self, kind: str, severity: Any, message: str = "") -> None:
        self.emitted.append((kind, severity, message))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def helper() -> FakeHelper:
    return FakeHelper()


@pytest.fixture
def events() -> FakeEvents:
    return FakeEvents()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _watch(
    helper: FakeHelper, events: FakeEvents, clock: Clock, *, set_up: bool = False
) -> NetworkWatch:
    async def is_set_up() -> bool:
        return set_up

    return NetworkWatch(helper, is_set_up, events, port=8080, clock=clock)


async def _run_for(watch: NetworkWatch, clock: Clock, seconds: float, step: float = 15) -> None:
    """Checks every ``step`` from now to now + ``seconds`` (both included)."""
    end = clock.now + seconds
    while clock.now <= end:
        await watch.check()
        clock.now += step


def test_online_means_a_wlan_or_a_cable() -> None:
    assert not online(OFFLINE)
    wlan = copy.deepcopy(OFFLINE)
    wlan["wifi"]["state"] = "connected"
    assert online(wlan)
    wlan["hotspot"]["active"] = True  # connected, but as the access point
    assert not online(wlan)
    cable = copy.deepcopy(OFFLINE)
    cable["ethernet"][0]["state"] = "connected"
    assert online(cable)


async def test_first_start_opens_the_setup_hotspot_after_90_s(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 89)
    assert helper.actions() == []
    clock.now += 1
    await watch.check()
    assert helper.calls[-1] == ("hotspot.fallback", {"open": True})
    assert events.emitted == [
        (
            "network_changed",
            "warning",
            "Kein Netz: Einrichtungs-Hotspot „ReifeOS-Einrichtung“ ohne Passwort gestartet, "
            "ReifeOS unter http://10.42.0.1:8080.",
        )
    ]
    await _run_for(watch, clock, 600)  # it runs, nobody asks for it again
    assert helper.actions() == ["hotspot.fallback"]


async def test_a_pi_in_its_network_opens_nothing(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["ethernet"][0]["state"] = "connected"
    await _run_for(_watch(helper, events, clock), clock, 3600)
    assert helper.actions() == []


async def test_after_setup_only_the_hotspot_with_password_comes(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["hotspot"]["configured"] = True
    watch = _watch(helper, events, clock, set_up=True)
    await _run_for(watch, clock, 599)
    assert helper.actions() == []
    clock.now += 1
    await watch.check()
    assert helper.calls[-1] == ("hotspot.fallback", {"open": False})
    assert events.emitted[0][2].startswith("Seit 10 Minuten kein Netz: Hotspot „Reifeschrank“")


async def test_after_setup_without_a_hotspot_the_pi_waits_for_its_wlan(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    await _run_for(_watch(helper, events, clock, set_up=True), clock, 3600)
    assert helper.actions() == []


async def test_a_short_gap_does_not_open_the_hotspot(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 60)
    helper.status["wifi"]["state"] = "connected"
    await _run_for(watch, clock, 30)
    helper.status["wifi"]["state"] = "disconnected"
    await _run_for(watch, clock, 60)  # 60 s again, not 150 s in all
    assert helper.actions() == []


async def test_an_empty_hotspot_gives_the_known_wlan_another_try(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["saved"] = [{"name": "preconfigured", "ssid": "Home"}]
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 90)
    assert helper.actions() == ["hotspot.fallback"]
    await _run_for(watch, clock, 300)
    assert helper.actions() == ["hotspot.fallback", "wifi.retry"]
    # the WLAN does not come within 120 s: the hotspot is back at once
    await _run_for(watch, clock, 120)
    assert helper.actions() == ["hotspot.fallback", "wifi.retry", "hotspot.fallback"]


async def test_the_open_hotspot_of_the_first_start_outlasts_the_password(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    """Set up, but neither WLAN nor emergency hotspot yet: the open one comes back."""
    helper.status["saved"] = [{"name": "preconfigured", "ssid": "Home"}]
    set_up = False

    async def is_set_up() -> bool:
        return set_up

    watch = NetworkWatch(helper, is_set_up, events, port=8080, clock=clock)
    await _run_for(watch, clock, 90)
    set_up = True  # the password from the assistant
    await _run_for(watch, clock, 420)
    assert helper.calls[-1] == ("hotspot.fallback", {"open": True})
    # with the emergency hotspot set up, that one takes over after the next try
    helper.status["hotspot"]["configured"] = True
    await _run_for(watch, clock, 420)
    assert helper.actions() == ["hotspot.fallback", "wifi.retry"] * 2 + ["hotspot.fallback"]
    assert helper.calls[-1] == ("hotspot.fallback", {"open": False})


async def test_the_wlan_that_comes_back_ends_the_retries(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["saved"] = [{"name": "preconfigured", "ssid": "Home"}]
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 405)
    assert helper.actions() == ["hotspot.fallback", "wifi.retry"]
    helper.status["wifi"]["state"] = "connected"
    await _run_for(watch, clock, 3600)
    assert helper.actions() == ["hotspot.fallback", "wifi.retry"]


async def test_nobody_is_pushed_out_of_the_hotspot(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["saved"] = [{"name": "preconfigured", "ssid": "Home"}]
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 90)
    helper.status["hotspot"]["clients"] = 1  # a phone in the assistant
    await _run_for(watch, clock, 3600)
    helper.status["hotspot"]["clients"] = None  # iw cannot tell
    await _run_for(watch, clock, 3600)
    assert helper.actions() == ["hotspot.fallback"]
    helper.status["hotspot"]["clients"] = 0
    await _run_for(watch, clock, 300)  # 5 minutes from when it became empty
    assert helper.actions() == ["hotspot.fallback", "wifi.retry"]


async def test_without_a_known_wlan_the_hotspot_stays(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    watch = _watch(helper, events, clock)
    await _run_for(watch, clock, 7200)
    assert helper.actions() == ["hotspot.fallback"]


async def test_a_hotspot_started_in_the_browser_ends_when_nobody_uses_it(
    helper: FakeHelper, events: FakeEvents, clock: Clock
) -> None:
    helper.status["saved"] = [{"name": "preconfigured", "ssid": "Home"}]
    helper.status["hotspot"] |= {"configured": True, "active": True}
    helper.status["wifi"]["state"] = "connected"
    await _run_for(_watch(helper, events, clock, set_up=True), clock, 300)
    assert helper.actions() == ["wifi.retry"]


async def test_no_wlan_no_hotspot(helper: FakeHelper, events: FakeEvents, clock: Clock) -> None:
    helper.status["wifi"] = None
    await _run_for(_watch(helper, events, clock), clock, 3600)
    assert helper.actions() == []


async def test_a_missing_helper_is_logged_once(
    helper: FakeHelper, events: FakeEvents, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    helper.fail = "Der Systemhelfer läuft nicht"
    watch = _watch(helper, events, clock)
    watch.poll_s = 0
    task = asyncio.create_task(watch.run())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    warnings = [r for r in caplog.records if "Systemhelfer" in r.getMessage()]
    assert len(warnings) == 1
