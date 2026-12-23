# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien var/www/modules/nextion_upload_firmware.php und opt/pi-ager/piager_upload_firmware.py.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""New firmware for the Nextion display, sent from the browser (step 3.5).

In Pi-Ager the admin page takes a ``.zip`` with ``pi-ager.tft`` (at most 6000 kB),
unpacks it into a folder per display model and starts ``piager_upload_firmware.py``
through sudo; the progress goes into the database table ``nextion``. In ReifeOS the
service itself owns the serial port (group ``dialout``), so no root and no helper are
needed:

* :meth:`DisplayFirmware.take` takes Pi-Ager's firmware for the model the display reports;
  ReifeOS brings it along (:mod:`reifeos.piager_files`), so nobody has to pick a file.
* :meth:`DisplayFirmware.receive` takes a file of one's own instead. It stores the
  uploaded file in the data folder while it arrives (nothing of it stays in memory). A
  ``.tft`` file is taken as it is, a ``.zip`` must hold exactly one ``.tft`` (Pi-Ager's
  ``pi-ager.zip`` does), at most :data:`MAX_BYTES` either way.
* :meth:`DisplayFirmware.start` sends it in the background
  (:meth:`reifeos.display.NextionDisplay.upload_firmware`); :attr:`DisplayFirmware.sent`
  shows how far it got, the result is the event ``display_firmware_finished`` or
  ``display_firmware_failed`` and stays in :attr:`DisplayFirmware.last`.

With the look "reifeos" Pi-Ager's file first gets ReifeOS' own look
(:mod:`reifeos.display_firmware`), on the Pi, before it goes to the display. So nobody
needs the Nextion Editor.

Unlike Pi-Ager an uploaded file need not have a certain name and is not kept on the Pi
afterwards. Whether it fits the display stays the person's choice, as in Pi-Ager: the
``.tft`` does not say for which model it is built.
"""

import asyncio
import logging
import time
import zipfile
from collections.abc import AsyncIterable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, BinaryIO, Final, Literal, Protocol, runtime_checkable

from reifeos import piager_files
from reifeos.backup import megabytes
from reifeos.core.events import EventLog
from reifeos.display_firmware import Look, NotConvertibleError, convert
from reifeos.hardware.nextion import DisplayInfo, NextionError

logger = logging.getLogger(__name__)

MAX_BYTES: Final = 16 * 1024 * 1024
"""Pi-Ager's firmware files have up to 5 MB; 16 MB leaves room without filling the card."""
UPLOAD_NAME: Final = ".display-firmware.upload"
"""What arrives from the browser or comes with ReifeOS, in the data folder."""
FIRMWARE_NAME: Final = ".display-firmware.tft"
"""The firmware ready to go to the display."""
ORIGINAL_NAME: Final = ".display-firmware.original"
"""Pi-Ager's firmware before it gets ReifeOS' look."""
ZIP_MAGIC: Final = b"PK\x03\x04"
COPY_CHUNK: Final = 64 * 1024
STARTED_KIND: Final = "display_firmware_started"
FINISHED_KIND: Final = "display_firmware_finished"
FAILED_KIND: Final = "display_firmware_failed"

type NewLook = Literal["reifeos", "original"]
"""ReifeOS' look put into Pi-Ager's firmware, or the file just as it is."""


class FirmwareError(Exception):
    """The firmware cannot be taken or sent now (the text is for people)."""


class FirmwareTooLargeError(FirmwareError):
    pass


