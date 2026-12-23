# SPDX-License-Identifier: GPL-3.0-only
"""The Nextion protocol against Pi-Ager's unchanged code (tests/piager_nextion_reference.py).

Both clients talk to the same simulated display (:class:`FakeNextion`) through stand-in
serial ports; the bytes they send, what they return and the events they report must be
the same. The tests run in virtual time, so the timeouts of the protocol cost nothing.
"""

import asyncio
import errno
import importlib.util
import io
import os
import random
import struct
import types
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Final

import pytest

from conftest import VirtualTime
from reifeos.hardware import nextion
from reifeos.hardware.nextion import (
    EOL,
    CommandFailedError,
    CommandTimeoutError,
    ConnectionFailedError,
    DisplayInfo,
    Event,
    EventType,
    NextionClient,
    NextionError,
    PacketReader,
    Touch,
    TouchCoordinate,
)

REFERENCE = Path(__file__).with_name("piager_nextion_reference.py")
COMOK = b"comok 1,30614-0,NX3224T024_011R,163,61488,DE6064B7E70C6521,4194304"
ERROR_NAMES = {
    "ConnectionFailed": "ConnectionFailedError",
    "CommandFailed": "CommandFailedError",
    "CommandTimeout": "CommandTimeoutError",
}


def load_reference() -> Any:
    """Pi-Ager's display code; call it while the event loop runs."""
    spec = importlib.util.spec_from_file_location("piager_nextion_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class FakeNextion:
    """A display with Pi-Ager's firmware, as far as the protocol goes."""

    baudrate: int = 9600
    sleep: int = 0
    values: dict[str, int | str] = field(default_factory=dict)
    silent: set[str] = field(default_factory=set)
    """Instructions it does not answer."""
    silent_once: set[str] = field(default_factory=set)
    errors: dict[str, int] = field(default_factory=dict)
    errors_once: dict[str, int] = field(default_factory=dict)
    """Like :attr:`errors`, but only the first time."""
    missing: bool = False
    open_error: int | None = None
    """``errno`` when opening the port fails at every speed (ReifeOS only)."""
    unsupported: set[int] = field(default_factory=set)
    plain_connect: bool = True
    """Answers ``connect``; without it only the broadcast ``connect``."""
    broadcast_connect: bool = True
    """Answers the broadcast ``connect``; without it 0x1A, like the cabinet's display."""
    wake_up_s: float = 0.0
    """Answers nothing for this long after the first instruction, then all in turn."""
    lag_s: float = 0.0
    """Every answer comes this much later (the answers stay in order)."""
    _due: float = 0.0
    keeps_speed: bool = False
    """Ignores ``baud=...``."""
    chunks: random.Random | None = None
    """Splits what it sends into random pieces."""
    bkcmd: int = 2
    log: list[tuple[int, bytes]] = field(default_factory=list)
    deliver: Callable[[bytes], None] | None = None
    baud_open: int | None = None
    upload: tuple[int, int] | None = None
    """(size, baud rate) once ``whmi-wri`` came: then it takes firmware, no instructions."""
    firmware: bytearray = field(default_factory=bytearray)
    upload_answers: list[bytes] = field(default_factory=list)
    """What it sends instead of 0x05: first when ready, then after each piece."""
    upload_acks: int = 0

    def opened(self, baudrate: int, deliver: Callable[[bytes], None]) -> None:
        if self.missing:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", "/dev/serial0")
        if self.open_error is not None:
            raise OSError(self.open_error, os.strerror(self.open_error), "/dev/serial0")
        if baudrate in self.unsupported:
            raise OSError(errno.EINVAL, "Invalid argument")
        self.baud_open, self.deliver = baudrate, deliver
        if self.upload is not None and baudrate == self.upload[1]:
            self._upload_answer()  # ready for the firmware

    def closed(self) -> None:
        self.baud_open = self.deliver = None

    def receive(self, baudrate: int, data: bytes) -> None:
        self.log.append((baudrate, data))
        if self.upload is not None:
            self._take_firmware(baudrate, data)
            return
        if baudrate != self.baudrate:
            return  # garbage at the wrong speed
        if self.wake_up_s:
            self._due = max(self._due, asyncio.get_running_loop().time() + self.wake_up_s)
            self.wake_up_s = 0.0
        for instruction in data.split(EOL)[:-1]:
            text = instruction.decode("latin-1")
            if text.startswith("whmi-wri "):
                size, baud, _ = (int(part) for part in text[9:].split(","))
                self.upload = (size, baud)
                return  # switches to the upload speed, answers there
            reply = self.answer(text)
            if reply is not None:
                self.push(reply)

    def _take_firmware(self, baudrate: int, data: bytes) -> None:
        assert self.upload is not None
        size, baud = self.upload
        if baudrate != baud:
            return
        self.firmware += data
        due = len(self.firmware) // 4096 + (len(self.firmware) >= size and size % 4096 > 0)
        while self.upload_acks < due:
            self.upload_acks += 1
            self._upload_answer()
        if len(self.firmware) >= size:
            self.upload = None  # starts the new firmware

    def _upload_answer(self) -> None:
        answer = self.upload_answers.pop(0) if self.upload_answers else b"\x05"
        if answer:
            self.push(answer)

    def answer(self, text: str) -> bytes | None:
        if text in self.silent:
            return None
        if text in self.silent_once:
            self.silent_once.discard(text)
            return None
        if text == "connect" and not self.plain_connect:
            return None
        if text.startswith("\xff") and not self.broadcast_connect:
            return b"\x1a" + EOL
        if text.lstrip("\xff") == "connect":
            return COMOK + EOL
        if text in self.errors_once:
            return bytes([self.errors_once.pop(text)]) + EOL
        if text in self.errors:
            return bytes([self.errors[text]]) + EOL
        ok = b"\x01" + EOL if self.bkcmd in (1, 3) else None
        if text.startswith("get "):
            key = text[4:]
            value = self.sleep if key == "sleep" else self.values.get(key)
            if value is None:
                return b"\x1a" + EOL
            if isinstance(value, str):
                return b"\x70" + value.encode("latin-1") + EOL
            return b"\x71" + struct.pack("<i", value) + EOL
        if "=" in text:
            key, _, value = text.partition("=")
            if key == "bkcmd":
                self.bkcmd = int(value)
                return b"\x01" + EOL if self.bkcmd in (1, 3) else None
            if key == "sleep":
                self.sleep = int(value)
            elif key == "baud":
                if not self.keeps_speed:
                    self.baudrate = int(value)
                return None  # comes at the new speed, before the port is open again
            else:
                self.values[key] = value[1:-1] if value.startswith('"') else int(value)
            return ok
        if text.startswith("page "):
            return ok
        return b"\x00" + EOL if self.bkcmd in (2, 3) else None  # invalid instruction

    def push(self, data: bytes) -> None:
        """Send ``data`` to the Pi a moment later (maybe in pieces)."""
        loop = asyncio.get_running_loop()
        pieces = [data]
        if self.chunks is not None and len(data) > 1:
            cuts = sorted(self.chunks.sample(range(1, len(data)), self.chunks.randint(0, 2)))
            pieces = [data[a:b] for a, b in zip([0, *cuts], [*cuts, len(data)], strict=True)]
        if self._due or self.lag_s:
            # one after the other, never overtaking an answer that is still on its way
            self._due = max(self._due + 1e-6, loop.time() + self.lag_s)
            for piece in pieces:
                loop.call_at(self._due, self._deliver, piece)
            return
        for piece in pieces:
            loop.call_soon(self._deliver, piece)

    def _deliver(self, data: bytes) -> None:
        if self.deliver is not None:
            self.deliver(data)


class FakeTransport:
    """For Pi-Ager: what serial_asyncio would return."""

    def __init__(self, device: FakeNextion, protocol: Any, baudrate: int) -> None:
        self.device, self.protocol, self.baudrate = device, protocol, baudrate
        device.opened(baudrate, protocol.data_received)

    def write(self, data: bytes) -> None:
        self.device.receive(self.baudrate, data)

    def close(self) -> None:
        self.device.closed()
        asyncio.get_running_loop().call_soon(self.protocol.connection_lost, None)


class FakePort:
    """For ReifeOS: what SerialPort.open would return."""

    def __init__(self, device: FakeNextion, baudrate: int, on_data: Callable[[bytes], None]):
        self.device, self.baudrate = device, baudrate
        device.opened(baudrate, on_data)

    def write(self, data: bytes) -> None:
        self.device.receive(self.baudrate, data)

    def close(self) -> None:
        self.device.closed()


type Step = tuple[Any, ...]


@dataclass
class Session:
    results: list[Any]
    events: list[Any]
    sleeping: bool
    log: list[tuple[int, bytes]]


def _open(path: Path) -> BinaryIO:
    """The firmware file (opening a small local file does not hold up the loop)."""
    return path.open("rb")


def _event(kind: int, data: Any) -> Any:
    if kind in (EventType.TOUCH_COORDINATE, EventType.TOUCH_IN_SLEEP):
        return (int(kind), "coordinates")  # byte order differs on purpose
    return (int(kind), tuple(data) if data is not None else None)


async def run_piager(device: FakeNextion, steps: list[Step], baudrate: int = 9600) -> Session:
    ref = load_reference()
    ref.serial_factory = lambda protocol, url, baud: FakeTransport(device, protocol, baud)
    events: list[Any] = []
    client = ref.Nextion(
        "/dev/serial0",
        baudrate,
        lambda kind, data: events.append(_event(kind, data)),
        asyncio.get_running_loop(),
    )
    results: list[Any] = []
    for step in steps:
        try:
            match step:
                case ("connect",):
                    await client.connect()
                    results.append(("ok", None))
                case ("command", text):
                    results.append(("ok", await client.command(text)))
                case ("get", key):
                    results.append(("ok", await client.get(key)))
                case ("set", key, value):
                    results.append(("ok", await client.set(key, value)))
                case ("push", data):
                    device.push(data)
                    await asyncio.sleep(0.01)
                case ("do", action):
                    action(device)
                case ("upload", path, upload_baud):
                    with _open(path) as file:
                        await client.upload_firmware(file, upload_baud)
                    results.append(("ok", None))
        except ref.NextionException as exc:
            results.append(("error", ERROR_NAMES[type(exc).__name__], str(exc)))
    await asyncio.sleep(1)  # background work (start-up handling)
    return Session(results, events, client.is_sleeping(), device.log)


async def run_reifeos(
    device: FakeNextion, steps: list[Step], baudrate: int = 9600, progress: list[int] | None = None
) -> tuple[Session, NextionClient]:
    events: list[Any] = []
    progress = [] if progress is None else progress

    def on_event(event: Event) -> None:
        data = event.data
        if isinstance(data, Touch):
            events.append(_event(event.type, (data.page_id, data.component_id, data.touch_event)))
        else:
            events.append(_event(event.type, None))

    client = NextionClient(
        "/dev/serial0",
        baudrate,
        on_event=on_event,
        open_port=lambda path, baud, on_data: FakePort(device, baud, on_data),
    )
    results: list[Any] = []
    for step in steps:
        try:
            match step:
                case ("connect",):
                    await client.connect()
                    results.append(("ok", None))
                case ("command", text):
                    results.append(("ok", await client.command(text)))
                case ("get", key):
                    results.append(("ok", await client.get(key)))
                case ("set", key, value):
                    results.append(("ok", await client.set(key, value)))
                case ("push", data):
                    device.push(data)
                    await asyncio.sleep(0.01)
                case ("do", action):
                    action(device)
                case ("upload", path, upload_baud):
                    with _open(path) as file:
                        size = os.fstat(file.fileno()).st_size
                        await client.upload_firmware(file, size, upload_baud, progress.append)
                    results.append(("ok", None))
        except NextionError as exc:
            results.append(("error", type(exc).__name__, str(exc)))
    await asyncio.sleep(1)
    return Session(results, events, client.sleeping, device.log), client


def compare(
    virtual_time: VirtualTime,
    make_device: Callable[[], FakeNextion],
    steps: list[Step],
    baudrate: int = 9600,
) -> tuple[Session, NextionClient]:
    piager = virtual_time.run(run_piager(make_device(), steps, baudrate))
    ours, client = virtual_time.run(run_reifeos(make_device(), steps, baudrate))
    assert ours.log == piager.log
    assert ours.results == piager.results
    assert ours.events == piager.events
    assert ours.sleeping == piager.sleeping
    return ours, client


# --- connecting ---------------------------------------------------------------------------


def test_connect_at_the_configured_baud_rate(virtual_time: VirtualTime) -> None:
    session, client = compare(virtual_time, FakeNextion, [("connect",)])
    assert client.info == DisplayInfo(
        9600, "30614-0", "NX3224T024_011R", "163", "DE6064B7E70C6521", "4194304"
    )
    sent = [data for _, data in session.log]
    assert sent == [
        b"DRAKJHSUYDGBNCJHGJKSHBDN" + EOL,
        b"connect" + EOL,
        b"bkcmd=3" + EOL,
        b"get sleep" + EOL,
    ]
    assert not client.sleeping


def test_connect_finds_another_baud_rate(virtual_time: VirtualTime) -> None:
    session, client = compare(virtual_time, lambda: FakeNextion(baudrate=115200), [("connect",)])
    tried = list(dict.fromkeys(baud for baud, _ in session.log))
    assert tried == [9600, 2400, 4800, 19200, 38400, 57600, 115200]
    assert client.baudrate == 115200


def test_connect_skips_unsupported_baud_rates_and_uses_the_broadcast(
    virtual_time: VirtualTime,
) -> None:
    def device() -> FakeNextion:
        return FakeNextion(baudrate=19200, unsupported={2400}, plain_connect=False)

    session, _ = compare(virtual_time, device, [("connect",)], baudrate=4800)
    assert (19200, b"\xff\xffconnect" + EOL) in session.log
    assert all(baud != 2400 for baud, _ in session.log)


def test_connect_fails_without_port_or_answer(virtual_time: VirtualTime) -> None:
    session, _ = compare(virtual_time, lambda: FakeNextion(missing=True), [("connect",)])
    assert session.results[0][:2] == ("error", "ConnectionFailedError")
    assert "Failed to open serial connection" in session.results[0][2]
    session, _ = compare(virtual_time, lambda: FakeNextion(baudrate=1200), [("connect",)])
    assert session.results == [("error", "ConnectionFailedError", "No baud rate suited")]
    assert len({baud for baud, _ in session.log}) == 8


@pytest.mark.parametrize("error", [errno.EBUSY, errno.EACCES])
def test_a_busy_or_forbidden_port_ends_the_search(virtual_time: VirtualTime, error: int) -> None:
    """Different from Pi-Ager: a port in use or without rights is not tried at every speed."""
    device = FakeNextion(open_error=error)
    session, _ = virtual_time.run(run_reifeos(device, [("connect",)]))
    assert session.results[0][:2] == ("error", "ConnectionFailedError")
    assert os.strerror(error) in session.results[0][2]
    assert session.log == []


def test_a_display_that_does_not_say_if_it_sleeps_is_not_connected(
    virtual_time: VirtualTime,
) -> None:
    """Different from Pi-Ager on purpose: no endless reconnecting."""
    session, _ = virtual_time.run(
        run_reifeos(FakeNextion(silent={"get sleep"}), [("connect",), ("command", "page 1")])
    )
    assert session.results[0][:2] == ("error", "ConnectionFailedError")
    assert session.results[1][:2] == ("error", "CommandTimeoutError")


WAKE_TEXT: Final = "DRAKJHSUYDGBNCJHGJKSHBDN"
WAKE: Final = WAKE_TEXT.encode() + EOL


def cabinet_display() -> FakeNextion:
    """Like the cabinet's display (23.12.2026): its first answer comes late, it wakes up."""
    return FakeNextion(wake_up_s=0.2, broadcast_connect=False, errors={WAKE_TEXT: 0x1A})


def test_piager_gives_up_on_the_cabinet_display(virtual_time: VirtualTime) -> None:
    """Every answer comes one instruction late: bkcmd=3 gets 0x1A, as in the journal."""
    piager = virtual_time.run(run_piager(cabinet_display(), [("connect",)]))
    assert piager.results == [
        ("error", "CommandFailedError", "Variable name invalid for command: bkcmd=3")
    ]


@pytest.mark.parametrize(
    "device",
    [
        cabinet_display(),
        # so slow that only the second connect message finds the first one's answer
        FakeNextion(wake_up_s=0.45, broadcast_connect=False, errors={WAKE_TEXT: 0x1A}),
        FakeNextion(lag_s=0.3, broadcast_connect=False, errors={WAKE_TEXT: 0x1A}),
    ],
    ids=["waking-up", "waking-up-slowly", "busy"],
)
def test_late_answers_while_connecting(virtual_time: VirtualTime, device: FakeNextion) -> None:
    """Different from Pi-Ager: a wrong answer to connect does not end the connect message,
    and answers still on their way are waited for before bkcmd=3."""
    session, client = virtual_time.run(run_reifeos(device, [("connect",), ("get", "sleep")]))
    assert session.results == [("ok", None), ("ok", 0)]
    assert client.info is not None
    sent = [data for _, data in session.log]
    assert sent[-3:] == [b"bkcmd=3" + EOL, b"get sleep" + EOL, b"get sleep" + EOL]
    assert sent.count(b"bkcmd=3" + EOL) == 1
    assert device.bkcmd == 3


def test_a_wrong_answer_to_bkcmd_gets_one_more_try(virtual_time: VirtualTime) -> None:
    device = FakeNextion(errors_once={"bkcmd=3": 0x1A})
    session, client = virtual_time.run(run_reifeos(device, [("connect",), ("get", "sleep")]))
    assert session.results == [("ok", None), ("ok", 0)]
    sent = [data for _, data in session.log]
    assert sent == [
        WAKE,
        b"connect" + EOL,
        b"bkcmd=3" + EOL,
        b"bkcmd=3" + EOL,
        b"get sleep" + EOL,
        b"get sleep" + EOL,
    ]
    assert client.info is not None


def test_a_display_that_keeps_refusing_bkcmd_is_let_go(virtual_time: VirtualTime) -> None:
    device = FakeNextion(errors={"bkcmd=3": 0x1A})
    session, _ = virtual_time.run(run_reifeos(device, [("connect",)]))
    assert session.results[0][:2] == ("error", "ConnectionFailedError")
    assert "bkcmd=3" in session.results[0][2]
    assert device.baud_open is None  # the port is closed, the next try can open it


def test_wrong_answer_to_connect_counts_as_none(virtual_time: VirtualTime) -> None:
    device = FakeNextion(plain_connect=False)
    device.errors["connect"] = 0x00
    session, client = virtual_time.run(run_reifeos(device, [("connect",)]))
    assert session.results == [("ok", None)]
    assert client.info is not None and client.info.model == "NX3224T024_011R"


# --- instructions -------------------------------------------------------------------------

INSTRUCTIONS: list[Step] = [
    ("connect",),
    ("set", "txt_temp.txt", "12.3"),
    ("set", "btn_light.pic", 13),
    ("command", "page 3"),
    ("get", "n_temp_soll.val"),
    ("get", "values.sw_version.txt"),
    ("get", "unknown.val"),
    ("command", "broken"),
    ("set", "n_mod.val", -1),
    ("get", "n_mod.val"),
]


def test_instructions_and_answers(virtual_time: VirtualTime) -> None:
    def device() -> FakeNextion:
        return FakeNextion(
            values={"n_temp_soll.val": -7, "values.sw_version.txt": "4.1.3"},
            errors={"broken": 0x99},
        )

    session, _ = compare(virtual_time, device, INSTRUCTIONS)
    assert session.results == [
        ("ok", None),
        ("ok", True),
        ("ok", True),
        ("ok", True),
        ("ok", -7),
        ("ok", "4.1.3"),
        ("error", "CommandFailedError", "Variable name invalid for command: get unknown.val"),
        ("error", "CommandFailedError", "Unknown response code 0x99 for command: 'broken'"),
        ("ok", True),
        ("ok", -1),
    ]


@pytest.mark.parametrize("seed", range(20))
def test_answers_in_pieces(virtual_time: VirtualTime, seed: int) -> None:
    def device() -> FakeNextion:
        return FakeNextion(
            values={"n_temp_soll.val": 14, "values.sw_version.txt": "1.0"},
            errors={"broken": 0x1C},
            chunks=random.Random(seed),
        )

    compare(virtual_time, device, INSTRUCTIONS)


def test_nothing_is_set_while_the_display_sleeps(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [
        ("connect",),
        ("set", "txt_temp.txt", "1"),
        ("command", "page 1"),
        ("set", "sleep", 0),
        ("set", "txt_temp.txt", "2"),
        ("push", b"\x87" + EOL),  # wakes up by itself
        ("set", "txt_temp.txt", "3"),
        ("push", b"\x86" + EOL),  # falls asleep
        ("set", "txt_temp.txt", "4"),
        ("push", b"\x88" + EOL),  # started anew
        ("set", "txt_temp.txt", "5"),
    ]
    session, _ = compare(virtual_time, lambda: FakeNextion(sleep=1), steps)
    texts = [data for _, data in session.log if data.startswith(b"txt_temp")]
    assert texts == [b'txt_temp.txt="3"' + EOL, b'txt_temp.txt="5"' + EOL]
    assert session.events == [(0x87, None), (0x86, None), (0x88, None)]
    assert (9600, b"bkcmd=3" + EOL) in session.log[-3:]  # after the start-up


def test_a_missing_answer_means_reconnect_and_again(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [("connect",), ("command", "page 2"), ("set", "thsp", 60)]
    session, _ = compare(virtual_time, lambda: FakeNextion(silent_once={"page 2"}), steps)
    assert session.results == [("ok", None), ("ok", True), ("ok", True)]
    assert [data for _, data in session.log].count(b"connect" + EOL) == 2


def test_no_answer_at_all_gives_a_timeout_after_three_attempts(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [("connect",), ("command", "page 2"), ("command", "page 1")]
    session, _ = compare(virtual_time, lambda: FakeNextion(silent={"page 2"}), steps)
    assert session.results[1] == (
        "error",
        "CommandTimeoutError",
        'Command "page 2" response was not received',
    )
    assert session.results[2] == ("ok", True)
    assert [data for _, data in session.log].count(b"page 2" + EOL) == 3


def test_an_unplugged_display_gives_a_timeout(virtual_time: VirtualTime) -> None:
    def unplug(device: FakeNextion) -> None:
        device.silent.add("page 2")
        device.missing = True

    steps: list[Step] = [("connect",), ("do", unplug), ("command", "page 2")]
    session, _ = compare(virtual_time, FakeNextion, steps)
    assert session.results[-1][:2] == ("error", "CommandTimeoutError")


@pytest.mark.parametrize("keeps_speed", [False, True])
def test_change_baudrate(virtual_time: VirtualTime, keeps_speed: bool) -> None:
    device = FakeNextion(keeps_speed=keeps_speed)

    async def run() -> None:
        client = NextionClient(
            "/dev/serial0", 9600, open_port=lambda path, baud, data: FakePort(device, baud, data)
        )
        await client.change_baudrate(115200)  # nothing to change without a connection
        assert device.log == []
        await client.connect()
        await client.change_baudrate(115200)
        # a display that does not follow is found again at its old speed
        assert client.baudrate == device.baudrate == (9600 if keeps_speed else 115200)
        assert await client.command("page 16") is True
        before = len(device.log)
        if not keeps_speed:
            await client.change_baudrate(115200)
            assert len(device.log) == before
        with pytest.raises(ValueError, match="Baudrate 1234"):
            await client.change_baudrate(1234)
        client.shutdown()

    virtual_time.run(run())


# --- events and packets -------------------------------------------------------------------


def test_events_reach_the_handler(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [
        ("connect",),
        ("push", b"\x65\x01\x08\x01" + EOL),
        ("push", b"junk" + EOL + b"\x65\x11\x05\x00" + EOL),
        ("push", b"\x67\x00\x7a\x00\x1e\x01" + EOL),
        ("push", b"\x89" + EOL),
        ("command", "page 1"),
    ]
    session, _ = compare(virtual_time, FakeNextion, steps)
    assert session.events == [
        (0x65, (1, 8, 1)),
        (0x65, (17, 5, 0)),
        (0x67, "coordinates"),
        (0x89, None),
    ]


def test_touch_coordinates_in_the_displays_byte_order() -> None:
    event = nextion.parse_event(b"\x67\x00\x7a\x00\x1e\x01")
    assert event == Event(EventType.TOUCH_COORDINATE, TouchCoordinate(122, 30, 1))
    assert nextion.parse_event(b"\x24") is None


PACKETS = [
    b"\x65\x01\x08\x01",  # touch
    b"\x66\x03",  # page
    b"\x71\x01\x02\x03\x04",  # number
    b"\x70hello",  # text
    b"\x70",  # empty text
    b"\x01",  # ok
    b"\x1a",  # error
    b"\x86",
    b"\x87",
    b"\x88",
    b"\x00\x00\x00",  # start-up
    b"\x00",  # invalid instruction: looks like a start-up packet
    b"\x24",  # buffer overflow
    b"",
    b"\x67\x00\x10\x00\x20\x01",
    b"\x68\x00\x10\x00\x20\x00",
    b"\xfe",
    b"\xfd",
]


def _soup(rng: random.Random) -> bytes:
    parts = []
    for _ in range(rng.randint(1, 25)):
        if rng.random() < 0.15:
            parts.append(bytes(rng.choice([0x00, 0x65, 0x71, 0xFF, 0x41]) for _ in range(5)))
        else:
            parts.append(rng.choice(PACKETS) + EOL)
    return b"".join(parts)


@pytest.mark.parametrize("seed", range(300))
def test_packets_are_cut_like_piager(virtual_time: VirtualTime, seed: int) -> None:
    rng = random.Random(seed)
    data = _soup(rng)
    cuts = sorted(rng.sample(range(len(data) + 1), min(len(data) + 1, rng.randint(0, 6))))
    pieces = [data[a:b] for a, b in zip([0, *cuts], [*cuts, len(data)], strict=True)]

    async def piager() -> list[tuple[str, bytes]]:
        ref = load_reference()
        out: list[tuple[str, bytes]] = []
        protocol = ref.NextionProtocol(lambda message: out.append(("event", bytes(message))))
        protocol.queue = types.SimpleNamespace(put_nowait=lambda m: out.append(("response", m)))
        for piece in pieces:
            protocol.data_received(piece)
        return [*out, ("left", protocol.buffer)]

    expected = virtual_time.run(piager())
    reader = PacketReader()
    got: list[tuple[str, bytes]] = []
    for piece in pieces:
        for packet in reader.feed(piece):
            got.append(("event" if nextion.is_event(packet) else "response", packet))
    assert [*got, ("left", reader.buffer)] == expected


def test_junk_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    reader = PacketReader()
    assert reader.feed(b"\x65\x01" + EOL + b"\x01" + EOL) == [b"\x01"]
    assert "Dropped bytes b'6501ffffff'" in caplog.text


def test_set_refuses_other_types() -> None:
    client = NextionClient("/dev/serial0")

    async def run() -> None:
        with pytest.raises(TypeError):
            await client.set("x", 1.5)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            await client.set("x", True)

    asyncio.run(run())


def test_quotes_in_texts_are_replaced(virtual_time: VirtualTime) -> None:
    session, _ = virtual_time.run(run_reifeos(FakeNextion(), [("connect",), ("set", "t", 'a"b')]))
    assert session.log[-1] == (9600, b't="a\'b"' + EOL)


def test_errors_carry_command_and_code() -> None:
    error = CommandFailedError("page 99", 0x03)
    assert (error.command, error.code, str(error)) == (
        "page 99",
        3,
        "Page ID invalid for command: page 99",
    )
    assert issubclass(CommandTimeoutError, NextionError)
    assert issubclass(ConnectionFailedError, NextionError)
    assert DisplayInfo.from_reply(9600, b"comok 1") == DisplayInfo(9600)


# --- firmware ------------------------------------------------------------------------------


@pytest.fixture
def firmware(tmp_path: Path) -> Path:
    path = tmp_path / "pi-ager.tft"
    path.write_bytes(random.Random(7).randbytes(3 * 4096 + 1000))
    return path


def test_firmware_upload_like_piager(virtual_time: VirtualTime, firmware: Path) -> None:
    devices: list[FakeNextion] = []

    def device() -> FakeNextion:
        devices.append(FakeNextion())
        return devices[-1]

    session, _ = compare(virtual_time, device, [("connect",), ("upload", firmware, 115200)])
    assert session.results == [("ok", None), ("ok", None)]
    data = firmware.read_bytes()
    assert devices[0].firmware == devices[1].firmware == data
    assert [entry for entry in session.log if entry[0] == 9600][-4:] == [
        (9600, b"sleep=0" + EOL),
        (9600, b"usup=1" + EOL),
        (9600, b"ussp=0" + EOL),
        (9600, b"whmi-wri %d,115200,0" % len(data) + EOL),
    ]
    assert [len(chunk) for baud, chunk in session.log if baud == 115200] == [4096] * 3 + [1000]
    assert devices[1].baud_open is None  # the port is closed, connect finds the display again


def test_firmware_upload_reports_progress(virtual_time: VirtualTime, firmware: Path) -> None:
    progress: list[int] = []
    session, _ = virtual_time.run(
        run_reifeos(FakeNextion(), [("connect",), ("upload", firmware, 57600)], progress=progress)
    )
    assert session.results[-1] == ("ok", None)
    assert progress == [4096, 8192, 12288, 13288]


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ([b""], "Das Display nimmt die Firmware nicht an (keine Antwort)."),
        ([b"\x1a\xff\xff\xff"], "Das Display nimmt die Firmware nicht an (Antwort 1affffff)."),
        ([b"\x05", b"\x05", b""], "Das Display hat nach 8192 Bytes abgebrochen (keine Antwort)."),
    ],
)
def test_firmware_upload_problems(
    virtual_time: VirtualTime, firmware: Path, answers: list[bytes], message: str
) -> None:
    device = FakeNextion(upload_answers=list(answers))
    session, _ = virtual_time.run(run_reifeos(device, [("connect",), ("upload", firmware, 115200)]))
    assert session.results[-1] == ("error", "UploadFailedError", message)
    assert device.baud_open is None


def test_firmware_upload_needs_a_connection(firmware: Path) -> None:
    client = NextionClient("/dev/serial0", 9600)

    async def run() -> None:
        with firmware.open("rb") as file, pytest.raises(ConnectionFailedError):
            await client.upload_firmware(file, 100)
        with pytest.raises(ValueError, match="1200"):
            await client.upload_firmware(io.BytesIO(b"x"), 1, upload_baud=1200)

    asyncio.run(run())
