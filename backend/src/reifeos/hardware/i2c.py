# SPDX-License-Identifier: GPL-3.0-only
"""Plain I2C access through the kernel's i2c-dev interface (``/dev/i2c-N``).

Pi-Ager uses the package smbus2 for this. The sensors here only need "write a few bytes"
and "read a few bytes", which is one ``ioctl`` to pick the address plus ``write`` and
``read`` on the device file, so ReifeOS does it without an extra package.

Everything here blocks and is meant to run in a worker thread. Errors are raised as
:class:`OSError` and turned into readable messages by :func:`describe_error`.
"""

import errno
import fcntl
import os
import threading
from pathlib import Path
from typing import Final, Protocol

I2C_SLAVE: Final = 0x0703
"""ioctl from ``linux/i2c-dev.h``: address of the device for the following read/write."""

# not every platform's errno module knows EREMOTEIO (Linux: 121), e.g. macOS
_EREMOTEIO: Final = getattr(errno, "EREMOTEIO", 121)
_NO_ANSWER: Final = frozenset({_EREMOTEIO, errno.ENXIO, errno.EIO})


class I2CTransport(Protocol):
    """A device at a fixed address (implemented by :class:`I2CDevice` and by test fakes)."""

    def write(self, data: bytes) -> None: ...

    def read(self, length: int) -> bytes: ...

    def close(self) -> None:
        """Release the device; the next ``write`` or ``read`` opens it again."""
        ...


class I2CBus:
    """One I2C bus. Its lock keeps the transfers of several sensors on it apart."""

    def __init__(self, number: int, dev_dir: Path = Path("/dev")) -> None:
        self.number = number
        self.path = dev_dir / f"i2c-{number}"
        self.lock = threading.Lock()

    def device(self, address: int) -> "I2CDevice":
        return I2CDevice(self, address)


class I2CDevice:
    """A device on an :class:`I2CBus`. The device file is opened on first use."""

    def __init__(self, bus: I2CBus, address: int) -> None:
        self.bus = bus
        self.address = address
        self._fd: int | None = None

    def _open(self) -> int:
        if self._fd is None:
            fd = os.open(self.bus.path, os.O_RDWR | os.O_CLOEXEC)
            try:
                fcntl.ioctl(fd, I2C_SLAVE, self.address)
            except BaseException:
                os.close(fd)
                raise
            self._fd = fd
        return self._fd

    def write(self, data: bytes) -> None:
        if os.write(self._open(), data) != len(data):
            raise OSError(errno.EIO, "unvollständig geschrieben")

    def read(self, length: int) -> bytes:
        data = os.read(self._open(), length)
        if len(data) != length:
            raise OSError(errno.EIO, f"{len(data)} statt {length} Bytes gelesen")
        return data

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)


def describe_error(exc: OSError, *, name: str, bus: int, address: int) -> str:
    """A message for the event log that says what to check."""
    path = f"/dev/i2c-{bus}"
    where = f"{name} an {address:#04x} (I2C-Bus {bus})"
    if exc.errno == errno.ENOENT:
        return (
            f"I2C-Bus {bus} fehlt ({path}). Steht in /boot/firmware/config.txt die Zeile "
            f"dtoverlay=i2c-gpio,bus={bus},i2c_gpio_sda=17,i2c_gpio_scl=27?"
        )
    if exc.errno in (errno.EACCES, errno.EPERM):
        return f"Kein Zugriff auf {path}. Der Benutzer muss in der Gruppe i2c sein."
    if exc.errno == errno.EBUSY:
        return f"{where}: Die Adresse ist von einem Kerneltreiber belegt."
    if exc.errno in _NO_ANSWER:
        return f"{where} antwortet nicht. Kabel und Adresse prüfen."
    if exc.errno == errno.ETIMEDOUT:
        return f"{where}: Zeitüberschreitung auf dem I2C-Bus."
    return f"{where}: {exc.strerror or exc}"
