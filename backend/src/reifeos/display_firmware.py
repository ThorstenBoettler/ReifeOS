# SPDX-License-Identifier: GPL-3.0-only
"""ReifeOS' own look for the display, built from Pi-Ager's firmware file.

A Nextion display only runs a ``.tft`` file made for its model, and the program that makes
them (Nextion Editor) only runs on Windows. ReifeOS needs very little of such a file: its
pictures (:mod:`reifeos.display_sheets`) somewhere in it, and an empty page to draw on.
Pi-Ager's file has both to offer: the empty page ``values`` and two large pictures no page
uses. So :func:`convert` takes Pi-Ager's ``pi-ager.tft`` and

* puts the sheets where the two unused pictures (26 and 27, 512 x 512) are, and lets the
  picture numbers in :data:`PICTURES`, which no page uses either, point at them;
* changes the start picture; "ReifeOS startet" is part of it, because the display only has
  coarse letters, so its own texts there become empty (:data:`START_TEXTS`) and its fields
  move (:data:`START_FIELDS`);
* writes :func:`marker` into a text no page uses, so the service recognizes the file
  (:class:`reifeos.display.NextionDisplay`);
* calculates the checksums anew.

Everything else stays: Pi-Ager's own pages still work with the converted file, also with
Pi-Ager itself.

What the format looks like (from https://github.com/UNUF/nxt-doc, the rest found out with
Pi-Ager's files, for which the calculated checksums equal the stored ones):

* two headers of 200 bytes, each with a checksum in the last four; the second one is
  scrambled with a key of four bytes, which shows where the plain value is 0;
* the resources (program of the display, pictures, fonts) from 0x10000 on, with a
  checksum at 0x44 of the first header; then pages, texts and code;
* a table with 24 bytes per picture: kind, number, distance from the table, width,
  height, length;
* pictures as RGB565, turned by 90 degrees: column by column, each from the bottom up;
* the checksum of the whole file in the last four bytes, its lowest byte changed with
  three bytes of the first header.

That fits the models with K (Enhanced) and T (Basic) in their name. The F models
(Discovery) pack their pictures, so :func:`convert` refuses their files.
"""

import array
import shutil
import struct
import sys
import zlib
from pathlib import Path
from typing import BinaryIO, Final, Literal

from reifeos import display_sheets
from reifeos.display_sheets import HEIGHT, SHEET_BYTES, WIDTH

CANVAS_PAGE: Final = 16
"""Pi-Ager's page ``values``: it holds only variables, so nothing draws over ReifeOS."""
START_PICTURE: Final = 0
PICTURES: Final = (26, 27, 28, 29, 11)
"""The picture numbers of the sheets, unused by Pi-Ager's pages."""
ROOM: Final = (26, 27)
"""The pictures whose place the sheets take."""
ROOM_SIZE: Final = (512, 512)
MARKER_VARIABLE: Final = "values.theme.txt"
"""Holds :func:`marker` in a converted file; Pi-Ager's pages and programs do not use it."""

type Look = Literal["reifeos", "outdated", "pi_ager"]
"""Firmware from here, the one of another ReifeOS version, or Pi-Ager's (or any other)."""

LOOK: Final = "ReifeOS"
"""What :func:`marker` starts with, whatever the version."""

HEADER_BYTES: Final = 0xC8
HEADER_CHECKSUM: Final = 0xC4
RESOURCES_CHECKSUM: Final = 0x44
FILE_LENGTH: Final = 0x3C
TAIL_MIX: Final = (0x03, 0x2E, 0x3C)
PICTURE: Final = struct.Struct("<IIIHHII")
CHUNK: Final = 64 * 1024
OLD_MARKER: Final = b"steak"
MARKER_ROOM: Final = 10
START_TEXTS: Final = (b"Starting Pi-Ager\0", b"Starting\r\nPi-Ager...\0", b"v.1.2\0")
"""What Pi-Ager's start page writes; the last one is the version of Pi-Ager's pages."""
START_FIELDS: Final = (
    ((112, 41, 200, 64), (253, 3, 60, 30)),
    ((112, 201, 200, 30), (60, 201, 200, 30)),
)
"""Fields of the start page (left, top, width, height), before and after: the text goes to
where the version is, because it draws a black field again and again although it is empty,
and the dots that show the time passing go to the middle."""
REVERSED: Final = bytes(int(f"{byte:08b}"[::-1], 2) for byte in range(256))


