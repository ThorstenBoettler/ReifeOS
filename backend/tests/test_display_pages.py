# SPDX-License-Identifier: GPL-3.0-only
"""ReifeOS' own pages on a display that really draws (tests/nextion_screen.py)."""

import asyncio
import contextlib
import io
import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any, BinaryIO

import pytest

from conftest import VirtualTime
from nextion_screen import SAMPLE, Screen
from reifeos.display import DisplayPages, NextionDisplay, firmware_look
from reifeos.display_canvas import Canvas
from reifeos.display_firmware import CANVAS_PAGE, MARKER_VARIABLE
from reifeos.display_pages import (
    CHIPS,
    DRAW_BAUDRATE,
    LIGHT_TIMEOUT_S,
    SAVED_S,
    SURE_S,
    ReifePages,
    Setpoints,
    View,
    decimal,
    grams,
    next_step,
    stepped,
)
from reifeos.display_sheets import load
from reifeos.hardware import (
    DisplayOptions,
    DisplayProblem,
    DisplayProgram,
    DisplayValues,
    Relay,
)
from reifeos.hardware.nextion import (
    EOL,
    CommandFailedError,
    CommandTimeoutError,
    DisplayInfo,
    Event,
    EventHandler,
    EventType,
    NextionError,
    Touch,
    TouchCoordinate,
    Value,
)
from test_hardware_nextion import FakeNextion, FakePort

FREE = replace(SAMPLE, program=None)
"""No program runs, so the setpoints can be changed."""
START, VALUES, CONTROL, MORE, LIGHT = ((64 * i + 30, 215) for i in range(5))
"""Where the bar at the bottom is touched."""
TEMPERATURE_MINUS, TEMPERATURE_PLUS = (160, 30), (285, 30)
HUMIDITY_PLUS = (285, 85)
MODE, STOP, SAVE = (150, 130), (80, 172), (240, 172)
SENSOR = DisplayProblem("climate_sensor_failed", "Klimasensor antwortet nicht", "Alles ist aus.")


class FakeCabinet:
    def __init__(self, values: DisplayValues = SAMPLE) -> None:
        self.values = values
        self.options = DisplayOptions()
        self.done: list[tuple[Any, ...]] = []
        self.refuse = False

    def display_values(self) -> DisplayValues:
        return self.values

    def change(self, **changes: Any) -> None:
        self.values = replace(self.values, **changes)

    async def set_light(self, on: bool) -> None:
        self.done.append(("light", on))
        self.change(light=on)

    async def set_running(self, running: bool) -> None:
        self.done.append(("running", running))
        self.change(running=running, program=self.values.program if running else None)

    async def program_running(self) -> bool:
        return self.values.program is not None

    async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
        if self.refuse:
            return False
        self.done.append(("save", temperature, humidity, mode))
        self.change(temperature_setpoint=temperature, humidity_setpoint=humidity, mode=mode)
        return True

    async def display_options(self) -> DisplayOptions:
        return self.options

    async def save_display_options(self, options: DisplayOptions) -> None:
        self.done.append(("options", options.dark_after_s))
        self.options = options


class FakeSystem:
    def __init__(self) -> None:
        self.answer = ("Werkstatt", "192.168.1.20")

    def pi_model(self) -> str:
        return "Raspberry Pi Zero 2 W Rev 1.0"

    async def network(self) -> tuple[str, str]:
        return self.answer


