# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos display``: what the display tells and its touches."""

import asyncio
import errno
import io
import os
from collections.abc import Callable
from typing import Any, BinaryIO

import pytest

from reifeos import displaytest
from reifeos.display_firmware import MARKER_VARIABLE, marker
from reifeos.displaytest import button_text, event_text, show
from reifeos.hardware.nextion import (
    CommandTimeoutError,
    ConnectionFailedError,
    DisplayInfo,
    Event,
    EventHandler,
    EventType,
    Touch,
    TouchCoordinate,
    Value,
)

INFO = DisplayInfo(9600, "30614-0", "NX3224T024_011R", "163", "D264B8204F0E1828", "4194304")


class FakeClient:
    def __init__(self, on_event: EventHandler, *, fail: Exception | None = None) -> None:
        self.on_event = on_event
        self.fail = fail
        self.info: DisplayInfo | None = None
        self.closed = False
        self.page: Value | Exception = 9
        self.theme = "steak"

    async def connect(self) -> DisplayInfo:
        if self.fail is not None:
            raise self.fail
        self.info = INFO
        return INFO

    async def change_baudrate(self, baudrate: int) -> None:
        raise AssertionError("reifeos display keeps the speed")

    async def command(self, command: str) -> Value | bool | None:
        return True

    async def get(self, key: str) -> Value | bool | None:
        if key == MARKER_VARIABLE:
            return self.theme
        assert key == "dp"
        if isinstance(self.page, Exception):
            raise self.page
        return self.page

    async def set(self, key: str, value: Value) -> Value | bool | None:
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
        raise AssertionError("reifeos display sends no firmware")


def test_buttons_say_what_they_do() -> None:
    assert button_text(1, 7) == "zur Seite 2 (menu_fridge)"
    assert button_text(1, 8) == "Licht an/aus"
    assert button_text(17, 8) == "Sollwerte speichern"
    assert button_text(19, 8) == "Regelung starten/anhalten"
    assert button_text(1, 99) == "ohne Aufgabe"


def test_event_texts() -> None:
    assert event_text(Event(EventType.TOUCH, Touch(2, 7, 1))) == (
        "Seite 2, Taste 7 gedrückt: anderes Aussehen (Kühlschrank/Steak)"
    )
    assert event_text(Event(EventType.TOUCH, Touch(2, 7, 0))) == "Seite 2, Taste 7 losgelassen"
    assert event_text(Event(EventType.AUTO_SLEEP)) == (
        "Das Display schläft (nach 60 s ohne Berührung)."
    )
    assert event_text(Event(EventType.STARTUP)) == "Das Display ist neu gestartet."
    assert event_text(Event(EventType.SD_CARD_UPGRADE)) == "Ereignis SD_CARD_UPGRADE"


async def test_shows_what_the_display_tells() -> None:
    clients: list[FakeClient] = []

    def factory(handler: EventHandler) -> FakeClient:
        clients.append(FakeClient(handler))
        return clients[-1]

    out = io.StringIO()
    assert await show("/dev/serial0", 9600, watch=False, out=out, connection_factory=factory)
    assert out.getvalue().splitlines() == [
        "Display an /dev/serial0, 9600 Baud",
        "  Modell:        NX3224T024_011R",
        "  Version:       163",
        "  Seriennummer:  D264B8204F0E1828",
        "  Speicher:      4194304 Byte",
        "  Firmware:      Classic Pi-Ager",
        "  Seite:         9 (main_steak)",
    ]
    assert clients[0].closed


async def test_reifeos_own_firmware() -> None:
    def factory(handler: EventHandler) -> FakeClient:
        client = FakeClient(handler)
        client.page, client.theme = 16, marker()
        return client

    out = io.StringIO()
    assert await show("/dev/serial0", 9600, watch=False, out=out, connection_factory=factory)
    assert out.getvalue().splitlines()[-2:] == [
        "  Firmware:      ReifeOS",
        "  Seite:         16 (leer, dort zeichnet ReifeOS)",
    ]
    touch = TouchCoordinate(100, 20, 1)
    assert event_text(Event(EventType.TOUCH_COORDINATE, touch)) == "Berührt bei 100, 20"
    release = TouchCoordinate(100, 20, 0)
    assert event_text(Event(EventType.TOUCH_COORDINATE, release)) == "Losgelassen bei 100, 20"


async def test_page_unknown() -> None:
    def factory(handler: EventHandler) -> FakeClient:
        client = FakeClient(handler)
        client.page = CommandTimeoutError('Command "get dp" response was not received')
        return client

    out = io.StringIO()
    assert await show("/dev/serial0", 9600, watch=False, out=out, connection_factory=factory)
    assert "  Seite:         unbekannt (Command" in out.getvalue()


async def test_watch_prints_every_touch() -> None:
    clients: list[FakeClient] = []
    until = asyncio.Event()

    def factory(handler: EventHandler) -> FakeClient:
        clients.append(FakeClient(handler))
        return clients[-1]

    async def touch() -> None:
        while not clients or clients[0].info is None:  # noqa: ASYNC110 - waits for show()
            await asyncio.sleep(0)
        clients[0].on_event(Event(EventType.TOUCH, Touch(1, 8, 1)))
        clients[0].on_event(Event(EventType.TOUCH, Touch(1, 8, 0)))
        clients[0].on_event(Event(EventType.AUTO_WAKE))
        await asyncio.sleep(0.01)
        until.set()

    out = io.StringIO()
    toucher = asyncio.create_task(touch())
    assert await show(
        "/dev/serial0", 9600, watch=True, out=out, connection_factory=factory, until=until
    )
    await toucher
    lines = out.getvalue().splitlines()
    assert lines[7] == "Tasten drücken, Ende mit Ctrl+C. Die Seiten wechseln dabei nicht."
    assert [line[10:] for line in lines[8:]] == [
        "Seite 1, Taste 8 gedrückt: Licht an/aus",
        "Seite 1, Taste 8 losgelassen",
        "Das Display ist aufgewacht.",
    ]
    assert clients[0].closed


@pytest.mark.parametrize(
    ("error", "hint"),
    [
        (errno.ENOENT, "enable_uart=1"),
        (errno.EBUSY, "sudo systemctl stop reifeos"),
        (errno.EACCES, "Gruppe dialout"),
        (None, "auf keiner Geschwindigkeit"),
    ],
)
async def test_hints_without_display(error: int | None, hint: str) -> None:
    if error is None:
        failure = ConnectionFailedError("No baud rate suited")
    else:
        failure = ConnectionFailedError("Failed to open serial connection")
        failure.__cause__ = OSError(error, os.strerror(error))
    clients: list[FakeClient] = []

    def factory(handler: EventHandler) -> Any:
        clients.append(FakeClient(handler, fail=failure))
        return clients[-1]

    out = io.StringIO()
    assert not await show("/dev/ttyAMA0", 9600, watch=True, out=out, connection_factory=factory)
    assert out.getvalue().startswith("Kein Display an /dev/ttyAMA0: ")
    assert hint in out.getvalue()
    assert clients[0].closed


def test_ctrl_c_ends_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(coroutine: Any) -> bool:
        coroutine.close()
        raise KeyboardInterrupt

    monkeypatch.setattr(asyncio, "run", interrupted)
    out = io.StringIO()
    assert displaytest.run("/dev/serial0", 9600, watch=True, out=out)
    assert out.getvalue() == "\n"