class NotConvertibleError(ValueError):
    """This file cannot carry ReifeOS' look; the message says why, in German."""


def marker() -> str:
    """What :data:`MARKER_VARIABLE` holds in firmware that fits this ReifeOS."""
    return f"{LOOK}{display_sheets.load().version}"


class Checksum:
    """CRC-32 as the display calculates it: from the highest bit, over every byte as a
    number of 32 bits.

    zlib calculates the same one mirrored, so the bits of every byte go in mirrored too,
    and the result comes out mirrored.
    """

    def __init__(self) -> None:
        self._crc = 0

    def add(self, data: bytes) -> None:
        wide = bytearray(4 * len(data))
        wide[3::4] = data.translate(REVERSED)
        self._crc = zlib.crc32(wide, self._crc)

    @property
    def value(self) -> int:
        return int(f"{self._crc ^ 0xFFFFFFFF:032b}"[::-1], 2)


def convert(source: Path, target: Path) -> int:
    """Pi-Ager's ``source`` with ReifeOS' look as ``target``; returns its size.

    Raises :class:`NotConvertibleError` if ``source`` is not such a file. One that has
    ReifeOS' look already stays as it is. Works on the files piece by piece, for the
    little memory of the Pi.
    """
    shutil.copyfile(source, target)
    try:
        with target.open("r+b") as file:
            return _Firmware(file).convert()
    except BaseException:
        target.unlink(missing_ok=True)
        raise


