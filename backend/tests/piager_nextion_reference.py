# SPDX-License-Identifier: GPL-3.0-only
# Auszug aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_nextion/ (constants.py, exceptions.py, protocol/base.py,
# protocol/nextion.py, client.py) und opt/pi-ager/pi_ager_cl_nextion.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
# mypy: ignore-errors
"""Pi-Ager's display code, the reference for the tests of ours.

The blocks between the markers "unverändert" and "Ende" are copied from Pi-Ager without
any change, which is why ruff skips this file:

* ``pi_ager_nextion``: constants, exceptions, ``BasicProtocol`` and ``NextionProtocol``
  (cutting the received bytes into packets) and the client ``Nextion`` (connecting,
  instructions, events);
* ``pi_ager_cl_nextion.py``: ``Timer`` and the display thread ``cl_nextion`` with its
  pages and buttons.

Only what surrounds them is new: the imports, and stand-ins for what the copied code
uses from the rest of Pi-Ager and from outside libraries:

* ``serial_asyncio.create_serial_connection`` calls :data:`serial_factory` (set by the
  tests) with the protocol, the port and the baud rate; it returns the transport;
* Pi-Ager's database is the dict :data:`tables` (``{table: {key: value}}``); every
  write is also appended to :data:`writes`;
* ``pi_ager_names`` returns every name as its own text (``status_pi_ager_key`` is the
  key ``"status_pi_ager_key"``), except ``relay_on`` and ``relay_off``;
* ``globals`` records every change of the light in :data:`light_requests`;
* ``typing.ByteString``, which Python 3.13 marks as deprecated, is ``bytes`` and
  ``bytearray``; the logger, ``RPi.GPIO``, ``pi_ager_helper`` and gettext's ``_`` do
  nothing that matters here.

Load it while an event loop runs: ``Nextion`` takes the running loop as a default
argument when its class is defined.
"""

import asyncio
import binascii
import logging
import os
import stat
import struct
import subprocess
import threading
import time
import types
import typing as _typing
from collections import namedtuple
from enum import IntEnum
from io import BufferedReader

_logger = logging.getLogger("piager_nextion_reference")

serial_factory = None
"""``serial_factory(protocol, url, baudrate)``: the transport, or raises ``OSError``."""
tables = {}
"""Pi-Ager's database: ``{table: {key: value}}``."""
writes = []
"""``(table, key, value)`` for every write to the database."""
light_requests = []
"""Every ``requested_state_light`` the display thread sets, in order."""


class _Logger:
    def debug(self, *args, **kwargs):
        _logger.debug(*args)

    def info(self, *args, **kwargs):
        _logger.info(*args)

    def warning(self, *args, **kwargs):
        _logger.warning(*args)

    def error(self, *args, **kwargs):
        _logger.error(*args)

    def exception(self, *args, **kwargs):
        _logger.error(*args)


class cl_fact_logger:
    @classmethod
    def get_instance(cls):
        return _Logger()


async def _create_serial_connection(loop, protocol_factory, url, baudrate):
    protocol = protocol_factory()
    transport = serial_factory(protocol, url, baudrate)
    protocol.connection_made(transport)
    return transport, protocol


serial_asyncio = types.SimpleNamespace(create_serial_connection=_create_serial_connection)
typing = types.SimpleNamespace(Callable=_typing.Callable, ByteString=(bytes, bytearray))


class _Names:
    relay_on = False  # Pi-Ager's relays switch on at 0 V
    relay_off = True

    def __getattr__(self, name):
        return name


pi_ager_names = _Names()


def _get_table_value(table, key):
    return tables[table][key]


def _update_value_in_table(table, key, value):
    tables.setdefault(table, {})[key] = value
    writes.append((table, key, value))


pi_ager_database = types.SimpleNamespace(
    get_table_value=_get_table_value,
    update_value_in_table=_update_value_in_table,
    update_nextion_table=lambda progress, status: None,
)


class _Globals:
    def __setattr__(self, name, value):
        if name == "requested_state_light":
            light_requests.append(value)
        object.__setattr__(self, name, value)


globals = _Globals()
globals.hands_off_light_switch = False
light_requests.clear()
pi_ager_helper = types.SimpleNamespace(
    eval_humidifier_delay_offset=lambda temperature: None,
    eval_cooler_heater_offsets=lambda temperature: None,
)
pi_ager_gpio_config = types.SimpleNamespace(gpio_light=8)
gpio = types.SimpleNamespace(
    BCM="BCM", OUT="out", setwarnings=lambda flag: None, setmode=lambda mode: None,
    setup=lambda pin, direction: None, output=lambda pin, level: None,
)


def _(text):
    return text


# --- pi_ager_nextion/constants.py, Zeilen 1 bis 2, unverändert ---------------------------
IO_TIMEOUT = 0.5  # Background picture change takes 180ms + first variable set after a wakeup takes 240ms + some buffer.
BAUDRATES = [2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400]
# --- Ende pi_ager_nextion/constants.py --------------------------------------------------------