class Bench:
    """Display, cabinet and pages, with a clock that ticks like the display task."""

    def __init__(self, values: DisplayValues = SAMPLE) -> None:
        self.screen = Screen()
        self.cabinet = FakeCabinet(values)
        self.system = FakeSystem()
        self.pages = ReifePages(
            self.screen, self.cabinet, version="1.2.3", system=self.system, web_port=8080
        )

    async def press(self, at: tuple[int, int], down: bool = True) -> None:
        touch = TouchCoordinate(*at, int(down))
        await self.pages.handle(Event(EventType.TOUCH_COORDINATE, touch))

    async def tap(self, *places: tuple[int, int]) -> None:
        for at in places:
            await self.press(at)
            await self.press(at, down=False)

    async def wait(self, seconds: float) -> None:
        """Time goes by, with everything that is due in it."""
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while (due := self.pages.due()) is not None and due <= end:
            await asyncio.sleep(due - loop.time())
            await self.pages.tick()
        await asyncio.sleep(end - loop.time())

    async def sent(self) -> list[str]:
        """What a refresh sends."""
        before = len(self.screen.log)
        await self.pages.refresh()
        return self.screen.log[before:]

    async def check(self) -> None:
        """Nothing is left to send, and the display looks like one drawn from the start."""
        assert await self.sent() == []
        shown = self.screen.points[:]
        self.screen.restart()
        await self.pages.refresh()
        assert self.screen.points == shown
        assert await self.sent() == []


# --- start --------------------------------------------------------------------------------