@runtime_checkable
class FirmwareTarget(Protocol):
    """A display that can take new firmware (:class:`reifeos.display.NextionDisplay`)."""

    @property
    def connected(self) -> bool: ...

    @property
    def info(self) -> DisplayInfo | None: ...

    @property
    def look(self) -> Look | None:
        """Whose firmware the display has now."""
        ...

    async def upload_firmware(
        self, file: BinaryIO, size: int, progress: Callable[[int], None]
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class FirmwareResult:
    at: int
    """When it ended, unix seconds."""
    ok: bool
    message: str
    bytes: int
    seconds: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def unpack(upload: Path, target: Path) -> int:
    """``upload`` as firmware in ``target``: as it is, or the ``.tft`` from a ``.zip``."""
    with upload.open("rb") as file:
        zipped = file.read(len(ZIP_MAGIC)) == ZIP_MAGIC
    if not zipped:
        upload.replace(target)
        size = target.stat().st_size
    else:
        size = _extract(upload, target)
        upload.unlink()
    if size == 0:
        target.unlink()
        raise FirmwareError("Die Firmware-Datei ist leer.")
    return size


def _extract(upload: Path, target: Path) -> int:
    try:
        archive = zipfile.ZipFile(upload)
    except zipfile.BadZipFile as exc:
        raise FirmwareError(f"Die ZIP-Datei ist kaputt ({exc}).") from None
    with archive:
        members = [
            info
            for info in archive.infolist()
            if not info.is_dir() and info.filename.lower().endswith(".tft")
        ]
        if len(members) != 1:
            raise FirmwareError(
                "Die ZIP-Datei muss genau eine .tft-Datei enthalten (bei Pi-Ager: pi-ager.tft)."
            )
        size = 0
        try:
            with archive.open(members[0]) as source, target.open("wb") as out:
                while chunk := source.read(COPY_CHUNK):
                    size += len(chunk)
                    if size > MAX_BYTES:  # whatever the archive claims
                        raise FirmwareTooLargeError(too_large())
                    out.write(chunk)
        except (zipfile.BadZipFile, NotImplementedError, OSError) as exc:
            target.unlink(missing_ok=True)
            raise FirmwareError(f"Die ZIP-Datei ließ sich nicht entpacken ({exc}).") from None
        except FirmwareError:
            target.unlink(missing_ok=True)
            raise
    return size


def prepare(upload: Path, work_dir: Path, look: NewLook) -> int:
    """``upload`` as the firmware to send, with ``look``; returns its size in bytes."""
    target = work_dir / FIRMWARE_NAME
    if look == "original":
        return unpack(upload, target)
    original = work_dir / ORIGINAL_NAME
    try:
        unpack(upload, original)
        return convert(original, target)
    except NotConvertibleError as exc:
        raise FirmwareError(str(exc)) from None
    finally:
        original.unlink(missing_ok=True)


def too_large() -> str:
    """The refusal of a too large file."""
    return f"Die Firmware ist größer als {MAX_BYTES // (1024 * 1024)} MB."


class DisplayFirmware:
    """Takes firmware from the API and sends it to the display (one at a time)."""

    def __init__(
        self,
        target: FirmwareTarget,
        events: EventLog,
        work_dir: Path,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.target = target
        self.events = events
        self.work_dir = work_dir
        self.clock = clock
        self.sent = 0
        """Bytes the display confirmed so far."""
        self.total = 0
        """Bytes of the firmware being sent, 0 before the first one."""
        self.last: FirmwareResult | None = None
        self._receiving = False
        self._task: asyncio.Task[FirmwareResult] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def looks(self) -> list[NewLook]:
        """What :meth:`take` has for this display."""
        info = self.target.info
        convertible = piager_files.MODELS.get(info.model_name) if info is not None else None
        if convertible is None:
            return []
        return ["reifeos", "original"] if convertible else ["original"]

    def check_ready(self) -> None:
        """:class:`FirmwareError` if no firmware can be taken now."""
        if self.running or self._receiving:
            raise FirmwareError("Es wird schon Firmware aufgespielt.")
        if not self.target.connected:
            raise FirmwareError("Es ist kein Display verbunden.")

    async def take(self, look: NewLook) -> int:
        """Pi-Ager's firmware for this display as the one to send; returns its size in bytes."""
        self.check_ready()
        info = self.target.info
        if info is None or look not in self.looks:
            raise FirmwareError("Diese Firmware gibt es für das Modell dieses Displays nicht.")
        self._receiving = True
        upload = self.work_dir / UPLOAD_NAME
        try:
            await asyncio.to_thread(piager_files.unpack, info.model_name, upload)
            return await asyncio.to_thread(prepare, upload, self.work_dir, look)
        finally:
            self._receiving = False
            await asyncio.to_thread(upload.unlink, missing_ok=True)

    async def receive(self, chunks: AsyncIterable[bytes], look: NewLook = "original") -> int:
        """Store what arrives as the firmware to send; returns its size in bytes."""
        self.check_ready()
        self._receiving = True
        upload = self.work_dir / UPLOAD_NAME
        try:
            size = 0
            file = await asyncio.to_thread(upload.open, "wb")
            try:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise FirmwareTooLargeError(too_large())
                    await asyncio.to_thread(file.write, chunk)
            finally:
                await asyncio.to_thread(file.close)
            if size == 0:
                raise FirmwareError("Es kam keine Datei an.")
            return await asyncio.to_thread(prepare, upload, self.work_dir, look)
        finally:
            self._receiving = False
            await asyncio.to_thread(upload.unlink, missing_ok=True)

    def start(self, size: int) -> None:
        """Send the firmware from :meth:`take` or :meth:`receive` in the background."""
        self.check_ready()
        self.sent, self.total = 0, size
        self._task = asyncio.create_task(self.run(size), name="display_firmware")

    async def wait(self) -> FirmwareResult | None:
        """The running upload's result (for tests)."""
        return await self._task if self._task is not None else self.last

    async def run(self, size: int) -> FirmwareResult:
        started = time.monotonic()
        path = self.work_dir / FIRMWARE_NAME
        await self.events.emit(
            STARTED_KIND, "info", f"Display-Firmware wird aufgespielt ({megabytes(size)})."
        )
        try:
            file = await asyncio.to_thread(path.open, "rb")
            with file:
                await self.target.upload_firmware(file, size, self._progress)
        except (NextionError, FirmwareError, OSError) as exc:
            message = f"Display-Firmware nicht aufgespielt: {exc}"
            await self.events.emit(FAILED_KIND, "warning", message)
            ok = False
        except Exception as exc:
            logger.exception("Firmware upload failed")
            message = f"Display-Firmware nicht aufgespielt: interner Fehler ({exc})"
            await self.events.emit(FAILED_KIND, "warning", message)
            ok = False
        else:
            info = self.target.info
            version = f", Display meldet Firmware {info.firmware}" if info and info.firmware else ""
            message = f"Display-Firmware aufgespielt ({megabytes(size)}{version})."
            await self.events.emit(FINISHED_KIND, "info", message)
            ok = True
        finally:
            await asyncio.to_thread(path.unlink, missing_ok=True)
        result = FirmwareResult(
            int(self.clock()), ok, message, self.sent, round(time.monotonic() - started, 1)
        )
        self.last = result
        return result

    def _progress(self, sent: int) -> None:
        self.sent = sent