# --- pi_ager_nextion/exceptions.py, Zeilen 1 bis 39, unverändert -------------------------
command_failed_codes = {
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


class NextionException(Exception):
    pass


class ConnectionFailed(NextionException):
    pass


class CommandFailed(NextionException):
    def __init__(self, command, code):
        if code in command_failed_codes:
            msg = "%s for command: %s" % (command_failed_codes[code], command)
        else:
            msg = "Unknown response code 0x%02x for command: '%s'" % (code, command)

        super(CommandFailed, self).__init__(msg)


class CommandTimeout(NextionException):
    pass
# --- Ende pi_ager_nextion/exceptions.py -------------------------------------------------------


# --- pi_ager_nextion/protocol/base.py, Zeilen 9 bis 51, unverändert ----------------------
class BasicProtocol(asyncio.Protocol):
    def __init__(self):
        self.transport = None
        self.queue = asyncio.Queue()
        self.connect_future = asyncio.get_event_loop().create_future()
        self.disconnect_future = asyncio.get_event_loop().create_future()

    async def close(self):
        if self.transport:
            self.transport.close()

        await self.disconnect_future

    async def wait_connection(self):
        await self.connect_future

    def connection_made(self, transport):
        self.transport = transport
        cl_fact_logger.get_instance().info("Connected to serial")
        self.connect_future.set_result(True)

    def data_received(self, data):
        cl_fact_logger.get_instance().debug("received: %s", binascii.hexlify(data))
        self.queue.put_nowait(data)

    def read_no_wait(self) -> bytes:
        return self.queue.get_nowait()

    async def read(self) -> bytes:
        return await self.queue.get()

    def write(self, data: bytes, eol=True):
        assert isinstance(data, bytes)
        self.transport.write(data)
        cl_fact_logger.get_instance().debug("sent: %d bytes", len(data))

    def connection_lost(self, exc):
        cl_fact_logger.get_instance().error("Connection lost")
        if not self.connect_future.done():
            self.connect_future.set_result(False)
        # self.connect_future = asyncio.get_event_loop().create_future()
        if not self.disconnect_future.done():
            self.disconnect_future.set_result(True)
# --- Ende pi_ager_nextion/protocol/base.py ----------------------------------------------------


# --- pi_ager_nextion/protocol/nextion.py, Zeilen 12 bis 117, unverändert -----------------
class EventType(IntEnum):
    TOUCH = 0x65  # Touch event
    TOUCH_COORDINATE = 0x67  # Touch coordinate
    TOUCH_IN_SLEEP = 0x68  # Touch event in sleep mode
    AUTO_SLEEP = 0x86  # Device automatically enters into sleep mode
    AUTO_WAKE = 0x87  # Device automatically wake up
    STARTUP = 0x88  # System successful start up
    SD_CARD_UPGRADE = 0x89  # Start SD card upgrade


class ResponseType(IntEnum):
    STRING = 0x70
    NUMBER = 0x71
    PAGE = 0x66


class NextionProtocol(BasicProtocol):
    EOL = b"\xff\xff\xff"

    PACKET_LENGTH_MAP = {
        0x00: 6,  # Nextion Startup
        0x24: 4,  # Serial Buffer Overflow
        0x65: 7,  # Touch Event
        0x66: 5,  # Current Page Number
        0x67: 9,  # Touch Coordinate(awake)
        0x68: 9,  # Touch Coordinate(sleep)
        0x71: 8,  # Numeric Data Enclosed
        0x86: 4,  # Auto Entered Sleep Mode
        0x87: 4,  # Auto Wake from Sleep
        0x88: 4,  # Nextion Ready
        0x89: 4,  # Start microSD Upgrade
        0xFD: 4,  # Transparent Data Finished
        0xFE: 4,  # Transparent Data Ready
    }

    def __init__(self, event_message_handler: typing.Callable):
        super(NextionProtocol, self).__init__()
        self.buffer = b""
        self.dropped_buffer = b""
        self.event_message_handler = event_message_handler

    def is_event(self, message):
        return len(message) > 0 and message[0] in EventType.__members__.values()

    def data_received(self, data):
        self.buffer += data

        while True:
            message = self._extract_packet()

            if message is None:  # EOL not found
                break

            self._reset_dropped_buffer()
            cl_fact_logger.get_instance().debug("received: %s", binascii.hexlify(message))

            if self.is_event(message):
                self.event_message_handler(message)
            else:
                self.queue.put_nowait(message)

    def _reset_dropped_buffer(self):
        if len(self.dropped_buffer):
            cl_fact_logger.get_instance().warning(
                "Junk received. Dropped bytes %s", binascii.hexlify(self.dropped_buffer)
            )
            self.dropped_buffer = b""

    def _extract_packet(self):
        if len(self.buffer) < 3:
            return None

        expected_packet_length = self.PACKET_LENGTH_MAP.get(self.buffer[0])
        if expected_packet_length is None:
            return self._extract_varied_length_packet()
        else:
            return self._extract_fixed_length_packet(expected_packet_length)

    def _extract_fixed_length_packet(self, expected_packet_length):
        buffer_len = len(self.buffer)
        if buffer_len < expected_packet_length:
            return None

        full_message = self.buffer[:expected_packet_length]
        if not full_message.endswith(self.EOL):
            message = self._extract_varied_length_packet()
            if message is None:
                return None

            self.dropped_buffer += message + self.EOL
            return self._extract_packet()
        self.buffer = self.buffer[expected_packet_length:]
        return full_message[:-3]

    def _extract_varied_length_packet(self):
        message, eol, leftover = self.buffer.partition(self.EOL)
        if eol == b"":
            return None

        self.buffer = leftover
        return message

    def write(self, data: bytes, eol=True):
        assert isinstance(data, bytes)
        self.transport.write(data + self.EOL if eol else b"")
        cl_fact_logger.get_instance().debug("sent: %s", data)
# --- Ende pi_ager_nextion/protocol/nextion.py -------------------------------------------------


# --- pi_ager_nextion/client.py, Zeilen 38 bis 431, unverändert ---------------------------
TouchDataPayload = namedtuple("Touch", "page_id component_id touch_event")
TouchCoordinateDataPayload = namedtuple("TouchCoordinate", "x y touch_event")


class Nextion:
    def __init__(
        self,
        url: str,
        baudrate: int = None,
        event_handler: typing.Callable[[EventType, any], None] = None,
        loop=asyncio.get_event_loop(),
        reconnect_attempts: int = 3,
        encoding: str = "ascii",
    ):
        self._loop = loop

        self._url = url
        self._baudrate = baudrate
        self._connection = None
        self._command_lock = asyncio.Lock()
        self.event_handler = event_handler or (
            lambda t, d: cl_fact_logger.get_instance().debug("Event %s data: %s" % (t, str(d)))
        )
        self.reconnect_attempts = reconnect_attempts
        self.encoding = encoding

        self._sleeping = True
        self.sets_todo = {}

    async def on_startup(self):
        await self.command("bkcmd=3")  # Let's ensure we receive expected responses

    async def on_wakeup(self):
        cl_fact_logger.get_instance().debug('Updating variables after wakeup: "%s"', str(self.sets_todo))
        for k, v in self.sets_todo.items():
            self._loop.create_task(self.set(k, v))
        self.sets_todo = {}
        self._sleeping = False

    def event_message_handler(self, message):
        cl_fact_logger.get_instance().debug("Handle event: %s", message)

        typ = message[0]
        # cl_fact_logger.get_instance().debug("event: 0x%02x", typ)
        if typ == EventType.TOUCH:  # Touch event
            self.event_handler(
                EventType(typ),
                TouchDataPayload._make(struct.unpack("BBB", message[1:])),
            )
        elif typ == EventType.TOUCH_COORDINATE:  # Touch coordinate
            self.event_handler(
                EventType(typ),
                TouchCoordinateDataPayload._make(struct.unpack("HHB", message[1:])),
            )
        elif typ == EventType.TOUCH_IN_SLEEP:  # Touch event in sleep mode
            self.event_handler(
                EventType(typ),
                TouchCoordinateDataPayload._make(struct.unpack("HHB", message[1:])),
            )
        elif typ == EventType.AUTO_SLEEP:  # Device automatically enters into sleep mode
            self._sleeping = True
            self.event_handler(EventType(typ), None)
        elif typ == EventType.AUTO_WAKE:  # Device automatically wake up
            self._loop.create_task(self.on_wakeup())
            self.event_handler(EventType(typ), None)
        elif typ == EventType.STARTUP:  # System successful start up
            self._sleeping = False
            self._loop.create_task(self.on_startup())
            self.event_handler(EventType(typ), None)
        elif typ == EventType.SD_CARD_UPGRADE:  # Start SD card upgrade
            self.event_handler(EventType(typ), None)
        else:
            cl_fact_logger.get_instance().warning("Other event: 0x%02x", typ)

    def _make_protocol(self) -> NextionProtocol:
        return NextionProtocol(event_message_handler=self.event_message_handler)

    async def _connect_at_baud(self, baud):
        delay_between_connect_attempts = (1000000 / baud + 30) / 1000

        cl_fact_logger.get_instance().info("Connecting: %s, baud: %s", self._url, baud)
        try:
            await self._create_serial_connection(baud)
        except OSError as e:
            if e.errno == 2:
                raise ConnectionFailed("Failed to open serial connection: %s" % e)
            else:
                cl_fact_logger.get_instance().warning("Baud %s not supported: %s", baud, e)
                return False

        await self._connection.wait_connection()

        self.write_command(
            "DRAKJHSUYDGBNCJHGJKSHBDN"
        )  # exit active Protocol Reparse and return to passive mode
        try:
            await self.read_packet(
                timeout=delay_between_connect_attempts
            )  # We do not care what response will be here
        except asyncio.TimeoutError:
            pass

        await asyncio.sleep(delay_between_connect_attempts)  # (1000000/baud rate)+30ms

        result = await self._attempt_connect_messages(delay_between_connect_attempts)

        if result:
            return result
        else:
            cl_fact_logger.get_instance().warning("No valid reply on %d baud. Closing connection", baud)
            await self._connection.close()
            return False

    async def _attempt_connect_messages(self, delay_between_connect_attempts):
        result = None
        for connect_message in [
            b"connect",  # traditional connect instruction
            b"\xff\xffconnect",  # connect instruction using the broadcast address of 65535
        ]:
            self.write_command(connect_message)
            try:
                result = await self.read_packet(timeout=delay_between_connect_attempts)
                if result[:6] == b"comok ":
                    break
                else:
                    cl_fact_logger.get_instance().warning("Wrong reply %s to connect attempt", result)
            except asyncio.TimeoutError:
                pass  # Attempt a next method
        return result

    async def _create_serial_connection(self, baud):
        _, self._connection = await serial_asyncio.create_serial_connection(
            self._loop, self._make_protocol, url=self._url, baudrate=baud
        )

    async def connect(self) -> None:
        try:
            result = await self._try_connect_on_different_baudrates()

            data = result[7:].decode().split(",")
            cl_fact_logger.get_instance().info(
                "Address: %s", data[1]
            )  # <unknown>-<address>, if address then all commands need to be
            # prepended with address. See https://nextion.tech/2017/12/08/nextion-hmi-upload-protocol-v1-1/
            cl_fact_logger.get_instance().info("Detected model: %s", data[2])
            cl_fact_logger.get_instance().info("Firmware version: %s", data[3])
            cl_fact_logger.get_instance().info("Serial number: %s", data[5])
            cl_fact_logger.get_instance().info("Flash size: %s", data[6])

            try:
                await self._command("bkcmd=3", attempts=1)
            except CommandTimeout as e:
                pass  # it is fine

            await self._update_sleep_status()

            cl_fact_logger.get_instance().info("Successfully connected to the device")
        except ConnectionFailed:
            cl_fact_logger.get_instance().exception("Connection failed")
            raise
        except:
            cl_fact_logger.get_instance().exception("Unexpected exception during connect")
            raise

    async def _update_sleep_status(self):
        self._sleeping = bool(await self._command("get sleep"))
        # cl_fact_logger.get_instance().info("update sleep mode = " + str(self._sleeping))
        
    async def _try_connect_on_different_baudrates(self):
        baudrates = self._get_priority_ordered_baudrates()

        for baud in baudrates:
            result = await self._connect_at_baud(baud)
            if result:
                self._baudrate = baud
                break
            else:
                cl_fact_logger.get_instance().warning("Baud %d did not work", baud)
        else:
            raise ConnectionFailed("No baud rate suited")
        return result

    def _get_priority_ordered_baudrates(self):
        baudrates = BAUDRATES.copy()
        if self._baudrate:  # if a baud rate specified put it first in array
            try:
                baudrates.remove(self._baudrate)
            except ValueError:
                pass
            baudrates.insert(0, self._baudrate)
        return baudrates

    async def reconnect(self):
        await self._connection.close()
        await self.connect()

    async def disconnect(self) -> None:
        await self._connection.close()

    async def read_packet(self, timeout=IO_TIMEOUT) -> bytes:
        return await asyncio.wait_for(self._connection.read(), timeout=timeout)

    async def get(self, key, timeout=IO_TIMEOUT):
        return await self.command("get %s" % key, timeout=timeout)

    async def set(self, key, value, timeout=IO_TIMEOUT):
        if isinstance(value, str):
            out_value = '"%s"' % value
        elif isinstance(value, float):
            cl_fact_logger.get_instance().warning("Float is not supported. Converting to string")
            out_value = '"%s"' % str(value)
        elif isinstance(value, int):
            out_value = str(value)
        else:
            raise AssertionError(
                'value type "%s" is not supported for set' % type(value).__name__
            )

        if self._sleeping and key not in ["sleep"]:
            cl_fact_logger.get_instance().debug(
                'Device sleeps. Scheduling "%s" set for execution after wakeup', key
            )
            # self.sets_todo[key] = value
        else:
            return await self.command("%s=%s" % (key, out_value), timeout=timeout)

    async def _command(self, command: str, timeout=IO_TIMEOUT, attempts=None):
        assert attempts is None or attempts > 0

        attempts_remained = attempts or self.reconnect_attempts
        last_exception = None
        while attempts_remained > 0:
            attempts_remained -= 1
            # cl_fact_logger.get_instance().debug("Attempts remained : %d", attempts_remained)
            if isinstance(last_exception, CommandTimeout):
                try:
                    cl_fact_logger.get_instance().info("Reconnecting")
                    await self.reconnect()
                    last_exception = None
                except ConnectionFailed:
                    cl_fact_logger.get_instance().error("Reconnect failed")
                    await asyncio.sleep(1)
                    continue

            self.flush_read_buffer()

            self.write_command(command)

            result = None
            data = None
            finished = False

            while not finished:
                try:
                    response = await self.read_packet(timeout=timeout)
                except asyncio.TimeoutError as e:
                    cl_fact_logger.get_instance().error('Command "%s" timeout.', command)
                    last_exception = CommandTimeout(
                        'Command "%s" response was not received' % command
                    )
                    await asyncio.sleep(IO_TIMEOUT)
                    break

                res_len = len(response)
                if res_len == 0:
                    finished = True
                    if result is None:
                        result = True
                elif res_len == 1:  # is response code
                    response_code = response[0]
                    if response_code == 0x01:  # success
                        result = True
                        finished = True
                    else:
                        raise CommandFailed(command, response_code)
                else:
                    type_ = response[0]
                    raw = response[1:]
                    if type_ == ResponseType.PAGE:  # Page ID
                        data = raw[1]
                    elif type_ == ResponseType.STRING:  # string
                        data = raw.decode(self.encoding)
                    elif type_ == ResponseType.NUMBER:  # number
                        data = struct.unpack("i", raw)[0]
                    else:
                        cl_fact_logger.get_instance().error(
                            "Unknown data received: %s" % binascii.hexlify(response)
                        )
                    if command.partition(" ")[0] in ["get", "sendme"]:
                        finished = True
            else:  # this will run if loop ended successfully
                # cl_fact_logger.get_instance().info('_command returned')
                return data if data is not None else result

        if last_exception is not None:
            # cl_fact_logger.get_instance().info('_command returned with exception')
            raise last_exception
            
      
    def write_command(self, command):
        if not isinstance(command, typing.ByteString):
            command = command.encode(self.encoding)

        self._connection.write(command)

    def flush_read_buffer(self):
        try:
            while True:
                cl_fact_logger.get_instance().debug("Flushing message: %s", self._connection.read_no_wait())
        except asyncio.QueueEmpty:
            pass

    async def command(self, command: str, timeout=IO_TIMEOUT, attempts=None):
        # cl_fact_logger.get_instance().info('Start command lock')
        async with self._command_lock:
            return await self._command(command, timeout=timeout, attempts=attempts)
        
    def is_sleeping(self):
        return self._sleeping

    async def sleep(self):
        if self._sleeping:
            return
        await self.set("sleep", 1)
        self._sleeping = True

    async def wakeup(self):
        if not self._sleeping:
            return
        await self.set("sleep", 0)
        await self.on_wakeup()

    async def dim(self, val: int):
        assert 0 <= val <= 100
        await self.set("dim", val)

    def _make_upload_protocol(self) -> BasicProtocol:
        return BasicProtocol()

    async def upload_firmware(self, file: BufferedReader, upload_baud=None):
        upload_baud = upload_baud or self._baudrate
        assert upload_baud in BAUDRATES

        file_size = os.fstat(file.fileno()).st_size

        cl_fact_logger.get_instance().info("About to upload %d bytes" % (file_size))
        await self.set("sleep", 0)
        await asyncio.sleep(0.15)
        try:
            await self.set("usup", 1)
            await self.set("ussp", 0)
        except CommandFailed as e:
            cl_fact_logger.get_instance().warning("Additional sleep configuration failed: %s" % str(e))

        self.write_command("whmi-wri %d,%d,0" % (file_size, upload_baud))
        cl_fact_logger.get_instance().info("Reconnecting at new baud rate: %d" % (upload_baud))
        await self._connection.close()
        _, self._connection = await serial_asyncio.create_serial_connection(
            self._loop, self._make_upload_protocol, url=self._url, baudrate=upload_baud
        )

        res = await self.read_packet(timeout=1)
        if res != b"\x05":
            raise IOError(
                "Wrong response to upload command: %s" % binascii.hexlify(res)
            )

        cl_fact_logger.get_instance().info("Device is ready to accept upload")

        uploaded_bytes = 0
        chunk_size = 4096
        uploaded_percentage = -1
        while True:
            buf = file.read(chunk_size)
            if not buf:
                break
            self._connection.write(buf, eol=False)

            timeout = len(buf) * 12 / self._baudrate + 1
            res = await self.read_packet(timeout=timeout)
            if res != b"\x05":
                raise IOError(
                    "Wrong response while uploading chunk: %s" % binascii.hexlify(res)
                )

            uploaded_bytes += len(buf)
            uploaded_percentage_tmp = int(uploaded_bytes / file_size * 500) # every 0.2 %
            if uploaded_percentage_tmp != uploaded_percentage:
                uploaded_percentage = uploaded_percentage_tmp
                cl_fact_logger.get_instance().info("Uploaded: %.1f %%" % (uploaded_percentage/5.0))
                pi_ager_database.update_nextion_table(uploaded_percentage, "running") # every 0.2 % 
                
        cl_fact_logger.get_instance().info("Successfully uploaded %d bytes" % uploaded_bytes)
        pi_ager_database.update_nextion_table(500, "success")
# --- Ende pi_ager_nextion/client.py -----------------------------------------------------------


# --- pi_ager_cl_nextion.py, Zeilen 37 bis 932, unverändert -------------------------------
class Timer:
    def __init__(self, timeout, callback):
        self._timeout = timeout
        self._callback = callback
        self._task = None

    async def _job(self):
        await asyncio.sleep(self._timeout)
        await self._callback()

    def start(self):
        self._task = asyncio.ensure_future(self._job())
        
    def cancel(self):
        self._task.cancel()

class cl_nextion( threading.Thread ):

    def __init__( self ):
        super().__init__() 
        
        self.client = None
        self.waiter_task = None
        self.wakeup_task = None
        self.stop_event = None
        self.button_event = None
        self.wakeup_event = None
        self.reconnect_event = None
        # self.original_sigint_handler = signal.getsignal(signal.SIGINT)
        self.data = None
        self.type_ = None
        self.loop = None
        self.current_page_id = None
        self.current_theme = 'fridge'
        self.test_flag = False
        self.light_status = False
        self.light_timer = Timer(600, self.turn_off_light)
        
    def nextion_event_handler(self, type_, data):

        if type_ == EventType.STARTUP:
            cl_fact_logger.get_instance().debug('We have booted up!')
        elif type_ == EventType.TOUCH:
            cl_fact_logger.get_instance().debug('A button (id: %d) was touched on page %d' % (data.component_id, data.page_id))
            self.data = data
            self.type_ = type_
            self.current_page_id = data.page_id
            self.loop.call_soon_threadsafe(self.button_event.set)
        elif type_ == EventType.AUTO_WAKE:
            cl_fact_logger.get_instance().debug('nextion event handler found AUTO_WAKE')
            self.loop.call_soon_threadsafe(self.wakeup_event.set)
        else:    
            cl_fact_logger.get_instance().debug('Event %s data: %s', type_, str(data))
        
    async def update_light_val(self):
        if self.light_status == False:      # turn off
            await self.client.set('values.status_light.val', 0)
            if self.current_theme == 'fridge':
                await self.client.set('btn_light.pic', 12) 
            else:
                await self.client.set('btn_light.pic', 39)
        else:
            await self.client.set('values.status_light.val', 1)
            if self.current_theme == 'fridge':
                await self.client.set('btn_light.pic', 13)
            else:
                await self.client.set('btn_light.pic', 41) 
                
    async def turn_off_light(self):
        cl_fact_logger.get_instance().info(_('Light turned off after 10 minutes timeout'))
        # gpio.output(pi_ager_gpio_config.gpio_light, True)
        globals.requested_state_light = pi_ager_names.relay_off
        globals.hands_off_light_switch = False
        self.light_status = False       # turn off
        # pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_light_key, 0)
        if self.current_theme == 'fridge':
            await self.client.set('btn_light.pic', 12) 
        else:
            await self.client.set('btn_light.pic', 39)
        await self.client.set('values.status_light.val', 0) 
        
    async def control_light_status(self):
        #light_status = await self.client.get('values.status_light.val')  
        if self.light_status == True:
            cl_fact_logger.get_instance().info(_('Light turned off'))
            self.light_status = False       # turn off
            if self.current_theme == 'fridge':
                await self.client.set('btn_light.pic', 12) 
            else:
                await self.client.set('btn_light.pic', 39)
            self.light_timer.cancel()                
            # gpio.output(pi_ager_gpio_config.gpio_light, True)
            globals.requested_state_light = pi_ager_names.relay_off
            globals.hands_off_light_switch = False
            await self.client.set('values.status_light.val', 0) 
            # pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_light_key, 0)
            
        else:
            cl_fact_logger.get_instance().info(_('Light turned on'))
            self.light_status = True       # turn on
            if self.current_theme == 'fridge':
                await self.client.set('btn_light.pic', 13)
            else:
                await self.client.set('btn_light.pic', 41)
            self.light_timer.start()
            globals.hands_off_light_switch = True 
            globals.requested_state_light = pi_ager_names.relay_on
            await self.client.set('values.status_light.val', 1)
            # gpio.output(pi_ager_gpio_config.gpio_light, False)
            # pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_light_key, 1)
    
    async def control_piager_start_stop(self):  # start/stop pi-ager
        button_state = await self.client.get('btn_piager.val')
        if button_state == 0:
            pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_agingtable_key, 0)
            pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key, 0)
        else:
            pi_ager_database.update_value_in_table(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key, 1)
    
    async def init_page_17_19(self):  # initialize values  
        temp_soll = round(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key))
        humitidy_soll = round(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key))
        modus = int(pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.modus_key))
        
        await self.client.set('n_temp_soll.val', temp_soll)
        await self.client.set('n_hum_soll.val', humitidy_soll)
        await self.client.set('n_mod.val',modus)

    async def save_page_17_19_values(self):
        # check if agingtable is active, if active do not save new values
        status_agingtable = int(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_agingtable_key ))
        if (status_agingtable == 1):
            await self.init_page_17_19()
            return
            
        #get values and check if within limits
        temp_soll = await self.client.get('n_temp_soll.val')
        hum_soll = await self.client.get('n_hum_soll.val')
        modus = await self.client.get('n_mod.val')
    
        if (temp_soll < -11):
            temp_soll = -11
            await self.client.set('n_temp_soll.val', temp_soll)
        elif (temp_soll > 70):
            temp_soll = 70
            await self.client.set('n_temp_soll.val', temp_soll)
            
        if (hum_soll < 0):
            hum_soll = 0
            await self.client.set('n_hum_soll.val', hum_soll)
        elif (hum_soll > 99):
            hum_soll = 99
            await self.client.set('n_hum_soll.val', hum_soll)
            
        if (modus < 0):
            modus = 0
            await self.client.set('n_mod.val', modus)
        elif (modus > 4):
            modus = 4
            await self.client.set('n_mod.val', modus)  
            
        pi_ager_database.update_value_in_table(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key, temp_soll)    
        pi_ager_database.update_value_in_table(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key, hum_soll)    
        pi_ager_database.update_value_in_table(pi_ager_names.config_settings_table, pi_ager_names.modus_key, modus)
        #  update humidifier control settings, delay and hysteresis offset
        pi_ager_helper.eval_humidifier_delay_offset( temp_soll )
        # update cooler and heater hysteresis offsets
        pi_ager_helper.eval_cooler_heater_offsets( temp_soll)
        
    async def wakeup_waiter(self, event):   # process touch screen wakeup event
        try:
            while True:
                await self.wakeup_event.wait()
                cl_fact_logger.get_instance().debug('wakeup_waiter: wakeup event happened')
                await self.update_light_val()
                self.wakeup_event.clear()
                cl_fact_logger.get_instance().debug('wakeup event processed')
        except Exception as e:
            cl_fact_logger.get_instance().error(_('wakeup_waiter stopped ') + str(e))
            pass
            
    async def button_waiter(self, event):   # process touch screen button events
        try:
            while True:
#                print('waiting for button pressed ...')
                await self.button_event.wait()
#                print('... got it!')
                cl_fact_logger.get_instance().debug('button_waiter: page_id = %d, component_id = %d' % (self.data.page_id, self.data.component_id))
                if self.data.component_id == -1:    # component_id = -1 to signal powergood event happened. Activate last active page_id
                    # await self.client.set('sleep', 0)
                    cmd = 'page ' + str(self.data.page_id)
                    await self.client.command(cmd)
                    self.current_page_id = self.data.page_id
                elif self.data.page_id == 0:
                    # await self.client.set('sleep', 0)
                    await self.client.command('page 1')
                    self.current_page_id = 1
                elif self.data.page_id == 8:    # boot_steak
                    await self.client.command('page 9')
                    self.current_page_id = 9    # main_steak
                elif self.data.page_id == 1 and self.data.component_id == 8:    # main_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 1 and self.data.component_id == 7:    # main_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2
                elif self.data.page_id == 1 and self.data.component_id == 9:    # main_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6                                    # info_fridge
                elif self.data.page_id == 2 and self.data.component_id == 6:    # menu_fridge, btn_light
                    await self.control_light_status()    
                elif self.data.page_id == 2 and self.data.component_id == 1:    # menu_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1                    
                elif self.data.page_id == 2 and self.data.component_id == 2:    # menu_fridge, btn_states
                    await self.client.command('page 3')
                    self.current_page_id = 3  
                elif self.data.page_id == 2 and self.data.component_id == 3:    # menu_fridge, btn_values
                    await self.client.command('page 4')
                    self.current_page_id = 4  
                elif self.data.page_id == 2 and self.data.component_id == 4:    # menu_fridge, btn_settings
                    await self.client.command('page 7')
                    self.current_page_id = 7  
                elif self.data.page_id == 2 and self.data.component_id == 5:    # menu_fridge, btn_info
                    await self.init_info_page_values()
                    await self.client.command('page 6')
                    self.current_page_id = 6  
                elif self.data.page_id == 2 and self.data.component_id == 7:    # menu_fridge, btn_themes
                    if (self.current_theme == 'steak'):
                        self.current_theme = 'fridge'
                        await self.client.command('page 2')
                        self.current_page_id = 2 
                    else:
                        self.current_theme = 'steak'
                        await self.client.command('page 10')
                        self.current_page_id = 10
                elif self.data.page_id == 2 and self.data.component_id == 8:    # menu_fridge, btn_control
                    await self.client.command('page 17')
                    self.current_page_id = 17
                    await self.init_page_17_19()
                elif self.data.page_id == 2 and self.data.component_id == 9:    # menu_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6 
                elif self.data.page_id == 3 and self.data.component_id == 1:    # states_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 3 and self.data.component_id == 10:   # states_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2                    
                elif self.data.page_id == 3 and self.data.component_id == 11:   # states_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1
                elif self.data.page_id == 3 and self.data.component_id == 12:   # states_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6     
                elif self.data.page_id == 4 and self.data.component_id == 1:    # values_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 4 and self.data.component_id == 2:    # values_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2
                elif self.data.page_id == 4 and self.data.component_id == 11:   # values_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1
                elif self.data.page_id == 4 and self.data.component_id == 12:   # values_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6
                elif self.data.page_id == 6 and self.data.component_id == 1:    # info_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 6 and self.data.component_id == 2:    # info_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2
                elif self.data.page_id == 6 and self.data.component_id == 7:    # info_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1
                elif self.data.page_id == 7 and self.data.component_id == 1:    # setting_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 7 and self.data.component_id == 2:    # setting_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2
                elif self.data.page_id == 7 and self.data.component_id == 7:    # setting_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1
                elif self.data.page_id == 7 and self.data.component_id == 12:   # states_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6     
                elif self.data.page_id == 9 and self.data.component_id == 7:    # menn_steak, btn_menu
                    await self.client.command('page 10')
                    self.current_page_id = 10
                elif self.data.page_id == 9 and self.data.component_id == 8:    # main_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 9 and self.data.component_id == 18:   # main_steak, btn_wifi
                    await self.client.command('page 14')
                    self.current_page_id = 14     
                elif self.data.page_id == 10 and self.data.component_id == 6:   # menu_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 10 and self.data.component_id == 1:   # menu_steak, btn_home, goto main_steak
                    await self.client.command('page 9')
                    self.current_page_id = 9
                elif self.data.page_id == 10 and self.data.component_id == 2:   # menu_steak, btn_values, goto values_steak
                    await self.client.command('page 12')
                    self.current_page_id = 12
                elif self.data.page_id == 10 and self.data.component_id == 5:   # menu_steak, btn_themes, goto menu_steak or menu_fridge
                    if (self.current_theme == 'steak'):
                        self.current_theme = 'fridge'
                        await self.client.command('page 2')
                        self.current_page_id = 2 
                    else:
                        self.current_theme = 'steak'
                        await self.client.command('page 10')
                        self.current_page_id = 10
                elif self.data.page_id == 10 and self.data.component_id == 3:   # menu_steak, btn_settings, goto setting_steak
                    await self.client.command('page 15')
                    self.current_page_id = 15
                elif self.data.page_id == 10 and self.data.component_id == 4:   # menu_steak, btn_info, goto info_steak
                    await self.init_info_page_values()
                    await self.client.command('page 14')
                    self.current_page_id = 14
                elif self.data.page_id == 10 and self.data.component_id == 7:   # menu_steak, btn_control, goto control_steak
                    await self.client.command('page 19')
                    self.current_page_id = 19 
                    await self.init_page_17_19()
                elif self.data.page_id == 10 and self.data.component_id == 8:   # menu_steak, btn_wifi
                    await self.client.command('page 14')
                    self.current_page_id = 14     
                elif self.data.page_id == 12 and self.data.component_id == 1:   # values_steak, btn_menu
                    await self.client.command('page 10')
                    self.current_page_id = 10                     
                elif self.data.page_id == 12 and self.data.component_id == 10:  # values_steak, btn_home
                    await self.client.command('page 9')
                    self.current_page_id = 9                     
                elif self.data.page_id == 12 and self.data.component_id == 11:  # values_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 12 and self.data.component_id == 12:  # menu_steak, btn_wifi
                    await self.client.command('page 14')
                    self.current_page_id = 14     
                elif self.data.page_id == 14 and self.data.component_id == 1:   # info_steak, btn_menu
                    await self.client.command('page 10')
                    self.current_page_id = 10            
                elif self.data.page_id == 14 and self.data.component_id == 6:   # info_steak, btn_home
                    await self.client.command('page 9')
                    self.current_page_id = 9            
                elif self.data.page_id == 14 and self.data.component_id == 7:   # info_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 15 and self.data.component_id == 7:   # settings_steak, btn_menu
                    await self.client.command('page 10')
                    self.current_page_id = 10
                elif self.data.page_id == 15 and self.data.component_id == 5:   # settings_steak, btn_home
                    await self.client.command('page 9')
                    self.current_page_id = 9            
                elif self.data.page_id == 15 and self.data.component_id == 6:   # settings_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 15 and self.data.component_id == 12:  # settings_steak, btn_wifi
                    await self.client.command('page 14')
                    self.current_page_id = 14                         
                elif self.data.page_id == 17 and self.data.component_id == 3:   # control_fridge, btn_menu
                    await self.client.command('page 2')
                    self.current_page_id = 2
                elif self.data.page_id == 17 and self.data.component_id == 4:   # control_fridge, btn_home
                    await self.client.command('page 1')
                    self.current_page_id = 1   
                elif self.data.page_id == 17 and self.data.component_id == 2:   # control_fridge, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 17 and self.data.component_id == 5:   # control_fridge, btn_piager,  start/stop
                    await self.control_piager_start_stop()
                elif self.data.page_id == 17 and self.data.component_id == 8:   # control_fridge, btn_ok, button save new Temp/Hum. values
                    await self.save_page_17_19_values()
                elif self.data.page_id == 17 and self.data.component_id == 10:  # control_fridge, btn_wifi
                    await self.client.command('page 6')
                    self.current_page_id = 6     
                elif self.data.page_id == 19 and self.data.component_id == 2:   # control_steak, btn_menu
                    await self.client.command('page 10')
                    self.current_page_id = 10
                elif self.data.page_id == 19 and self.data.component_id == 3:   # control_steak, btn_home
                    await self.client.command('page 9')
                    self.current_page_id = 9   
                elif self.data.page_id == 19 and self.data.component_id == 4:   # control_steak, btn_light
                    await self.control_light_status()
                elif self.data.page_id == 19 and self.data.component_id == 8:   # control_steak, btn_piager, pi-ager start/stop
                    await self.control_piager_start_stop()
                elif self.data.page_id == 19 and self.data.component_id == 1:   # control_steak, btn_ok,  save new Temp/Hum. values
                    await self.save_page_17_19_values()
                elif self.data.page_id == 19 and self.data.component_id == 9:   # control_steak, btn_wifi
                    await self.client.command('page 14')
                    self.current_page_id = 14    

                self.button_event.clear()
                cl_fact_logger.get_instance().debug('button pressed processed')
        except Exception as e:
            cl_fact_logger.get_instance().error(_('button_waiter stopped ') + str(e))
            pass    
    
    def get_pi_model(self):
        try:
            process = subprocess.run(['cat', '/proc/device-tree/model'], check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            output = process.stdout
            return output
        except Exception as e:
            return 'unknown'

    def get_wifi_ssid(self):
        try:
            process = subprocess.run(['iwgetid'], check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            output = process.stdout
            if output == '':
                return ''
            else:
                return (output.split('"')[1]).strip()
        except Exception as e:
            return ''

    def get_ip_address(self):
        try:
            process = subprocess.run(['hostname', '-I'], check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            ip_addresses = (process.stdout).rstrip()
            ip_address_list = ip_addresses.split()
            if len(ip_address_list) == 0:
                return ''
            else:
                return ip_address_list[0]
        except Exception as e:
            return ''
        
    async def init_info_page_values(self):
        version = pi_ager_database.get_table_value(pi_ager_names.system_table, pi_ager_names.pi_ager_version_key )
        display_type = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.tft_display_type_key )
        
        display_name = ''
        if display_type == 1:
            display_name = 'NX3224K028'
        elif display_type == 2:
            display_name = 'NX3224F028'
        elif display_type == 3:
            display_name = 'NX3224T028'
        elif display_type == 4:
            display_name = 'NX3224K024'
        elif display_type == 5:
            display_name = 'NX3224F024'
        else:
            display_name = 'NX3224T024'
            
        await self.client.set('values.displ_version.txt', display_name)
        await self.client.set('values.sw_version.txt', version)
        
        model = self.get_pi_model()
#        print('pi model: ' + model)
        await self.client.set('values.pi_model.txt', model)
        
#        wifi_ssid = self.get_wifi_ssid()
#        await self.client.set('txt_wifi_conn.txt', wifi_ssid)
        
#        ip_address = self.get_ip_address()
#        await self.client.set('txt_ip_address.txt', ip_address)
        
        await self.client.set('values.status_light.val', 0)
        
    
    async def init_display_values(self):
        await self.init_info_page_values()

        self.current_page_id = 1
        await self.client.set('sleep', 0)
        await self.client.command('page 1') 
        await self.client.set('thsp', 60)
        
    def db_get_base_values(self):
        status_piager = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key )
        
        temp_ist = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_avg_key)
        humidity_ist = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.humidity_avg_key)
