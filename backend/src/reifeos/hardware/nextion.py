# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_nextion/client.py, protocol/nextion.py, protocol/base.py,
# exceptions.py und constants.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The serial protocol of the Nextion display (step 2.10).

Pi-Ager's package ``pi_ager_nextion`` (based on the library nextion by yozik04) talks
to the display: every instruction is ASCII text followed by three bytes ``0xFF``, and so
is every answer and every event of the display. Here are its parts:

* :class:`PacketReader` cuts the received bytes into packets exactly like
  ``NextionProtocol``: a packet whose first byte has a known length must end with the
  three ``0xFF`` there, everything else ends at the next three ``0xFF``; what does not
  fit is dropped and logged as junk.
* :class:`NextionClient` is ``Nextion`` from ``client.py``: it finds the baud rate
  (first the configured one, then all others), asks the display for its model, turns on
  an answer for every instruction (``bkcmd=3``) and sends instructions one after the
  other. An instruction without an answer within 0.5 s is tried again after
  reconnecting, three times in all. Events of the display (a touched button, sleep,
  wake-up, start) go to a callback. Timeouts and reconnects are only logged at debug
  level; the page logic reports a display that does not answer.

As in Pi-Ager, ``set`` does nothing while the display sleeps (except ``sleep`` itself):
the display would wake up from it. Pi-Ager kept those values for after the wake-up,
but the code for it is switched off; the page logic writes everything again anyway.

:meth:`NextionClient.upload_firmware` sends new firmware (a ``.tft`` file) like Pi-Ager's
``upload_firmware`` (step 3.5): wake the display, ``whmi-wri size,baud,0``, open the port
again at the upload speed, wait for ``0x05``, then 4096 bytes at a time, each answered
with ``0x05``. Afterwards the display starts the new firmware and the port is closed;
:meth:`NextionClient.connect` finds the display again. Unlike Pi-Ager it sends
``usup``/``ussp`` even if it thought the display was asleep (Pi-Ager skips them then),
waits until the upload instruction is out before it closes the port, reads the answers
byte by byte instead of as whatever piece arrives, and checks that the whole file went
out.