def test_sets_the_display_up(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        bench.cabinet.options = DisplayOptions(300)
        await bench.pages.start()
        screen = bench.screen
        assert screen.baudrates == [DRAW_BAUDRATE]
        assert screen.page == CANVAS_PAGE
        assert not screen.timer
        assert screen.settings == {"dim": 100, "thsp": 0, "sleep": 0, "sendxy": 1}
        await bench.check()

    virtual_time.run(run())


def test_only_what_changed_is_sent(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        assert await bench.sent() == []
        bench.cabinet.change(relays={Relay.COOLING: False, Relay.CIRCULATION_FAN: True})
        assert len(await bench.sent()) == 1  # one symbol
        bench.cabinet.change(temperature=12.51)  # 12,4 -> 12,5
        sent = await bench.sent()
        assert 1 <= len(sent) <= 6
        assert all(command.startswith(("xpic", "fill")) for command in sent)
        await bench.check()

    virtual_time.run(run())


STEPS: list[tuple[str, Callable[[Bench], Any]]] = [
    ("colder", lambda b: b.cabinet.change(temperature=-2.44, humidity=100.0)),
    ("no sensor", lambda b: b.cabinet.change(temperature=None, humidity=None)),
    ("again", lambda b: b.cabinet.change(temperature=9.96, humidity=5.2)),
    ("next day", lambda b: b.cabinet.change(program=DisplayProgram("Coppa", 6, 22))),
    ("long", lambda b: b.cabinet.change(program=DisplayProgram("Ein langer Name", 99, 120))),
    ("no program", lambda b: b.cabinet.change(program=None)),
    ("stopped", lambda b: b.cabinet.change(running=False)),
    ("offline", lambda b: setattr(b.system, "answer", ("", ""))),
    ("values", lambda b: b.tap(VALUES)),
    ("probe fails", lambda b: b.cabinet.change(meat=(None, 11.8, None, None))),
    ("more scales", lambda b: b.cabinet.change(weights=(980.0, 12840.0, None))),
    ("next screen", lambda b: b.tap((100, 100))),
    ("last screen", lambda b: b.tap(VALUES)),
    ("first screen", lambda b: b.tap(VALUES)),
    ("no room sensor", lambda b: b.cabinet.change(external_sensor=False)),
    ("control", lambda b: b.tap(CONTROL)),
    ("start", lambda b: b.tap(STOP)),
    ("edit", lambda b: b.tap(TEMPERATURE_PLUS, HUMIDITY_PLUS, MODE)),
    ("save", lambda b: b.tap(SAVE)),
    ("saved", lambda b: b.wait(SAVED_S)),
    ("half", lambda b: b.cabinet.change(temperature_setpoint=12.5)),
    ("sure", lambda b: b.tap(STOP)),
    ("not sure", lambda b: b.wait(SURE_S)),
    ("program", lambda b: b.cabinet.change(program=DisplayProgram("Coppa", 1, 1))),
    ("no settings", lambda b: b.cabinet.change(program=None, temperature_setpoint=None)),
    ("more, offline", lambda b: b.tap(MORE)),
    ("online", lambda b: setattr(b.system, "answer", ("Keller", "10.0.0.7"))),
    ("other network", lambda b: setattr(b.system, "answer", ("", "192.168.178.123"))),
    ("options", lambda b: b.tap((80, 172), (240, 172))),
    ("no web", lambda b: setattr(b.pages, "web_port", None)),
    ("problem", lambda b: b.cabinet.change(problem=SENSOR)),
    ("light", lambda b: b.tap(LIGHT)),
    ("confirmed", lambda b: b.tap((160, 165))),
    ("over", lambda b: b.cabinet.change(problem=None)),
]


def test_nothing_is_left_over_from_before(virtual_time: VirtualTime) -> None:
    """Whatever happened, the display looks as if it had been drawn from the start."""

    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        for name, step in STEPS:
            result = step(bench)
            if result is not None:
                await result
            await bench.pages.refresh()
            try:
                await bench.check()
            except AssertionError as exc:  # pragma: no cover - only if it fails
                raise AssertionError(f"after {name!r}: {exc}") from exc

    virtual_time.run(run())


def test_starts_again_after_a_power_cut(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        shown = bench.screen.points[:]
        bench.screen.restart()
        await bench.pages.refresh()  # it notices by the page
        assert bench.screen.points == shown
        bench.screen.restart()
        await bench.pages.handle(Event(EventType.STARTUP))
        assert bench.screen.points == shown
        bench.screen.restart()
        await bench.pages.handle(Event(EventType.TOUCH, Touch(0, 1, 1)))
        assert bench.screen.points == shown

    virtual_time.run(run())


def test_draws_everything_again_after_a_failure(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        shown = bench.screen.points[:]
        bench.screen.failure = CommandTimeoutError("no answer")
        with pytest.raises(NextionError):
            await bench.pages.refresh()
        assert bench.pages.due() is None  # nothing to do by the clock while it is gone
        await bench.tap(CONTROL)  # nobody knows what was touched
        assert bench.pages.view is View.START
        bench.screen.failure = None
        bench.screen.points = Screen().points
        await bench.pages.refresh()
        assert bench.screen.points == shown

    virtual_time.run(run())


def test_offline(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.wait(60)
        assert bench.screen.settings["dim"] == 0
        await bench.pages.show_offline()
        assert bench.screen.settings["dim"] == 100
        # nothing but two lines of text
        rows = {
            i // 320 for i, point in enumerate(bench.screen.points) if point != load().colors["bg"]
        }
        assert min(rows) > 90
        assert max(rows) < 140

    virtual_time.run(run())


# --- light and dark -----------------------------------------------------------------------


def test_goes_dark_and_the_first_touch_only_lights_up(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench(FREE)
        await bench.pages.start()
        await bench.wait(50)
        await bench.tap(CONTROL)
        await bench.wait(59)
        assert bench.screen.settings["dim"] == 100
        await bench.tap(TEMPERATURE_PLUS)
        await bench.wait(60)
        assert bench.pages.dark
        assert bench.screen.settings["dim"] == 0
        assert bench.pages.view is View.START  # and what was not saved is gone
        await bench.check()
        assert bench.screen.settings["dim"] == 0
        await bench.tap(LIGHT)
        assert bench.screen.settings["dim"] == 100
        assert bench.cabinet.done == []
        await bench.tap(LIGHT)
        assert bench.cabinet.done == [("light", True)]

    virtual_time.run(run())


def test_never_dark(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        bench.cabinet.options = DisplayOptions(0)
        await bench.pages.start()
        await bench.wait(100000)
        assert bench.screen.settings["dim"] == 100

    virtual_time.run(run())


def test_dark_time_is_kept(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.tap(MORE, (80, 172))
        assert bench.cabinet.options == DisplayOptions(300)
        await bench.tap((240, 172), (240, 172), (160, 172))
        assert bench.cabinet.options == DisplayOptions(60)

    virtual_time.run(run())


def test_the_display_is_never_dimmed(virtual_time: VirtualTime) -> None:
    """Dimmed, the display in the cabinet reports touches only at its right edge."""

    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.tap(MORE, *((x, y) for x in range(5, 320, 30) for y in range(5, 200, 30)))
        await bench.wait(1000)
        await bench.tap(LIGHT)
        await bench.pages.show_offline()
        levels = {text for text in bench.screen.log if text.startswith("dim=")}
        assert levels == {"dim=0", "dim=100"}

    virtual_time.run(run())


def test_light_for_ten_minutes(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.tap(LIGHT)
        assert bench.pages.light_on
        await bench.wait(LIGHT_TIMEOUT_S - 1)
        assert bench.cabinet.done == [("light", True)]
        bench.screen.failure = CommandTimeoutError("no answer")
        with pytest.raises(NextionError):
            await bench.pages.refresh()
        await bench.wait(1)  # also without the display
        assert bench.cabinet.done == [("light", True), ("light", False)]
        assert not bench.pages.light_on

    virtual_time.run(run())


def test_light_turned_off_in_the_browser(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.tap(LIGHT, LIGHT)
        assert bench.cabinet.done == [("light", True), ("light", False)]
        await bench.tap(LIGHT)
        bench.cabinet.change(light=False)
        await bench.pages.refresh()
        assert not bench.pages.light_on
        bench.cabinet.change(light=True)  # turned on in the browser: without a limit
        await bench.pages.refresh()
        await bench.wait(LIGHT_TIMEOUT_S + 1)
        assert len(bench.cabinet.done) == 3
        await bench.tap(LIGHT)  # only lights the display up
        await bench.tap(LIGHT)
        assert bench.cabinet.done[-1] == ("light", False)

    virtual_time.run(run())


# --- control ------------------------------------------------------------------------------


def test_change_and_save_setpoints(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench(FREE)
        await bench.pages.start()
        await bench.tap(CONTROL, SAVE)
        assert bench.cabinet.done == []  # nothing changed yet
        await bench.tap(TEMPERATURE_PLUS, TEMPERATURE_PLUS, TEMPERATURE_MINUS, HUMIDITY_PLUS, MODE)
        assert bench.cabinet.done == []
        await bench.tap(SAVE)
        assert bench.cabinet.done == [("save", 13.0, 81.0, 0)]
        await bench.tap(SAVE)
        assert len(bench.cabinet.done) == 1
        bench.cabinet.refuse = True
        await bench.tap(MODE, SAVE)
        assert bench.pages._saved_text == "Nicht gespeichert"
        await bench.wait(SAVED_S)
        await bench.tap(MODE, START, CONTROL, SAVE)  # leaving the page forgets the change
        assert len(bench.cabinet.done) == 1

    virtual_time.run(run())


def test_holding_a_button_goes_on(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench(FREE)
        await bench.pages.start()
        await bench.tap(CONTROL)
        await bench.press(TEMPERATURE_PLUS)
        await bench.wait(0.4)
        assert bench.pages._edited == Setpoints(13.0, 80.0, 4)
        await bench.wait(1.2)
        assert bench.pages._edited is not None
        assert bench.pages._edited.temperature == 23.0
        await bench.press(TEMPERATURE_PLUS, down=False)
        await bench.wait(5)
        assert bench.pages._edited.temperature == 23.0
        await bench.press(TEMPERATURE_PLUS)
        await bench.wait(20)  # the release got lost: it stops at the limit
        assert bench.pages._edited.temperature == 70.0
        assert bench.pages._repeat_at is None

    virtual_time.run(run())


def test_no_setpoints_while_a_program_runs(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench(FREE)
        await bench.pages.start()
        await bench.tap(CONTROL, TEMPERATURE_PLUS)
        bench.cabinet.change(program=DisplayProgram("Coppa", 1, 30))  # started in the browser
        await bench.pages.refresh()
        await bench.tap(TEMPERATURE_PLUS, MODE, SAVE)
        assert bench.cabinet.done == []
        await bench.check()

    virtual_time.run(run())


def test_stopping_asks_once_more(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        await bench.pages.start()
        await bench.tap(CONTROL, STOP)
        await bench.wait(SURE_S)
        await bench.tap(STOP)
        assert bench.cabinet.done == []
        await bench.tap((300, 20), STOP)  # touching something else means no
        assert bench.cabinet.done == []
        await bench.tap(STOP)
        assert bench.cabinet.done == [("running", False)]
        await bench.tap(STOP)
        assert bench.cabinet.done == [("running", False), ("running", True)]

    virtual_time.run(run())


def test_tapping_the_stopped_line_opens_the_control(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench(replace(FREE, running=False))
        await bench.pages.start()
        await bench.tap((100, 15))
        assert bench.pages.view is View.CONTROL

    virtual_time.run(run())


# --- problems -----------------------------------------------------------------------------


def test_a_problem_covers_the_page_until_it_is_confirmed(virtual_time: VirtualTime) -> None:
    async def run() -> None:
        bench = Bench()
        colors = load().colors
        await bench.pages.start()
        await bench.wait(61)
        bench.cabinet.change(problem=SENSOR)
        await bench.pages.refresh()
        assert bench.screen.settings["dim"] == 100  # it lights up
        assert bench.screen.points[0] == colors["alarm"]
        await bench.wait(60)
        await bench.pages.refresh()
        assert bench.pages.dark  # but not all night long
        await bench.tap((160, 165))
        await bench.tap((160, 165))
        assert bench.screen.points[0] == colors["alarm"]  # a line on the start page
        assert bench.screen.points[320 * 34] == colors["bg"]
        await bench.pages.refresh()
        assert bench.screen.points[320 * 34] == colors["bg"]
        await bench.tap((100, 15))  # touching it shows it again
        assert bench.screen.points[320 * 34] == colors["alarm"]
        await bench.tap(VALUES)  # going on counts as confirmed
        assert bench.pages.view is View.VALUES
        assert bench.screen.points[0] == colors["bg"]
        bench.cabinet.change(problem=replace(SENSOR, kind="power_failed"))
        await bench.pages.refresh()
        assert bench.screen.points[0] == colors["alarm"]  # another one is news
        bench.cabinet.change(problem=None)
        await bench.pages.refresh()
        assert bench.screen.points[0] == colors["bg"]
        bench.cabinet.change(problem=SENSOR)
        await bench.pages.refresh()
        assert bench.screen.points[0] == colors["alarm"]  # and so is the same one later

    virtual_time.run(run())


# --- small things -------------------------------------------------------------------------


def test_numbers() -> None:
    assert decimal(12.36) == "12,4"
    assert decimal(-0.04) == "0,0"
    assert decimal(-0.4, 0) == "0"
    assert decimal(-10.0, 0) == "-10"
    assert decimal(None) == "--"
    assert grams(1482.4) == "1.482"
    assert grams(12) == "12"
    assert grams(None) == "--"
    assert next_step((100, 75, 50), 75) == 50
    assert next_step((100, 75, 50), 50) == 100
    assert next_step((100, 75, 50), 60) == 100
    assert stepped(12.5, 1, 0, 95) == 13
    assert stepped(12.5, -1, 0, 95) == 12
    assert stepped(12, -1, 0, 95) == 11
    assert stepped(95, 1, 0, 95) == 95


def test_every_relay_has_its_symbol() -> None:
    assert {relay for relay, _ in CHIPS} == set(Relay)


async def test_canvas_forgets_what_is_covered() -> None:
    screen = Screen()
    canvas = Canvas(screen.command, load())
    await canvas.clear("bg")
    await canvas.text("text", "Hallo", 20, 20, 100)
    await canvas.fill(10, 10, 200, 50, "accent")
    count = len(screen.log)
    await canvas.text("text", "Hallo", 20, 20, 100)
    assert len(screen.log) == count + 5
    await canvas.fill(10, 10, 200, 50, "accent")  # it is below the text and still there
    await canvas.fill(10, 10, 0, 50, "bg")
    assert len(screen.log) == count + 5


# --- the display task ---------------------------------------------------------------------


class Connected(Screen):
    """The screen as the connection of :class:`NextionDisplay`."""

    def __init__(self, on_event: EventHandler, theme: str | None = None) -> None:
        super().__init__(theme)
        self.on_event = on_event
        self.info: DisplayInfo | None = DisplayInfo(9600, model="NX3224K028_011R")
        self.next_theme: str | None = None
        self.closed = False

    async def connect(self) -> DisplayInfo:
        assert self.info is not None
        return self.info

    async def set(self, key: str, value: Value) -> Value | bool | None:
        self.log.append(f"{key}={value}")
        return True

    def shutdown(self) -> None:
        self.closed = True

    async def upload_firmware(
        self,
        file: BinaryIO,
        size: int,
        upload_baud: int = 115200,
        progress: Callable[[int], None] | None = None,
    ) -> None:
        assert self.next_theme is not None
        self.theme = self.next_theme
        self.restart()


async def running(
    test: Callable[[NextionDisplay, Connected, FakeCabinet], Any], theme: str | None = None
) -> Connected:
    """Run ``test`` while the display task runs."""
    screens: list[Connected] = []

    def connect(on_event: EventHandler) -> Connected:
        screens.append(Connected(on_event, theme))
        return screens[-1]

    display = NextionDisplay(
        version="1.2.3", system=FakeSystem(), connection_factory=connect, web_port=8080
    )
    cabinet = FakeCabinet(FREE)
    task = asyncio.create_task(display.run(cabinet))
    await asyncio.sleep(1)
    try:
        await test(display, screens[0], cabinet)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert display.look is None
    assert not display.connected
    assert screens[0].closed
    return screens[0]


def touch(at: tuple[int, int], down: bool = True) -> Event:
    return Event(EventType.TOUCH_COORDINATE, TouchCoordinate(*at, int(down)))


def test_the_display_task_with_reifeos_firmware(virtual_time: VirtualTime) -> None:
    async def test(display: NextionDisplay, screen: Connected, cabinet: FakeCabinet) -> None:
        assert display.look == "reifeos"
        assert isinstance(display.pages, ReifePages)
        screen.on_event(touch(CONTROL))
        screen.on_event(touch(CONTROL, down=False))
        screen.on_event(touch(TEMPERATURE_PLUS))
        await asyncio.sleep(1)  # held: repeated without any event
        screen.on_event(touch(TEMPERATURE_PLUS, down=False))
        screen.on_event(touch(SAVE))
        screen.on_event(touch(SAVE, down=False))
        await asyncio.sleep(0.1)
        assert cabinet.done == [("save", 18.0, 80.0, 4)]
        await asyncio.sleep(60)
        assert screen.settings["dim"] == 0
        cabinet.change(problem=SENSOR)  # a refresh lights it up, and it goes dark again
        await asyncio.sleep(4)
        assert screen.settings["dim"] == 100
        await asyncio.sleep(61)
        assert screen.settings["dim"] == 0

    screen = virtual_time.run(running(test))
    assert screen.settings["dim"] == 100  # the offline page
    assert screen.points[0] == load().colors["bg"]


def test_a_failing_display_does_not_keep_the_task_busy(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    async def test(display: NextionDisplay, screen: Connected, cabinet: FakeCabinet) -> None:
        screen.on_event(touch(LIGHT))
        screen.on_event(touch(LIGHT, down=False))
        await asyncio.sleep(1)
        screen.failure = CommandTimeoutError("no answer")
        await asyncio.sleep(LIGHT_TIMEOUT_S)
        assert cabinet.done == [("light", True), ("light", False)]
        screen.failure = None
        await asyncio.sleep(4)
        assert screen.page == CANVAS_PAGE

    caplog.set_level(logging.INFO, "reifeos.display")
    virtual_time.run(running(test))
    assert caplog.text.count("Display does not answer") == 1
    assert caplog.text.count("Display answers again") == 1


def test_new_firmware_brings_new_pages(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    async def test(display: NextionDisplay, screen: Connected, cabinet: FakeCabinet) -> None:
        assert (display.look, type(display.pages)) == ("pi_ager", DisplayPages)
        assert screen.baudrates == []
        screen.on_event(Event(EventType.TOUCH, Touch(1, 8, 1)))  # light on
        await asyncio.sleep(1)
        screen.next_theme = Screen().theme
        await display.upload_firmware(io.BytesIO(b"tft"), 3, lambda sent: None)
        assert (display.look, type(display.pages)) == ("reifeos", ReifePages)
        # the old pages took their timer with them, so the light is off
        assert cabinet.done == [("light", True), ("light", False)]
        assert screen.page == CANVAS_PAGE
        await asyncio.sleep(4)
        screen.next_theme = "ReifeOS0"
        await display.upload_firmware(io.BytesIO(b"tft"), 3, lambda sent: None)
        assert (display.look, type(display.pages)) == ("outdated", DisplayPages)

    virtual_time.run(running(test, theme="steak"))
    assert "from another ReifeOS version" in caplog.text


class Device(FakeNextion):
    """The screen behind the serial protocol, with its speed."""

    def __init__(self) -> None:
        super().__init__()
        self.screen = Screen()

    def power_cut(self) -> None:
        self.screen.restart()
        self.baudrate = 9600
        self.bkcmd = 2

    def answer(self, text: str) -> bytes | None:
        try:
            if text == "get dp":
                return b"\x71" + self.screen.page.to_bytes(4, "little") + EOL
            if text == f"get {MARKER_VARIABLE}":
                return b"\x70" + self.screen.theme.encode() + EOL
            if text.startswith(("page", "fill", "xpic", "tm0", "dim", "thsp", "sendxy")):
                with contextlib.suppress(StopIteration):  # it never waits
                    self.screen.command(text).send(None)
                return b"\x01" + EOL
        except CommandFailedError as exc:
            return bytes([exc.code]) + EOL
        return super().answer(text)


def test_over_the_serial_line(virtual_time: VirtualTime) -> None:
    """Protocol, speed and pages together, also when the display loses its power."""
    device = Device()
    cabinet = FakeCabinet(FREE)

    async def run() -> None:
        display = NextionDisplay(
            version="1.2.3",
            system=FakeSystem(),
            open_port=lambda path, baud, data: FakePort(device, baud, data),
            web_port=8080,
        )
        task = asyncio.create_task(display.run(cabinet))
        await asyncio.sleep(5)
        assert display.look == "reifeos"
        assert device.baudrate == DRAW_BAUDRATE
        shown = device.screen.points[:]
        device.push(b"\x67" + bytes((LIGHT[0] >> 8, LIGHT[0] & 255, 0, LIGHT[1], 1)) + EOL)
        await asyncio.sleep(1)
        assert cabinet.done == [("light", True)]
        cabinet.change(light=False)
        device.power_cut()
        await asyncio.sleep(12)
        assert device.baudrate == DRAW_BAUDRATE
        assert device.screen.points == shown
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(run())


async def test_firmware_without_the_marker_is_not_from_reifeos() -> None:
    class Other(Screen):
        async def get(self, key: str) -> Value | bool | None:
            return await super().get("unknown")

    assert await firmware_look(Other()) == "pi_ager"  # type: ignore[arg-type]