#        dewpoint_ist = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.sensor_dewpoint_key)
        humabs = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.humidity_abs_avg_key)
        temp_soll = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)
        humitidy_soll = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key)
    
        values = dict()
        values['status_piager'] = status_piager
        values['temp_ist'] = temp_ist
        values['humidity_ist'] = humidity_ist
#        values['dewpoint_ist'] = dewpoint_ist
        values['humabs'] = humabs
        values['temp_soll'] = temp_soll
        values['humitidy_soll'] = humitidy_soll
                         
        return values
        
    def db_get_extended_values(self):
        status_piager = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key )
        status_scale1 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_scale1_key )
        status_scale2 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_scale2_key )
        secondsensortype = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.sensorsecondtype_key)  # disabled if 0
        
        temp_meat1 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_meat1_key)
        temp_meat2 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_meat2_key)
        temp_meat3 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_meat3_key)
        temp_meat4 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_meat4_key)
        scale1 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.scale1_key)
        scale2 = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.scale2_key)
        temp_ext = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.second_sensor_temperature_key)
        humid_ext = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.second_sensor_humidity_key)
        dewp_ext = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.second_sensor_dewpoint_key)
        humabs_ext = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.second_sensor_humidity_abs_key)
        
        values = dict()
        values['status_piager'] = status_piager
        values['status_scale1'] = status_scale1
        values['status_scale2'] = status_scale2
        values['status_secondsensor'] = secondsensortype
        values['temp_meat1'] = temp_meat1
        values['temp_meat2'] = temp_meat2        
        values['temp_meat3'] = temp_meat3        
        values['temp_meat4'] = temp_meat4        
        values['scale1'] = scale1        
        values['scale2'] = scale2
        values['temp_ext'] = temp_ext
        values['humid_ext'] = humid_ext        
        values['dewp_ext'] = dewp_ext        
        values['humabs_ext'] = humabs_ext
        
        return values
    
    def db_get_states(self):
        values = dict()
        values['circulating_air'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_circulating_air_key)
        values['compressor'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_cooling_compressor_key)
        values['exhaust_air'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_exhaust_air_key)
        values['heater'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_heater_key)
        values['light'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_light_key)
        values['uv'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_uv_key)
        values['humidifier'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_humidifier_key)
        values['dehumidifier'] = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_dehumidifier_key)
    
        return values
        
    async def update_states(self):
        values = self.db_get_states()
        
        if values['circulating_air'] == 0:
            await self.client.set('led_circulate.pic', 10) 
        else:
            await self.client.set('led_circulate.pic', 47) 

        if values['compressor'] == 0:
            await self.client.set('led_compressor.pic', 10) 
        else:
            await self.client.set('led_compressor.pic', 47) 

        if values['exhaust_air'] == 0:
            await self.client.set('led_exhaust.pic', 10) 
        else:
            await self.client.set('led_exhaust.pic', 47) 

        if values['heater'] == 0:
            await self.client.set('led_heater.pic', 10) 
        else:
            await self.client.set('led_heater.pic', 47) 
            
        if values['light'] == 0:
            await self.client.set('led_light.pic', 10) 
        else:
            await self.client.set('led_light.pic', 47) 
            
        if values['uv'] == 0:
            await self.client.set('led_uv.pic', 10) 
        else:
            await self.client.set('led_uv.pic', 47) 
            
        if values['humidifier'] == 0:
            await self.client.set('led_humid.pic', 10) 
        else:
            await self.client.set('led_humid.pic', 47) 
            
        if values['dehumidifier'] == 0:
            await self.client.set('led_dehumid.pic', 10) 
        else:
            await self.client.set('led_dehumid.pic', 47)  
    
    async def update_base_values(self):
        values = self.db_get_base_values()
        cl_fact_logger.get_instance().debug('Update_base_values')
        await self.client.set('txt_temp_set.txt', "%.1f" % (values['temp_soll']))
        await self.client.set('txt_humid_set.txt', "%.1f" % (values['humitidy_soll']))        
        if values['status_piager'] == 0:
            await self.client.set('txt_temp.txt', '--.-')
            await self.client.set('txt_humid.txt', '--.-')
            await self.client.set('txt_humabs.txt', '--.-')
        else:
            await self.client.set('txt_temp.txt', "%.1f" % (values['temp_ist']))
            await self.client.set('txt_humid.txt', "%.1f" % (values['humidity_ist']))        
            await self.client.set('txt_humabs.txt', "%.1f" % (values['humabs']))      
    
    async def update_info_values(self):
        wifi_ssid = self.get_wifi_ssid()
        await self.client.set('txt_wifi_conn.txt', wifi_ssid)
        
        ip_address = self.get_ip_address()
        await self.client.set('txt_ip_address.txt', ip_address)
            
    async def update_extended_values(self):
        values = self.db_get_extended_values()
        if values['status_piager'] == 0:
            await self.client.set('txt_temp_ext.txt', '--.-') 
            await self.client.set('txt_humid_ext.txt', '--.-')
            await self.client.set('txt_humabs_ext.txt', '--.-')
            await self.client.set('txt_temp_meat1.txt', '--.-')
            await self.client.set('txt_temp_meat2.txt', '--.-')
            await self.client.set('txt_temp_meat3.txt', '--.-')
        
        else:
            if values['status_secondsensor'] != 0:
                if values['temp_ext'] == None:
                    await self.client.set('txt_temp_ext.txt', '--.-')
                else:
                    await self.client.set('txt_temp_ext.txt', "%.1f" % (values['temp_ext']))
                if values['humid_ext'] == None:
                    await self.client.set('txt_humid_ext.txt', '--.-')
                else:
                    await self.client.set('txt_humid_ext.txt',"%.1f" % (values['humid_ext']))
                if values['humabs_ext'] == None:
                    await self.client.set('txt_humabs_ext.txt', '--.-')
                else:
                    await self.client.set('txt_humabs_ext.txt', "%.1f" % (values['humabs_ext']))
            else:
                await self.client.set('txt_temp_ext.txt', '--.-') 
                await self.client.set('txt_humid_ext.txt', '--.-')
                await self.client.set('txt_humabs_ext.txt', '--.-')    
                
            if values['temp_meat1'] == None:
                await self.client.set('txt_temp_meat1.txt', '--.-')
            else:
                await self.client.set('txt_temp_meat1.txt', "%.1f" % (values['temp_meat1']))
                
            if values['temp_meat2'] == None:
                await self.client.set('txt_temp_meat2.txt', '--.-')
            else:
                await self.client.set('txt_temp_meat2.txt', "%.1f" % (values['temp_meat2']))
                
            if values['temp_meat3'] == None:
                await self.client.set('txt_temp_meat3.txt', '--.-')
            else:
                await self.client.set('txt_temp_meat3.txt', "%.1f" % (values['temp_meat3']))

        if values['status_scale1'] == 0:
            await self.client.set('txt_scale1.txt', '--.-')
        else:
            await self.client.set('txt_scale1.txt', "%.0f" % (values['scale1']))

        if values['status_scale2'] == 0:
            await self.client.set('txt_scale2.txt', '--.-')
        else:
            await self.client.set('txt_scale2.txt', "%.0f" % (values['scale2'])) 

    async def update_page9_values(self):
        status_piager = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key )
        secondsensortype = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.sensorsecondtype_key)  # disabled if 0
        
        temp_ist = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.temperature_avg_key)
        humidity_ist = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.humidity_avg_key)

        temp_soll = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_temperature_key)
        humitidy_soll = pi_ager_database.get_table_value(pi_ager_names.config_settings_table, pi_ager_names.setpoint_humidity_key)

        humabs_ext = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.second_sensor_humidity_abs_key)
        humabs = pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.humidity_abs_avg_key)
        
        await self.client.set('txt_temp_set.txt', "%.1f" % (temp_soll))
        await self.client.set('txt_humid_set.txt', "%.1f" % (humitidy_soll))
        
        if status_piager == 0:
            await self.client.set('txt_temp.txt', '--.-')
            await self.client.set('txt_humid.txt', '--.-')
            await self.client.set('txt_humabs_ext.txt', '--.-') 
            await self.client.set('txt_humabs.txt', '--.-')
        else:
            await self.client.set('txt_temp.txt', "%.1f" % (temp_ist))
            await self.client.set('txt_humid.txt', "%.1f" % (humidity_ist))
            await self.client.set('txt_humabs.txt', "%.1f" % (humabs))
            if secondsensortype != 0:
                # await self.client.set('txt_dewp.txt', "%.1f" % (dewpoint))
                if humabs_ext == None:
                    await self.client.set('txt_humabs_ext.txt', '--.-')
                else:
                    await self.client.set('txt_humabs_ext.txt',"%.1f" % (humabs_ext))
            else:
                # await self.client.set('txt_dewp.txt', '--.-') 
                await self.client.set('txt_humabs_ext.txt', '--.-')
        
    async def update_page_17_19_values(self):
        status_piager = int(pi_ager_database.get_table_value(pi_ager_names.current_values_table, pi_ager_names.status_pi_ager_key ))

        await self.client.set('btn_piager.val', status_piager)

    async def process_page1(self):
        await self.update_base_values()

    async def process_page3(self):
        await self.update_states()
            
    async def process_page4(self):
        await self.update_extended_values()
        
    async def process_page_6_14(self):
        await self.update_info_values()
            
    async def process_page9(self):
        await self.update_states()
        # await self.update_base_values()
        await self.update_page9_values()
        
    async def process_page12(self):
        await self.update_extended_values()
        
    async def process_page_17_19(self):
        await self.update_page_17_19_values()
    
    async def process_wifi_btn(self):
        len_wifi_ssid = len(self.get_wifi_ssid())
        len_ip_address = len(self.get_ip_address())
        # cl_fact_logger.get_instance().info('len(wifi_ssid) :' + str(len_wifi_ssid) + ' len(ip_address) :' + str(len_ip_address))
        
        if (len_wifi_ssid == 0 and len_ip_address == 0):      # no WLAN
            await self.client.set('btn_wifi.pic', 55)
            await self.client.set('btn_wifi.pic2', 55)
        elif (len_wifi_ssid != 0 and len_ip_address != 0):    # client mode, standard
            await self.client.set('btn_wifi.pic', 44)
            await self.client.set('btn_wifi.pic2', 44)           
        elif (len_wifi_ssid == 0 and len_ip_address != 0 ):   # AP mode
            await self.client.set('btn_wifi.pic', 54)
            await self.client.set('btn_wifi.pic2', 54)           

        
    async def run_client(self):
        self.button_event = asyncio.Event()
        self.wakeup_event = asyncio.Event()
        self.stop_event = asyncio.Event()
        self.reconnect_event = asyncio.Event()
        # self.waiter_task = asyncio.create_task(self.button_waiter(self.button_event))
        # self.waiter_task = self.loop.create_task(self.button_waiter(self.button_event))   
        
        self.client = Nextion('/dev/serial0', 9600, self.nextion_event_handler, self.loop)
        cl_fact_logger.get_instance().info(_('Client instance generated'))
        try:
            await self.client.connect()