class _Firmware:
    def __init__(self, file: BinaryIO) -> None:
        self.file = file
        self.size = file.seek(0, 2)
        header = self._read(0, HEADER_BYTES)
        second = self._read(HEADER_BYTES, HEADER_BYTES)
        if len(second) < HEADER_BYTES or header[3:4] not in (b"N", b"T"):
            raise NotConvertibleError("Das ist keine Firmware für ein Nextion-Display.")
        if struct.unpack_from("<I", header, FILE_LENGTH)[0] != self.size:
            raise NotConvertibleError("Die Firmware-Datei ist nicht vollständig.")
        for part in (header, second):
            if self._stored(part, HEADER_CHECKSUM) != _checksum(part[:HEADER_CHECKSUM]):
                raise NotConvertibleError("Die Firmware-Datei ist beschädigt.")
        key = second[0x24:0x28]  # 0 in the plain header
        plain = bytes(byte ^ key[i % 4] for i, byte in enumerate(second[:HEADER_CHECKSUM]))
        words = struct.unpack_from("<16I", plain)
        self.resources, self.pages, self.table, self.count = words[4], words[5], words[8], words[15]
        inside = 0 < self.resources < self.table < self.pages < self.size
        if not inside or not max(PICTURES) < self.count < 1000:
            raise NotConvertibleError(
                "Diese Firmware lässt sich nicht umbauen. Es geht mit Pi-Agers pi-ager.tft "
                "für Displays mit K oder T im Namen (zum Beispiel NX3224K028)."
            )

    @staticmethod
    def _stored(data: bytes, at: int) -> int:
        value: int = struct.unpack_from("<I", data, at)[0]
        return value

    def _read(self, at: int, length: int) -> bytes:
        self.file.seek(at)
        return self.file.read(length)

    def _write(self, at: int, data: bytes) -> None:
        self.file.seek(at)
        self.file.write(data)

    def _picture(self, number: int) -> tuple[int, int, int, int, int, int, int]:
        """Kind, number, distance from the table, width, height, length and a zero."""
        entry = self._read(self.table + number * PICTURE.size, PICTURE.size)
        kind, index, distance, width, height, length, zero = PICTURE.unpack(entry)
        return kind, index, distance, width, height, length, zero

    def convert(self) -> int:
        if self._texts().find(marker().encode().ljust(MARKER_ROOM, b"\0")) >= 0:
            return self.size
        self._check_pictures()
        start, *sheets = display_sheets.pictures()
        self._write(self.table + self._picture(START_PICTURE)[2], turned(start))
        distance = self._picture(ROOM[0])[2]
        for number, sheet in zip(PICTURES, sheets, strict=False):
            kind, index, *_ = self._picture(number)
            self._write(self.table + distance, turned(sheet))
            entry = PICTURE.pack(kind, index, distance, WIDTH, HEIGHT, SHEET_BYTES, 0)
            self._write(self.table + number * PICTURE.size, entry)
            distance += SHEET_BYTES
        self._write_texts()
        self._write_checksums()
        return self.size

    def _check_pictures(self) -> None:
        width, height, length = self._picture(START_PICTURE)[3:6]
        fits = (width, height, length) == (WIDTH, HEIGHT, SHEET_BYTES)
        room = [self._picture(number) for number in ROOM]
        room_bytes = ROOM_SIZE[0] * ROOM_SIZE[1] * 2
        for entry in room:
            fits = fits and entry[3:6] == (*ROOM_SIZE, room_bytes)
        fits = fits and room[1][2] == room[0][2] + room_bytes
        if not fits:
            raise NotConvertibleError(
                "In dieser Firmware ist kein Platz für die Seiten von ReifeOS. Nimm Pi-Agers "
                "unveränderte pi-ager.tft."
            )

    def _texts(self) -> bytes:
        """The pages with their texts and code (about 340 kB)."""
        return self._read(self.pages, self.size - self.pages - 4)

    def _write_texts(self) -> None:
        data = self._texts()
        old = OLD_MARKER.ljust(MARKER_ROOM, b"\0")
        changes = [
            (old, marker().encode()),
            *((text, b"") for text in START_TEXTS),
            *((_field(*before), _field(*after)) for before, after in START_FIELDS),
        ]
        for before, after in changes:
            at = data.find(before)
            if at < 0 or data.find(before, at + 1) >= 0 or len(after) > len(before):
                raise NotConvertibleError(
                    "Diese Firmware ist nicht die von Pi-Ager. Nimm Pi-Agers unveränderte "
                    "pi-ager.tft."
                )
            self._write(self.pages + at, after.ljust(len(before), b"\0"))

    def _write_checksums(self) -> None:
        resources = Checksum()
        for chunk in self._chunks(self.resources, self.pages):
            resources.add(chunk)
        self._write(RESOURCES_CHECKSUM, struct.pack("<I", resources.value))
        self._write(HEADER_CHECKSUM, struct.pack("<I", _checksum(self._read(0, HEADER_CHECKSUM))))
        whole = Checksum()
        for chunk in self._chunks(0, self.size - 4):
            whole.add(chunk)
        header = self._read(0, HEADER_BYTES)
        mix = 0
        for at in TAIL_MIX:
            mix ^= header[at]
        self._write(self.size - 4, struct.pack("<I", whole.value ^ mix))

    def _chunks(self, start: int, end: int) -> "_Chunks":
        return _Chunks(self.file, start, end)


class _Chunks:
    """The bytes from ``start`` to ``end`` of a file, piece by piece."""

    def __init__(self, file: BinaryIO, start: int, end: int) -> None:
        self.file, self.at, self.end = file, start, end

    def __iter__(self) -> "_Chunks":
        return self

    def __next__(self) -> bytes:
        if self.at >= self.end:
            raise StopIteration
        self.file.seek(self.at)
        data = self.file.read(min(CHUNK, self.end - self.at))
        self.at += len(data)
        return data


def _field(left: int, top: int, width: int, height: int) -> bytes:
    """Where something is on a page: also with its last column and row."""
    return struct.pack("<6H", left, top, width, height, left + width - 1, top + height - 1)


def _checksum(data: bytes) -> int:
    checksum = Checksum()
    checksum.add(data)
    return checksum.value


def turned(picture: bytes) -> bytes:
    """A picture as the firmware holds it: column by column, each from the bottom up."""
    points = array.array("H", picture)
    if sys.byteorder != "little":  # pragma: no cover - every Pi is little-endian
        points.byteswap()
    out = array.array("H")
    last_row = (HEIGHT - 1) * WIDTH
    for x in range(WIDTH):
        out.extend(points[last_row + x :: -WIDTH])
    if sys.byteorder != "little":  # pragma: no cover
        out.byteswap()
    return out.tobytes()