Not taken over: ``sleep()``, ``wakeup()``, ``dim()``, which Pi-Ager does not use. Small
differences, all where
Pi-Ager would fail: a wrong answer to ``connect`` counts as no answer (Pi-Ager takes it
and then fails reading the model from it), unknown characters are replaced instead of
raising an error, touch coordinates are read in the display's byte order, and a display
that answers ``connect`` but not ``get sleep`` counts as not connected (Pi-Ager would
reconnect over and over). A port in use by another program or without the right to
open it ends the search at once like a missing one, instead of trying every speed.
"""

import asyncio
import binascii
import contextlib
import errno
import logging
import struct
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, BinaryIO, Final

from reifeos.hardware.serial import BAUDRATES, Port, PortOpener, SerialPort

logger = logging.getLogger(__name__)

PORT_UNUSABLE: Final = frozenset({errno.ENOENT, errno.EACCES, errno.EBUSY})
"""Opening the port fails like this at every speed: missing, not allowed, in use."""
IO_TIMEOUT: Final = 0.5
"""Seconds to wait for an answer. Pi-Ager: a new background picture takes 180 ms, the
first instruction after a wake-up 240 ms, plus a margin."""
EOL: Final = b"\xff\xff\xff"
WAKE_UP_TEXT: Final = "DRAKJHSUYDGBNCJHGJKSHBDN"
"""Ends the "active protocol reparse" mode, Pi-Ager sends it before ``connect``."""
CONNECT_MESSAGES: Final = (b"connect", b"\xff\xffconnect")
"""The usual ``connect``, then the same to the broadcast address 65535."""
CONNECT_READS: Final = 3
"""Answers looked at per connect message: a late one to an earlier instruction can come
first (not in Pi-Ager, which goes on to the next message after one wrong answer). After
such a one the display gets :data:`IO_TIMEOUT` for each further answer."""
QUIET_S: Final = IO_TIMEOUT
"""Late answers are over once the display said nothing for this long."""
QUIET_MAX: Final = 6
"""At most this many late answers are thrown away in one go."""
UPLOAD_BAUDRATE: Final = 115200
"""Speed of a firmware upload (Pi-Ager ``piager_upload_firmware.py --upload_baud``)."""
UPLOAD_CHUNK: Final = 4096
"""The display confirms every 4096 bytes of a firmware upload."""
UPLOAD_ACK: Final = 0x05
UPLOAD_READY_S: Final = 1.0
"""Seconds the display may take to be ready for the firmware (Pi-Ager: 1 s)."""
WAKE_UP_S: Final = 0.15
"""Pi-Ager waits this long after waking the display for the upload."""

BAUD_CHANGE_S: Final = 0.05
"""Seconds the display gets to change its speed."""

PACKET_LENGTHS: Final = {
    0x00: 6,  # Nextion startup
    0x24: 4,  # serial buffer overflow
    0x65: 7,  # touch event
    0x66: 5,  # current page number
    0x67: 9,  # touch coordinate (awake)
    0x68: 9,  # touch coordinate (sleep)
    0x71: 8,  # numeric data enclosed
    0x86: 4,  # auto entered sleep mode
    0x87: 4,  # auto wake from sleep
    0x88: 4,  # Nextion ready
    0x89: 4,  # start microSD upgrade
    0xFD: 4,  # transparent data finished
    0xFE: 4,  # transparent data ready
}
"""Packets with a fixed length, three bytes 0xFF included."""

COMMAND_FAILED_CODES: Final = {
    0x00: "Invalid instruction",
    0x02: "Component ID invalid",
    0x03: "Page ID invalid",
    0x04: "Picture ID invalid",
    0x05: "Font ID invalid",
    0x11: "Baud rate setting invalid",
    0x12: "Curve control ID number or channel number is invalid",
    0x1A: "Variable name invalid",
    0x1B: "Variable operation invalid",
    0x1C: "Failed to assign",
    0x1D: "Operate EEPROM failed",
    0x1E: "Parameter quantity invalid",
    0x1F: "IO operation failed",
    0x20: "Undefined escape characters",
    0x23: "Too long variable name",
}


class EventType(IntEnum):
    TOUCH = 0x65
    TOUCH_COORDINATE = 0x67
    TOUCH_IN_SLEEP = 0x68
    AUTO_SLEEP = 0x86
    AUTO_WAKE = 0x87
    STARTUP = 0x88
    SD_CARD_UPGRADE = 0x89


EVENT_TYPES: Final = frozenset(int(event) for event in EventType)


class ResponseType(IntEnum):
    STRING = 0x70
    NUMBER = 0x71
    PAGE = 0x66


class NextionError(Exception):
    pass


class ConnectionFailedError(NextionError):
    pass


class CommandFailedError(NextionError):
    def __init__(self, command: str, code: int) -> None:
        if code in COMMAND_FAILED_CODES:
            message = f"{COMMAND_FAILED_CODES[code]} for command: {command}"
        else:
            message = f"Unknown response code 0x{code:02x} for command: '{command}'"
        super().__init__(message)
        self.command = command
        self.code = code


class CommandTimeoutError(NextionError):
    pass


class UploadFailedError(NextionError):
    """The firmware upload went wrong (the text is for people, in German)."""


@dataclass(frozen=True, slots=True)
class Touch:
    page_id: int
    component_id: int
    touch_event: int
    """1 pressed, 0 released."""


@dataclass(frozen=True, slots=True)
class TouchCoordinate:
    x: int
    y: int
    touch_event: int


@dataclass(frozen=True, slots=True)
class Event:
    type: EventType
    data: Touch | TouchCoordinate | None = None


@dataclass(frozen=True, slots=True)
class DisplayInfo:
    """What the display tells about itself when connecting."""

    baudrate: int
    address: str = ""
    model: str = ""
    """e.g. ``NX3224T024_011R``."""
    firmware: str = ""
    serial_number: str = ""
    flash_size: str = ""

    @property
    def model_name(self) -> str:
        """``NX3224T024`` from ``NX3224T024_011R``, the name Pi-Ager uses."""
        return self.model.partition("_")[0]

    @classmethod
    def from_reply(cls, baudrate: int, reply: bytes) -> "DisplayInfo":
        """From the answer to ``connect``: ``comok 1,30614-0,NX3224T024_011R,163,...``."""
        fields = reply[7:].decode("ascii", "replace").split(",")
        fields += [""] * (7 - len(fields))
        return cls(baudrate, fields[1], fields[2], fields[3], fields[5], fields[6])


type Value = str | int
type EventHandler = Callable[[Event], None]


class PacketReader:
    """Cuts the received bytes into packets (Pi-Ager ``NextionProtocol``)."""

    def __init__(self) -> None:
        self.buffer = b""
        self.dropped = b""

    def feed(self, data: bytes) -> list[bytes]:
        """The complete packets in ``data`` and what came before, without the 0xFF."""
        self.buffer += data
        packets = []
        while (packet := self._extract_packet()) is not None:
            if self.dropped:
                logger.warning("Junk received. Dropped bytes %s", binascii.hexlify(self.dropped))
                self.dropped = b""
            logger.debug("received: %s", binascii.hexlify(packet))
            packets.append(packet)
        return packets

    def _extract_packet(self) -> bytes | None:
        while True:
            if len(self.buffer) < 3:
                return None
            length = PACKET_LENGTHS.get(self.buffer[0])
            if length is None:
                return self._extract_varied_length_packet()
            if len(self.buffer) < length:
                return None
            packet = self.buffer[:length]
            if packet.endswith(EOL):
                self.buffer = self.buffer[length:]
                return packet[:-3]
            # not the packet its first byte promises: drop up to the next 0xFF 0xFF 0xFF
            message = self._extract_varied_length_packet()
            if message is None:
                return None
            self.dropped += message + EOL

    def _extract_varied_length_packet(self) -> bytes | None:
        message, eol, leftover = self.buffer.partition(EOL)
        if not eol:
            return None
        self.buffer = leftover
        return message


def is_event(packet: bytes) -> bool:
    return len(packet) > 0 and packet[0] in EVENT_TYPES


def parse_event(packet: bytes) -> Event | None:
    """The event in ``packet`` (``None`` for one Pi-Ager does not know either)."""
    match packet[0]:
        case EventType.TOUCH:
            page, component, touch = struct.unpack("BBB", packet[1:])
            return Event(EventType.TOUCH, Touch(page, component, touch))
        case EventType.TOUCH_COORDINATE | EventType.TOUCH_IN_SLEEP:
            x, y, touch = struct.unpack(">HHB", packet[1:])
            return Event(EventType(packet[0]), TouchCoordinate(x, y, touch))
        case (
            EventType.AUTO_SLEEP
            | EventType.AUTO_WAKE
            | EventType.STARTUP
            | EventType.SD_CARD_UPGRADE
        ):
            return Event(EventType(packet[0]))
    return None


def connect_delay(baudrate: int) -> float:
    """Seconds between the attempts to connect: (1000000 / baud rate) + 30 ms."""
    return (1000000 / baudrate + 30) / 1000


def transfer_s(size: int, baudrate: int) -> float:
    """Seconds it takes to send ``size`` bytes: ten bits each (8N1)."""
    return size * 10 / baudrate


class RawReader:
    """The display's answers during a firmware upload: single bytes, no 0xFF at the end."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._arrived = asyncio.Event()

    def feed(self, data: bytes) -> None:
        self._buffer += data
        self._arrived.set()

    async def read_byte(self, wait_s: float) -> int:
        """The next byte; ``TimeoutError`` if none comes within ``wait_s``."""
        async with asyncio.timeout(wait_s):
            while not self._buffer:
                self._arrived.clear()
                await self._arrived.wait()
        byte = self._buffer[0]
        del self._buffer[0]
        return byte

    def rest(self) -> bytes:
        rest = bytes(self._buffer)
        self._buffer.clear()
        return rest


