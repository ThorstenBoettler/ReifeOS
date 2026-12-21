# SPDX-License-Identifier: GPL-3.0-only
"""A serial port for asyncio, without pyserial (the display, step 2.10).

Pi-Ager talks to its display with pyserial-asyncio. ReifeOS only needs to open a port
at a given speed, write a few bytes and hear what comes back, so it sets the port up
with termios (raw, 8 data bits, no parity, one stop bit, no flow control) and lets the
event loop watch it (``add_reader``). Like an asyncio transport, :meth:`SerialPort.write`
never blocks: what the driver cannot take at once waits in a buffer.

On the Pi the display hangs on the UART (``/dev/serial0``, GPIO 14 and 15). The service
user needs the group ``dialout`` for it, which ``install.sh`` gives it. The port is
opened for this program alone (``TIOCEXCL``): ``reifeos display`` gets "busy" while the
service talks to the display, instead of both taking each other's answers.
"""

import asyncio
import contextlib
import fcntl
import logging
import os
import termios
from collections.abc import Callable
from typing import Final, Protocol

logger = logging.getLogger(__name__)

BAUDRATES: Final = (2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400)
"""The speeds a Nextion display knows (Pi-Ager ``pi_ager_nextion/constants.py``)."""
READ_SIZE: Final = 4096


class Port(Protocol):
    """An open serial port; what arrives goes to the callback given when opening it."""

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


type PortOpener = Callable[[str, int, Callable[[bytes], None]], Port]
"""Opens ``path`` at ``baudrate`` and hands every received chunk to the callback."""


def speed(baudrate: int) -> int:
    """The termios constant for ``baudrate``."""
    value = getattr(termios, f"B{baudrate}", None)
    if baudrate not in BAUDRATES or not isinstance(value, int):
        raise ValueError(f"Baudrate {baudrate} wird nicht unterstützt")
    return value


def configure(fd: int, baudrate: int) -> None:
    """Raw mode, 8N1, no flow control, ``baudrate`` in both directions."""
    iflag, oflag, cflag, lflag, _, _, cc = termios.tcgetattr(fd)
    iflag &= ~(
        termios.IGNBRK
        | termios.BRKINT
        | termios.PARMRK
        | termios.ISTRIP
        | termios.INLCR
        | termios.IGNCR
        | termios.ICRNL
        | termios.IXON
        | termios.IXOFF
        | termios.IXANY
    )
    oflag &= ~termios.OPOST
    lflag &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
    cflag &= ~(termios.CSIZE | termios.PARENB | termios.CSTOPB | getattr(termios, "CRTSCTS", 0))
    cflag |= termios.CS8 | termios.CREAD | termios.CLOCAL
    cc[termios.VMIN] = 0
    cc[termios.VTIME] = 0
    rate = speed(baudrate)
    termios.tcsetattr(fd, termios.TCSANOW, [iflag, oflag, cflag, lflag, rate, rate, cc])
    termios.tcflush(fd, termios.TCIOFLUSH)


class SerialPort:
    """A serial port watched by the running event loop."""

    def __init__(self, fd: int, path: str, on_data: Callable[[bytes], None]) -> None:
        self.path = path
        self._fd: int | None = fd
        self._on_data = on_data
        self._loop = asyncio.get_running_loop()
        self._pending = b""
        """What the driver did not take yet."""
        self._loop.add_reader(fd, self._readable)

    @classmethod
    def open(cls, path: str, baudrate: int, on_data: Callable[[bytes], None]) -> "SerialPort":
        """Open ``path`` at ``baudrate``; raises ``OSError`` (``ENOENT`` if it is missing)."""
        speed(baudrate)  # an unknown speed fails before the port is touched
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, termios.TIOCEXCL)  # a second program gets EBUSY
            configure(fd, baudrate)
            return cls(fd, path, on_data)
        except BaseException:
            os.close(fd)
            raise

    @property
    def closed(self) -> bool:
        return self._fd is None

    def write(self, data: bytes) -> None:
        """Send ``data``; what does not fit into the driver now follows later."""
        if self._fd is None or not data:
            return
        if self._pending:
            self._pending += data
            return
        self._pending = data
        self._flush()

    def close(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        self._loop.remove_reader(fd)
        self._loop.remove_writer(fd)
        self._pending = b""
        with contextlib.suppress(OSError):  # the flag stays on the port while others hold it
            fcntl.ioctl(fd, termios.TIOCNXCL)
        os.close(fd)

    def _readable(self) -> None:
        if self._fd is None:
            return
        try:
            data = os.read(self._fd, READ_SIZE)
        except BlockingIOError:
            return
        except OSError as exc:
            self._lost(exc)
            return
        if not data:
            self._lost(None)
            return
        self._on_data(data)

    def _flush(self) -> None:
        if self._fd is None:
            return
        try:
            written = os.write(self._fd, self._pending)
        except BlockingIOError:
            written = 0
        except OSError as exc:
            self._lost(exc)
            return
        self._pending = self._pending[written:]
        if self._pending:
            self._loop.add_writer(self._fd, self._flush)
        else:
            self._loop.remove_writer(self._fd)

    def _lost(self, exc: OSError | None) -> None:
        """The port went away (unplugged USB adapter, hang-up): stop watching it."""
        logger.error("Serial port %s lost: %s", self.path, exc or "closed")
        with contextlib.suppress(OSError):
            self.close()