#            cl_fact_logger.get_instance().info('client connected')
            cl_fact_logger.get_instance().info(_('Nextion client connected'))
            self.waiter_task = self.loop.create_task(self.button_waiter(self.button_event))
            self.wakeup_task = self.loop.create_task(self.wakeup_waiter(self.wakeup_event))            
        except Exception as e:
            cl_fact_logger.get_instance().error('run_client exception1: ' + str(e))
            cl_fact_logger.get_instance().error(_('Could not connect to Nextion client. Possible HMI display not connected'))
            while not self.stop_event.is_set():
                await asyncio.sleep(1)
            return                                                                                                              

        cl_fact_logger.get_instance().debug('sleep:' + str(await self.client.get('sleep')))
        
        # init internal display values
        await self.init_display_values()

        while not self.stop_event.is_set():
            try:
                # await self.update_light_val()   # update status in nextion values, needed when display was turned off caused by light timeout
                if self.current_page_id == 1:
                    await self.process_page1()
                elif self.current_page_id == 3:
                    await self.process_page3()
                elif self.current_page_id == 4:
                    await self.process_page4()
                elif self.current_page_id == 5:
                    await self.show_offline()
                elif self.current_page_id == 6:
                    await self.process_page_6_14()
                elif self.current_page_id == 9:
                    await self.process_page9() 
                elif self.current_page_id == 12:
                    await self.process_page12()
                elif self.current_page_id == 14:
                    await self.process_page_6_14()
                elif self.current_page_id == 17:
                    await self.process_page_17_19()
                elif self.current_page_id == 19:
                    await self.process_page_17_19()
                elif self.current_page_id == 13:
                    await self.show_offline()    
            
                if not(self.current_page_id == 0 or self.current_page_id  == 5 or self.current_page_id  == 8 or self.current_page_id == 13):
                    await self.process_wifi_btn()
                    
            except Exception as e:
                cl_fact_logger.get_instance().debug('run_client exception2: ' + str(e))

            if self.reconnect_event.is_set():
                await self.client.reconnect()
                self.reconnect_event.clear()
                
            await asyncio.sleep(3)

        cl_fact_logger.get_instance().info(_('Nextion client run-loop finished'))
        
    def inner_ctrl_c_signal_handler(self, sig, frame):
        self.stop_event.set()
        # signal.signal(signal.SIGINT, self.original_sigint_handler)
        
    def init_gpio(self):
        gpio.setwarnings(False)
        gpio.setmode(gpio.BCM)
        gpio.setup(pi_ager_gpio_config.gpio_light, gpio.OUT)   
        
    def run(self):