class NextionClient:
    """The connection to the display (Pi-Ager ``pi_ager_nextion.client.Nextion``)."""

    def __init__(
        self,
        path: str,
        baudrate: int | None = None,
        *,
        on_event: EventHandler | None = None,
        open_port: PortOpener = SerialPort.open,
        reconnect_attempts: int = 3,
        encoding: str = "ascii",
    ) -> None:
        self.path = path
        self.baudrate = baudrate
        self.on_event = on_event or (lambda event: logger.debug("Event %s", event))
        self.reconnect_attempts = reconnect_attempts
        self.encoding = encoding
        self.info: DisplayInfo | None = None
        self._open_port = open_port
        self._port: Port | None = None
        self._reader = PacketReader()
        self._responses: asyncio.Queue[bytes] = asyncio.Queue()
        self._command_lock = asyncio.Lock()
        self._sleeping = True
        self._late_answers = False
        """Set when connecting did not go straight: answers may still be on their way."""
        self._background: set[asyncio.Task[None]] = set()
        self._raw: RawReader | None = None
        """Set while a firmware upload runs: what arrives goes here unparsed."""

    @property
    def sleeping(self) -> bool:
        return self._sleeping

    # --- connection ---------------------------------------------------------------------

    async def connect(self) -> DisplayInfo:
        """Find the baud rate and set the display up; raises :class:`ConnectionFailedError`."""
        baudrate, reply = await self._try_connect_on_different_baudrates()
        self.baudrate = baudrate
        self.info = info = DisplayInfo.from_reply(baudrate, reply)
        logger.info(
            "Display %s, firmware %s, serial number %s, flash %s, address %s, %d baud",
            info.model,
            info.firmware,
            info.serial_number,
            info.flash_size,
            info.address,
            baudrate,
        )
        try:
            if self._late_answers:
                await self._wait_for_quiet()
            await self._confirm_every_instruction()
            await self._update_sleep_status()
        except BaseException:
            self.close()  # or the next try finds the port taken by this one
            raise
        logger.debug("Successfully connected to the display")
        return info

    async def _confirm_every_instruction(self) -> None:
        """``bkcmd=3`` like Pi-Ager, with one more try after a wrong answer (not in Pi-Ager).

        The cabinet's display (23.12.2026) answered the wake-up text so late that every
        answer came one instruction too late, and ``bkcmd=3`` got the answer to the second
        connect message (0x1A). A wrong answer here is most likely such a late one.
        """
        for attempt in (1, 2):
            try:
                await self._command("bkcmd=3", attempts=1)
                return
            except CommandTimeoutError:
                return  # it is fine
            except CommandFailedError as exc:
                if attempt == 2:
                    raise ConnectionFailedError(f"The display refuses bkcmd=3 ({exc})") from exc
                logger.info("Display answered %s, trying once more", exc)
                await self._wait_for_quiet()

    async def _wait_for_quiet(self) -> None:
        """Throw late answers away until the display says nothing for :data:`QUIET_S`."""
        for _ in range(QUIET_MAX):
            try:
                late = await self.read_packet(wait_s=QUIET_S)
            except TimeoutError:
                return
            logger.info("Late answer from the display thrown away: %r", late)

    async def reconnect(self) -> None:
        self.close()
        await self.connect()

    async def change_baudrate(self, baudrate: int) -> None:
        """Go on at another speed, until the display restarts (not in Pi-Ager).

        ReifeOS' own pages draw every letter by itself and need more than 9600 baud.
        If the display does not answer at the new speed, :meth:`connect` looks for it.
        """
        if baudrate not in BAUDRATES:
            raise ValueError(f"Baudrate {baudrate} wird nicht unterstützt")
        async with self._command_lock:
            before = self.baudrate
            if self._port is None or before is None or before == baudrate:
                return
            command = f"baud={baudrate}"
            self.write_command(command)
            # the instruction has to be out before the port closes; its answer comes at
            # one speed or the other, so nobody waits for it
            await asyncio.sleep(transfer_s(len(command) + len(EOL), before) + BAUD_CHANGE_S)
            self.close()
            self.baudrate = baudrate
            await self.connect()

    def close(self) -> None:
        """Close the port (a reconnect opens it again)."""
        port, self._port = self._port, None
        if port is not None:
            port.close()

    def shutdown(self) -> None:
        """Close the port and stop what still runs in the background."""
        self.close()
        for task in list(self._background):
            task.cancel()

    async def _update_sleep_status(self) -> None:
        try:
            self._sleeping = bool(await self._command("get sleep", attempts=1))
        except CommandTimeoutError as exc:
            # Pi-Ager tries three times with a reconnect in between, which reconnects
            # again here: without an answer that never ends
            raise ConnectionFailedError(f"The display does not answer: {exc}") from exc

    def _priority_ordered_baudrates(self) -> list[int]:
        baudrates = list(BAUDRATES)
        if self.baudrate:  # a configured baud rate first
            with contextlib.suppress(ValueError):
                baudrates.remove(self.baudrate)
            baudrates.insert(0, self.baudrate)
        return baudrates

    async def _try_connect_on_different_baudrates(self) -> tuple[int, bytes]:
        for baudrate in self._priority_ordered_baudrates():
            reply = await self._connect_at_baud(baudrate)
            if reply is not None:
                return baudrate, reply
            logger.debug("Baud %d did not work", baudrate)
        raise ConnectionFailedError("No baud rate suited")

    def _open(self, baudrate: int) -> None:
        self._reader = PacketReader()
        self._responses = asyncio.Queue()
        self._late_answers = False
        self._port = self._open_port(self.path, baudrate, self._data_received)

    async def _connect_at_baud(self, baudrate: int) -> bytes | None:
        delay = connect_delay(baudrate)
        logger.debug("Connecting: %s, baud: %s", self.path, baudrate)
        try:
            self._open(baudrate)
        except OSError as exc:
            if exc.errno in PORT_UNUSABLE:
                raise ConnectionFailedError(f"Failed to open serial connection: {exc}") from exc
            logger.warning("Baud %s not supported: %s", baudrate, exc)
            return None
        self.write_command(WAKE_UP_TEXT)  # leave the active protocol reparse mode
        with contextlib.suppress(TimeoutError):  # whatever the answer is
            await self.read_packet(wait_s=delay)
        await asyncio.sleep(delay)
        reply = await self._attempt_connect_messages(delay)
        if reply is not None:
            return reply
        logger.debug("No valid reply on %d baud. Closing connection", baudrate)
        self.close()
        return None

    async def _attempt_connect_messages(self, delay: float) -> bytes | None:
        for message in CONNECT_MESSAGES:
            self.write_command(message)
            wait_s = delay
            for _ in range(CONNECT_READS):
                try:
                    reply = await self.read_packet(wait_s=wait_s)
                except TimeoutError:
                    break  # try the next way
                if reply[:6] == b"comok ":
                    return reply
                logger.warning("Wrong reply %r to connect attempt", reply)
                wait_s = max(delay, IO_TIMEOUT)  # it answers, but slowly
            # whatever comes now belongs to what was sent before
            self._late_answers = True
        return None

    # --- receiving ----------------------------------------------------------------------

    def _data_received(self, data: bytes) -> None:
        if self._raw is not None:
            logger.debug("received: %s", binascii.hexlify(data))
            self._raw.feed(data)
            return
        for packet in self._reader.feed(data):
            if is_event(packet):
                self._handle_event(packet)
            else:
                self._responses.put_nowait(packet)

    def _handle_event(self, packet: bytes) -> None:
        logger.debug("Handle event: %s", binascii.hexlify(packet))
        event = parse_event(packet)
        if event is None:  # pragma: no cover - every event type is handled
            logger.warning("Other event: 0x%02x", packet[0])
            return
        match event.type:
            case EventType.AUTO_SLEEP:
                self._sleeping = True
            case EventType.AUTO_WAKE:
                self._sleeping = False
            case EventType.STARTUP:
                self._sleeping = False
                self._in_background(self._on_startup())
        self.on_event(event)

    async def _on_startup(self) -> None:
        """The display started anew: make sure it answers every instruction again."""
        try:
            await self.command("bkcmd=3")
        except NextionError as exc:
            logger.warning("Display start-up handling failed: %s", exc)

    def _in_background(self, coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.get_running_loop().create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def read_packet(self, wait_s: float = IO_TIMEOUT) -> bytes:
        return await asyncio.wait_for(self._responses.get(), timeout=wait_s)

    def flush_read_buffer(self) -> None:
        while not self._responses.empty():
            logger.debug("Flushing message: %s", self._responses.get_nowait())

    # --- instructions -------------------------------------------------------------------

    def write_command(self, command: str | bytes) -> None:
        if isinstance(command, str):
            command = command.encode(self.encoding, "replace")
        if self._port is None:
            return
        self._port.write(command + EOL)
        logger.debug("sent: %s", command)

    async def command(
        self, command: str, wait_s: float = IO_TIMEOUT, attempts: int | None = None
    ) -> Value | bool | None:
        """Send an instruction and wait for its answer: ``True``, a number or a text."""
        async with self._command_lock:
            return await self._command(command, wait_s=wait_s, attempts=attempts)

    async def get(self, key: str, wait_s: float = IO_TIMEOUT) -> Value | bool | None:
        return await self.command(f"get {key}", wait_s=wait_s)

    async def set(self, key: str, value: Value, wait_s: float = IO_TIMEOUT) -> Value | bool | None:
        """``key=value``; nothing while the display sleeps (except for ``sleep``)."""
        if isinstance(value, str):
            out = '"{}"'.format(value.replace('"', "'"))
        elif isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f'value type "{type(value).__name__}" is not supported for set')
        else:
            out = str(value)
        if self._sleeping and key != "sleep":
            logger.debug('Display sleeps, "%s" not set', key)
            return None
        return await self.command(f"{key}={out}", wait_s=wait_s)

    async def _command(
        self, command: str, wait_s: float = IO_TIMEOUT, attempts: int | None = None
    ) -> Value | bool | None:
        assert attempts is None or attempts > 0
        attempts_remained = attempts or self.reconnect_attempts
        last_exception: NextionError | None = None
        while attempts_remained > 0:
            attempts_remained -= 1
            if isinstance(last_exception, CommandTimeoutError):
                try:
                    logger.debug("Reconnecting to the display")
                    await self.reconnect()
                    last_exception = None
                except ConnectionFailedError:
                    logger.debug("Reconnecting to the display failed")
                    await asyncio.sleep(1)
                    continue
            self.flush_read_buffer()
            self.write_command(command)
            result: bool | None = None
            data: Value | None = None
            finished = False
            while not finished:
                try:
                    response = await self.read_packet(wait_s=wait_s)
                except TimeoutError:
                    logger.debug('Display command "%s" timeout', command)
                    last_exception = CommandTimeoutError(
                        f'Command "{command}" response was not received'
                    )
                    await asyncio.sleep(IO_TIMEOUT)
                    break
                if len(response) == 0:
                    finished = True
                    if result is None:
                        result = True
                elif len(response) == 1:  # a return code
                    if response[0] != 0x01:
                        raise CommandFailedError(command, response[0])
                    result = True
                    finished = True
                else:
                    kind, raw = response[0], response[1:]
                    if kind == ResponseType.PAGE:
                        data = raw[0]
                    elif kind == ResponseType.STRING:
                        data = raw.decode(self.encoding, "replace")
                    elif kind == ResponseType.NUMBER and len(raw) == 4:
                        data = struct.unpack("<i", raw)[0]
                    else:
                        logger.error("Unknown data received: %s", binascii.hexlify(response))
                    if command.partition(" ")[0] in ("get", "sendme"):
                        finished = True
            else:
                return data if data is not None else result
        if last_exception is not None:
            raise last_exception
        return None  # pragma: no cover - only after a failed reconnect, which keeps the timeout

    # --- firmware -----------------------------------------------------------------------

    async def upload_firmware(
        self,
        file: BinaryIO,
        size: int,
        upload_baud: int = UPLOAD_BAUDRATE,
        progress: Callable[[int], None] | None = None,
    ) -> None:
        """Send ``size`` bytes of firmware from ``file`` (Pi-Ager ``upload_firmware``).

        ``progress`` gets the bytes sent so far after every confirmed piece. Raises
        :class:`UploadFailedError`, or another :class:`NextionError` if the display does
        not wake up. Either way the port is closed afterwards; the display needs a few
        seconds before :meth:`connect` finds it again.
        """
        if upload_baud not in BAUDRATES:
            raise ValueError(f"Baudrate {upload_baud} wird nicht unterstützt")
        if size <= 0:
            raise UploadFailedError("Die Firmware-Datei ist leer.")
        if self._port is None:
            raise ConnectionFailedError("The display is not connected")
        async with self._command_lock:
            try:
                await self._upload(file, size, upload_baud, progress)
            finally:
                self._raw = None
                self.close()

    async def _upload(
        self,
        file: BinaryIO,
        size: int,
        upload_baud: int,
        progress: Callable[[int], None] | None,
    ) -> None:
        logger.info("About to upload %d bytes", size)
        baudrate = self.baudrate or upload_baud
        await self._command("sleep=0")
        self._sleeping = False
        await asyncio.sleep(WAKE_UP_S)
        try:
            await self._command("usup=1")
            await self._command("ussp=0")
        except CommandFailedError as exc:
            logger.warning("Additional sleep configuration failed: %s", exc)

        command = f"whmi-wri {size},{upload_baud},0"
        self.write_command(command)
        # the instruction has to be out before the port closes
        await asyncio.sleep(transfer_s(len(command) + len(EOL), baudrate) + 0.05)
        logger.info("Reconnecting at new baud rate: %d", upload_baud)
        self.close()
        raw = self._raw = RawReader()
        try:
            self._port = self._open_port(self.path, upload_baud, self._data_received)
        except OSError as exc:
            raise UploadFailedError(f"Die Schnittstelle ließ sich nicht öffnen: {exc}") from exc
        await self._expect_ack(raw, UPLOAD_READY_S, "nimmt die Firmware nicht an")
        logger.info("Device is ready to accept upload")

        sent = 0
        reported = -1
        while chunk := file.read(UPLOAD_CHUNK):
            if self._port is None:  # pragma: no cover - only if the port went away
                raise UploadFailedError("Die Verbindung zum Display ist abgerissen.")
            self._port.write(chunk)
            # Pi-Ager: twelve bits per byte at the display's usual speed, plus a second
            wait = len(chunk) * 12 / baudrate + 1
            await self._expect_ack(raw, wait, f"hat nach {sent + len(chunk)} Bytes abgebrochen")
            sent += len(chunk)
            if progress is not None:
                progress(sent)
            percent = sent * 100 // size
            if percent // 10 != reported // 10:
                reported = percent
                logger.info("Uploaded: %d %%", percent)
        if sent != size:
            raise UploadFailedError(
                f"Die Datei war kürzer als angekündigt ({sent} von {size} Bytes)."
            )
        logger.info("Successfully uploaded %d bytes", sent)

    async def _expect_ack(self, raw: RawReader, wait_s: float, problem: str) -> None:
        try:
            answer = await raw.read_byte(wait_s)
        except TimeoutError:
            raise UploadFailedError(f"Das Display {problem} (keine Antwort).") from None
        if answer != UPLOAD_ACK:
            rest = binascii.hexlify(bytes([answer]) + raw.rest()).decode()
            raise UploadFailedError(f"Das Display {problem} (Antwort {rest}).")
