# SPDX-License-Identifier: GPL-3.0-only
"""The serial port, tried on a pseudo terminal (the display's UART on the Pi)."""

import asyncio
import errno
import os
import termios
from collections.abc import Iterator
from pathlib import Path

import pytest

from reifeos.hardware.serial import BAUDRATES, SerialPort, configure, speed


class Pty:
    """A pseudo terminal: ``path`` is the port, ``master`` the device at the other end."""

    def __init__(self) -> None:
        self.master, self.slave = os.openpty()
        self.path = os.ttyname(self.slave)
        os.set_blocking(self.master, False)

    def close(self) -> None:
        for fd in (self.master, self.slave):
            if fd >= 0:
                os.close(fd)
        self.master = self.slave = -1

    def close_master(self) -> None:
        os.close(self.master)
        self.master = -1

    async def read(self, size: int) -> bytes:
        """Exactly ``size`` bytes from the other end."""
        data = b""
        while len(data) < size:
            try:
                data += os.read(self.master, size - len(data))
            except BlockingIOError:
                await asyncio.sleep(0.001)
        return data


@pytest.fixture
def pty() -> Iterator[Pty]:
    terminal = Pty()
    yield terminal
    terminal.close()


class Received:
    def __init__(self) -> None:
        self.data = b""
        self.changed = asyncio.Event()

    def __call__(self, data: bytes) -> None:
        self.data += data
        self.changed.set()

    async def until(self, size: int) -> bytes:
        async with asyncio.timeout(5):
            while len(self.data) < size:
                self.changed.clear()
                await self.changed.wait()
        return self.data


def test_speeds_of_the_nextion() -> None:
    assert speed(9600) == termios.B9600
    assert speed(115200) == termios.B115200
    assert 9600 in BAUDRATES
    with pytest.raises(ValueError, match="1200"):
        speed(1200)


def test_configure_makes_the_port_raw(pty: Pty) -> None:
    configure(pty.slave, 19200)
    iflag, oflag, cflag, lflag, ispeed, ospeed, cc = termios.tcgetattr(pty.slave)
    assert (ispeed, ospeed) == (termios.B19200, termios.B19200)
    assert not lflag & (termios.ICANON | termios.ECHO | termios.ISIG)
    assert not iflag & (termios.IXON | termios.ICRNL)
    assert not oflag & termios.OPOST
    assert cflag & termios.CSIZE == termios.CS8
    assert not cflag & (termios.PARENB | termios.CSTOPB)
    assert (cc[termios.VMIN], cc[termios.VTIME]) == (0, 0)


async def test_reads_and_writes(pty: Pty) -> None:
    received = Received()
    port = SerialPort.open(pty.path, 9600, received)
    try:
        reply = b"comok 1,30601-0,NX3224T024_011R\xff\xff\xff"
        os.write(pty.master, reply)
        assert await received.until(len(reply)) == reply
        port.write(b"get sleep\xff\xff\xff")
        assert await pty.read(12) == b"get sleep\xff\xff\xff"
        port.write(b"")  # nothing to send
    finally:
        port.close()
    assert port.closed


async def test_bytes_come_through_unchanged(pty: Pty) -> None:
    """Raw mode: no line endings changed, no flow control bytes eaten."""
    every_byte = bytes(range(256))
    received = Received()
    port = SerialPort.open(pty.path, 9600, received)
    try:
        port.write(every_byte)
        assert await pty.read(256) == every_byte
        os.write(pty.master, every_byte)
        assert await received.until(256) == every_byte
    finally:
        port.close()


async def test_what_the_driver_cannot_take_waits(pty: Pty) -> None:
    received = Received()
    port = SerialPort.open(pty.path, 9600, received)
    data = bytes(range(256)) * 4096  # 1 MiB, far more than the driver takes at once
    try:
        port.write(data[:1000])
        port.write(data[1000:])  # behind the first part, in order
        assert await pty.read(len(data)) == data
    finally:
        port.close()


async def test_write_after_close_does_nothing(pty: Pty) -> None:
    port = SerialPort.open(pty.path, 9600, Received())
    port.close()
    port.close()
    port.write(b"page 1\xff\xff\xff")
    with pytest.raises(BlockingIOError):
        os.read(pty.master, 100)


async def test_a_lost_port_is_closed(pty: Pty, caplog: pytest.LogCaptureFixture) -> None:
    port = SerialPort.open(pty.path, 9600, Received())
    os.close(pty.slave)  # only the port keeps the terminal now
    pty.slave = -1
    pty.close_master()  # the other end hangs up
    async with asyncio.timeout(5):
        while not port.closed:  # noqa: ASYNC110 - state of the code under test
            await asyncio.sleep(0.01)
    assert f"Serial port {pty.path} lost" in caplog.text


@pytest.mark.skipif(os.geteuid() == 0, reason="TIOCEXCL does not stop root")
async def test_only_one_program_at_a_time(pty: Pty) -> None:
    port = SerialPort.open(pty.path, 9600, Received())
    try:
        with pytest.raises(OSError, match="busy") as error:
            SerialPort.open(pty.path, 9600, Received())
        assert error.value.errno == errno.EBUSY
    finally:
        port.close()
    SerialPort.open(pty.path, 9600, Received()).close()  # free again


async def test_missing_port(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        SerialPort.open(str(tmp_path / "ttyAMA0"), 9600, Received())


async def test_unknown_speed_fails_before_the_port_is_opened(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="1200"):
        SerialPort.open(str(tmp_path / "ttyAMA0"), 1200, Received())


def test_no_serial_port_is_closed_again(tmp_path: Path) -> None:
    """A plain file is no terminal: setting it up fails and the file is closed."""
    path = tmp_path / "not-a-port"
    path.write_bytes(b"")
    before = len(list(Path("/dev/fd").iterdir()))
    with pytest.raises(OSError, match="ioctl"):
        SerialPort.open(str(path), 9600, Received())
    assert len(list(Path("/dev/fd").iterdir())) == before