#        logging.basicConfig(
#            format='%(asctime)s - %(module)s - %(levelname)s - %(message)s',
#            level=logging.DEBUG,
#            handlers=[
#                logging.StreamHandler()
#            ])
        
        self.init_gpio()
    
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        asyncio.ensure_future(self.run_client())
    
        try:
            self.loop.run_forever()
        
        # except KeyboardInterrupt:
        #    print('ctrl+C pressed')
        # tasks = [task for task in asyncio.all_tasks(self.loop) if not task.done()]
        # for task in tasks:
        #     task.cancel()
            cl_fact_logger.get_instance().debug('Nextion run_forever stopped')
            tasks = asyncio.all_tasks(self.loop)
            count = len(tasks)
            cl_fact_logger.get_instance().debug('Elements in tasks list : ' + str(count))                                                                        
            for t in [t for t in tasks if not (t.done() or t.cancelled())]:
                self.loop.run_until_complete(t)

        # self.loop.run_until_complete(asyncio.gather(*tasks, loop=self.loop))
        # for task in tasks:
        #     if not task.cancelled() and task.exception() is not None: 
        #         self.loop.call_exception_handler({
        #         'message': 'Unhandled exception during Client.run shutdown.',
        #         'exception': task.exception(),
        #         'task': task
        #         })
        except Exception as e:
            cl_fact_logger.get_instance().info('Nextion thread in exception ' + str(e))
            
        finally:
            #cl_fact_logger.get_instance().info('after finally')
            cl_fact_logger.get_instance().info(_('Nextion client stopped'))
            self.loop.close()
    
    async def show_offline(self):
        if self.client != None:
            await self.client.set('sleep', 0)
            if self.current_theme == 'fridge':
                await self.client.command('page 5')
            else:
                await self.client.command('page 13')
            await self.client.set('thsp', 0)
            self.current_page_id = None
            
    def prep_show_offline(self):
        if self.current_theme == 'fridge':
            self.current_page_id = 5
        else:    
            self.current_page_id = 13
        time.sleep(4)
    
    def reset_page_after_powergood(self):
        if self.client != None:
            self.loop.call_soon_threadsafe(self.reconnect_event.set)
            time.sleep(4)
            cl_fact_logger.get_instance().info('Nextion client after powergood. Page 1 now active page')
            if self.data == None:   # assume current page = 1, cause no touch event happened
