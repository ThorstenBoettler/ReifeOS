# SPDX-License-Identifier: GPL-3.0-only
"""Plain SPI access through the kernel's spidev interface (``/dev/spidevB.C``).

Pi-Ager uses the package spidev for this. The MCP3204 of the meat probes only needs one
full-duplex transfer of three bytes per conversion, which is a single ``ioctl``
(``SPI_IOC_MESSAGE``), so ReifeOS does it without an extra package, as with I2C.

Everything here blocks and is meant to run in a worker thread. Errors are raised as
:class:`OSError` and turned into readable messages by :func:`describe_error`.
"""

import ctypes
import errno
import fcntl
import os
import struct
from pathlib import Path
from typing import Final, Protocol

# ioctls from linux/spi/spidev.h: _IOW('k', nr, size)
SPI_IOC_MESSAGE_1: Final = 0x40206B00
"""One ``struct spi_ioc_transfer`` (32 bytes)."""
SPI_IOC_WR_MODE: Final = 0x40016B01
SPI_IOC_WR_MAX_SPEED_HZ: Final = 0x40046B04
_TRANSFER: Final = struct.Struct("=QQIIHBBBBBB")
"""tx_buf, rx_buf, len, speed_hz, delay_usecs, bits_per_word, cs_change, tx_nbits,
rx_nbits, word_delay_usecs, pad."""


class SpiTransport(Protocol):
    """A device on an SPI bus (implemented by :class:`SpiDevice` and by test fakes)."""

    def transfer(self, data: bytes) -> bytes:
        """Send ``data`` and return what came back at the same time, byte for byte."""
        ...

    def close(self) -> None:
        """Release the device; the next transfer opens it again."""
        ...


class SpiDevice:
    """``/dev/spidev<bus>.<chip_select>``, opened on first use, in SPI mode 0."""

    def __init__(
        self,
        bus: int,
        chip_select: int = 0,
        *,
        speed_hz: int = 100_000,
        dev_dir: Path = Path("/dev"),
    ) -> None:
        self.bus = bus
        self.chip_select = chip_select
        self.speed_hz = speed_hz
        self.path = dev_dir / f"spidev{bus}.{chip_select}"
        self._fd: int | None = None

    def _open(self) -> int:
        if self._fd is None:
            fd = os.open(self.path, os.O_RDWR | os.O_CLOEXEC)
            try:
                fcntl.ioctl(fd, SPI_IOC_WR_MODE, struct.pack("=B", 0))
                fcntl.ioctl(fd, SPI_IOC_WR_MAX_SPEED_HZ, struct.pack("=I", self.speed_hz))
            except BaseException:
                os.close(fd)
                raise
            self._fd = fd
        return self._fd

    def transfer(self, data: bytes) -> bytes:
        tx = ctypes.create_string_buffer(bytes(data), len(data))
        rx = ctypes.create_string_buffer(len(data))
        message = _TRANSFER.pack(
            ctypes.addressof(tx),
            ctypes.addressof(rx),
            len(data),
            self.speed_hz,
            0,
            8,
            0,
            0,
            0,
            0,
            0,
        )
        fcntl.ioctl(self._open(), SPI_IOC_MESSAGE_1, message)
        return rx.raw

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)


def describe_error(exc: OSError, *, path: Path, bus: int) -> str:
    """A message for the event log that says what to check."""
    if exc.errno == errno.ENOENT:
        return (
            f"SPI-Bus {bus} fehlt ({path}). Steht in /boot/firmware/config.txt die Zeile "
            "dtoverlay=spi1-1cs,cs0_pin=16?"
        )
    if exc.errno in (errno.EACCES, errno.EPERM):
        return f"Kein Zugriff auf {path}. Der Benutzer muss in der Gruppe spi sein."
    return f"{path}: {exc.strerror or exc}"
