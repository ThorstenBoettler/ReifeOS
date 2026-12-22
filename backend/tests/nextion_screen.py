# SPDX-License-Identifier: GPL-3.0-only
"""A stand-in Nextion display that really draws: 320 x 240 points in memory.

It carries out the instructions ReifeOS' own pages use, with the pictures ReifeOS puts
into the firmware, and refuses everything a real display would refuse. ``png()`` shows
what a person would see.
"""

import struct
import zlib
from array import array

from reifeos.display_firmware import CANVAS_PAGE, MARKER_VARIABLE, PICTURES, marker
from reifeos.display_sheets import HEIGHT, WIDTH, pictures
from reifeos.hardware import DisplayProgram, DisplayValues, Relay
from reifeos.hardware.nextion import CommandFailedError, Value

SAMPLE = DisplayValues(
    running=True,
    temperature=12.36,
    humidity=78.2,
    humidity_abs=8.47,
    temperature_setpoint=12.0,
    humidity_setpoint=80.0,
    mode=4,
    external_sensor=True,
    temperature_external=19.6,
    humidity_external=52.0,
    humidity_abs_external=8.9,
    meat=(12.1, None, None, None),
    weights=(1482.0,),
    relays={Relay.COOLING: True, Relay.CIRCULATION_FAN: True},
    program=DisplayProgram("BasicSalami12Tage2", 5, 22),
)
"""What a cabinet in the middle of a program shows."""
INVALID = 0x00
INVALID_PICTURE = 0x04
INVALID_VARIABLE = 0x1A


class Screen:
    """The display with ReifeOS' firmware (or Pi-Ager's, with ``theme="steak"``)."""

    def __init__(self, theme: str | None = None) -> None:
        self.theme = marker() if theme is None else theme
        first = array("H")
        first.frombytes(pictures()[0])
        self.pictures = {0: first}
        for number, data in zip(PICTURES, pictures()[1:], strict=True):
            sheet = array("H")
            sheet.frombytes(data)
            self.pictures[number] = sheet
        self.log: list[str] = []
        self.baudrates: list[int] = []
        self.failure: Exception | None = None
        """What every instruction raises, as if the cable were off."""
        self.restart()

    def restart(self) -> None:
        """Power off and on: the start page, all settings gone."""
        self.points = array("H", [0]) * (WIDTH * HEIGHT)
        self.page = 0
        self.settings = {"dim": 100, "thsp": 0, "sleep": 0, "sendxy": 0}
        self.timer = False

    async def change_baudrate(self, baudrate: int) -> None:
        self.baudrates.append(baudrate)

    async def get(self, key: str) -> Value | bool | None:
        if self.failure is not None:
            raise self.failure
        if key == "dp":
            return self.page
        if key == MARKER_VARIABLE:
            return self.theme
        if key in self.settings:
            return self.settings[key]
        raise CommandFailedError(f"get {key}", INVALID_VARIABLE)

    async def command(self, command: str) -> Value | bool | None:
        if self.failure is not None:
            raise self.failure
        self.log.append(command)
        name, _, rest = command.partition(" ")
        if name == "page":
            self.page = int(rest)
            self.timer = self.page == CANVAS_PAGE
        elif name == "fill":
            self._fill(command, *map(int, rest.split(",")))
        elif name == "xpic":
            self._copy(command, *map(int, rest.split(",")))
        elif command == "tm0.en=0" and self.page == CANVAS_PAGE:
            self.timer = False
        else:
            key, _, value = command.partition("=")
            if key not in self.settings:
                raise CommandFailedError(command, INVALID_VARIABLE)
            self.settings[key] = int(value)
        return True

    def _fill(self, command: str, x: int, y: int, width: int, height: int, color: int) -> None:
        if not (x >= 0 and y >= 0 and 0 < width <= WIDTH - x and 0 < height <= HEIGHT - y):
            raise CommandFailedError(command, INVALID)
        row = array("H", [color]) * width
        for top in range(y, y + height):
            self.points[top * WIDTH + x : top * WIDTH + x + width] = row

    def _copy(
        self, command: str, x: int, y: int, width: int, height: int, left: int, top: int, pic: int
    ) -> None:
        if pic not in self.pictures:
            raise CommandFailedError(command, INVALID_PICTURE)
        if not (
            0 <= x <= WIDTH - width
            and 0 <= y <= HEIGHT - height
            and 0 <= left <= WIDTH - width
            and 0 <= top <= HEIGHT - height
        ):
            raise CommandFailedError(command, INVALID)
        source = self.pictures[pic]
        for row in range(height):
            start = (top + row) * WIDTH + left
            at = (y + row) * WIDTH + x
            self.points[at : at + width] = source[start : start + width]

    def png(self, scale: int = 1) -> bytes:
        """What shows, as a PNG file; black while the display is dark."""
        rows = bytearray()
        for y in range(HEIGHT):
            line = bytearray()
            for point in self.points[y * WIDTH : (y + 1) * WIDTH]:
                red, green, blue = point >> 11, point >> 5 & 63, point & 31
                if not self.settings["dim"]:
                    red = green = blue = 0
                line += bytes((red * 255 // 31, green * 255 // 63, blue * 255 // 31)) * scale
            rows += (b"\0" + line) * scale
        header = struct.pack(">IIBBBBB", WIDTH * scale, HEIGHT * scale, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(rows)))
            + _chunk(b"IEND", b"")
        )


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
