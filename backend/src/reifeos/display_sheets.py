# SPDX-License-Identifier: GPL-3.0-only
"""The letters, icons and buttons of ReifeOS' own display pages.

``frontend/scripts/display-sheets.mjs`` draws them once, in the look of the web
interface, into a few pictures of 320 x 240 points ("sheets", ``display_data/sheets.z``)
and notes where each piece is (``display_data/sprites.json``). The sheets go into the
display's firmware (:mod:`reifeos.display_firmware`); the pages
(:mod:`reifeos.display_pages`) then only tell the display which piece to copy where.
"""

import json
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Final

WIDTH: Final = 320
HEIGHT: Final = 240
SHEET_BYTES: Final = WIDTH * HEIGHT * 2
"""One sheet: two bytes per point (RGB565)."""
UNKNOWN: Final = "?"
"""Shown for a letter that is not in the font."""


@dataclass(frozen=True, slots=True)
class Sprite:
    """A piece of a sheet."""

    sheet: int
    """From 0; sheet 0 is the first one after the start picture."""
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Font:
    """Letters of one size on one background."""

    height: int
    background: int
    """The color behind the letters, RGB565."""
    space: float
    """Width of a blank."""
    glyphs: Mapping[str, tuple[Sprite, float]]
    """Letter -> its piece and how far the next letter is away."""

    def place(self, text: str) -> tuple[list[tuple[int, Sprite]], int]:
        """Where the letters of ``text`` go (from 0) and how wide it is all in all."""
        placed: list[tuple[int, Sprite]] = []
        pen = 0.0
        for char in text:
            if char.isspace():
                pen += self.space
                continue
            sprite, advance = self.glyphs.get(char) or self.glyphs.get(UNKNOWN) or (None, 0.0)
            if sprite is not None:
                placed.append((round(pen), sprite))
            pen += advance
        end = max((x + sprite.width for x, sprite in placed), default=0)
        return placed, max(end, round(pen))

    def fit(self, text: str, width: int) -> str:
        """``text``, shortened with "…" if it is wider than ``width``."""
        if self.place(text)[1] <= width:
            return text
        while text and self.place(f"{text}…")[1] > width:
            text = text[:-1]
        return f"{text.rstrip()}…"

    def lines(self, text: str, width: int, count: int) -> list[str]:
        """``text`` on at most ``count`` lines, broken at blanks (but not at hard ones)."""
        lines: list[str] = []
        words = text.split(" ")
        while words and len(lines) < count:
            line = words.pop(0)
            if len(lines) == count - 1:
                line = " ".join([line, *words])
                words = []
            while words and self.place(f"{line} {words[0]}")[1] <= width:
                line = f"{line} {words.pop(0)}"
            lines.append(self.fit(line, width))
        return lines


@dataclass(frozen=True, slots=True)
class Sheets:
    version: int
    """Goes into the firmware; pages and firmware must have the same one."""
    count: int
    colors: Mapping[str, int]
    fonts: Mapping[str, Font]
    sprites: Mapping[str, Sprite]


@cache
def load() -> Sheets:
    """Where everything is (small; the pictures themselves are only in the firmware)."""
    data = json.loads(files("reifeos").joinpath("display_data/sprites.json").read_text("utf-8"))
    fonts = {
        name: Font(
            height=font["height"],
            background=font["background"],
            space=font["space"],
            glyphs={
                char: (Sprite(sheet, x, y, width, font["height"]), advance)
                for char, (sheet, x, y, width, advance) in font["glyphs"].items()
            },
        )
        for name, font in data["fonts"].items()
    }
    sprites = {name: Sprite(*place) for name, place in data["sprites"].items()}
    return Sheets(data["version"], data["sheets"], data["colors"], fonts, sprites)


def pictures() -> list[bytes]:
    """The start picture and all sheets as RGB565, little-endian, row by row."""
    packed = files("reifeos").joinpath("display_data/sheets.z").read_bytes()
    data = zlib.decompress(packed)
    return [data[at : at + SHEET_BYTES] for at in range(0, len(data), SHEET_BYTES)]