#                print('simulate touch event with page_id = 0, component_id = 1 and touch_event = 1 to enter main_fridge (page 1)')
                Touch = namedtuple("Touch", "page_id component_id touch_event")
                self.data = Touch(0, 1, 1)
#                print('set Display page 1 active')
            else:
#                print('To force showing page 1, simulate button id = -1 on current page %d' % (self.current_page_id))
                Touch = namedtuple("Touch", "page_id component_id touch_event")
                # self.data = Touch(self.current_page_id, -1, 1)            
                self.data = Touch(1, -1, 1)
                
            self.loop.call_soon_threadsafe(self.button_event.set)
        
    def stop_loop(self):
        cl_fact_logger.get_instance().debug('in stop_loop')
        tasks = asyncio.all_tasks(self.loop)
        count = len(tasks)
        cl_fact_logger.get_instance().debug('Elements in task list : ' + str(count))        
        for t in tasks:
            name = getattr(t, 'name', f'Task-{id(t)}')
            cl_fact_logger.get_instance().debug('Task name : ' + name)    
            t.cancel()
        self.loop.call_soon_threadsafe(self.loop.stop)
        cl_fact_logger.get_instance().debug('after self.loop.stop')
# --- Ende pi_ager_cl_nextion.py ---------------------------------------------------------------
