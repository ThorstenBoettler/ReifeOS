# SPDX-License-Identifier: GPL-3.0-only
"""Draws ReifeOS' own display pages, piece by piece.

The display knows two instructions that are enough for it: ``fill`` paints a rectangle in
one color, ``xpic`` copies a piece of a picture in the firmware
(:mod:`reifeos.display_sheets`). The :class:`Canvas` remembers what is on the display and
only sends what changed, so a page that is refreshed every few seconds costs almost
nothing and nothing flickers: letters replace the ones below them in one go, without a
blank in between.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from reifeos.display_firmware import PICTURES
from reifeos.display_sheets import HEIGHT, WIDTH, Sheets, Sprite

NAV_TOP: Final = 196
"""Above it is the page, below it the bar with the pages and the light."""

type Align = Literal["left", "right", "center"]
type Send = Callable[[str], Awaitable[object]]
"""Sends one instruction to the display and waits until it is done."""


@dataclass(frozen=True, slots=True)
class Run:
    """Letters in one font, or one symbol, as a part of a line."""

    pieces: tuple[tuple[int, Sprite], ...]
    """How far from the start of the run, and what."""
    width: int
    down: int = 0
    """How far below the top of the line."""


@dataclass(frozen=True, slots=True)
class _Cell:
    """An upright strip of a line: a letter, or nothing but background."""

    left: int
    width: int
    sprite: Sprite | None = None
    down: int = 0


@dataclass(frozen=True, slots=True)
class _Drawn:
    width: int
    height: int
    content: object


class Canvas:
    def __init__(self, send: Send, sheets: Sheets) -> None:
        self._send = send
        self.sheets = sheets
        self._drawn: dict[tuple[int, int], _Drawn] = {}
        """What is on the display, by its upper left corner."""

    def color(self, name: str) -> int:
        return self.sheets.colors[name]

    def forget(self) -> None:
        """Nothing is known about the display any more: draw everything again."""
        self._drawn.clear()

    async def clear(self, color: str) -> None:
        """An empty page (the bar at the bottom stays)."""
        self._drawn = {place: drawn for place, drawn in self._drawn.items() if place[1] >= NAV_TOP}
        await self._send(f"fill 0,0,{WIDTH},{NAV_TOP},{self.color(color)}")

    async def clear_all(self, color: str) -> None:
        self.forget()
        await self._send(f"fill 0,0,{WIDTH},{HEIGHT},{self.color(color)}")

    async def fill(self, x: int, y: int, width: int, height: int, color: str) -> None:
        value = self.color(color)
        if width > 0 and height > 0 and self._cover(x, y, _Drawn(width, height, value)):
            await self._send(f"fill {x},{y},{width},{height},{value}")

    async def sprite(self, name: str, x: int, y: int) -> None:
        """A symbol or button; text on it has to be drawn after it."""
        sprite = self.sheets.sprites[name]
        if self._cover(x, y, _Drawn(sprite.width, sprite.height, sprite)):
            await self._copy(sprite, x, y)

    def letters(self, font: str, text: str, *, down: int = 0, width: int | None = None) -> Run:
        """``text`` as a part of a line, shortened to ``width``."""
        letters = self.sheets.fonts[font]
        pieces, used = letters.place(text if width is None else letters.fit(text, width))
        return Run(tuple(pieces), used, down)

    def symbol(self, name: str, *, down: int = 0, space: int = 0) -> Run:
        """A symbol as a part of a line, ``space`` away from what is before it."""
        sprite = self.sheets.sprites[name]
        return Run(((space, sprite),), space + sprite.width, down)

    async def text(
        self,
        font: str,
        text: str,
        x: int,
        y: int,
        width: int,
        align: Align = "left",
    ) -> None:
        """One line of text in a box of ``width``, shortened if it does not fit."""
        height = self.sheets.fonts[font].height
        await self.line([self.letters(font, text, width=width)], x, y, width, height, font, align)

    async def line(
        self,
        runs: Sequence[Run],
        x: int,
        y: int,
        width: int,
        height: int,
        font: str,
        align: Align = "left",
    ) -> None:
        """Several runs one after the other in a box, on the background of ``font``.

        The box must be empty at first; from then on only what changed is drawn.
        """
        cells = _cells(runs, width, align)
        before = self._drawn.get((x, y))
        known = before.content if before is not None else None
        same = 0
        if isinstance(known, list):
            while same < min(len(cells), len(known)) and cells[same] == known[same]:
                same += 1
            if same == len(cells) == len(known):
                return
        self._drawn[(x, y)] = _Drawn(width, height, cells)
        background = self.sheets.fonts[font].background
        for cell in cells[same:]:
            tall = cell.sprite is not None and cell.sprite.height == height
            if known is not None and not tall:
                await self._send(f"fill {x + cell.left},{y},{cell.width},{height},{background}")
            if cell.sprite is not None:
                await self._copy(cell.sprite, x + cell.left, y + cell.down)

    def _cover(self, x: int, y: int, new: _Drawn) -> bool:
        """Note ``new``; ``False`` if exactly this is there already.

        What it covers is gone, except for a larger piece it lies on.
        """
        if self._drawn.get((x, y)) == new:
            return False

        def stays(left: int, top: int, old: _Drawn) -> bool:
            right, bottom = left + old.width, top + old.height
            apart = left >= x + new.width or top >= y + new.height or right <= x or bottom <= y
            below = left <= x and top <= y and right >= x + new.width and bottom >= y + new.height
            return apart or below

        self._drawn = {place: old for place, old in self._drawn.items() if stays(*place, old)}
        self._drawn[(x, y)] = new
        return True

    async def _copy(self, sprite: Sprite, x: int, y: int) -> None:
        picture = PICTURES[sprite.sheet]
        await self._send(
            f"xpic {x},{y},{sprite.width},{sprite.height},{sprite.x},{sprite.y},{picture}"
        )


def _cells(runs: Sequence[Run], width: int, align: Align) -> list[_Cell]:
    used = sum(run.width for run in runs)
    start = {"left": 0, "right": width - used, "center": (width - used) // 2}[align]
    cells: list[_Cell] = []
    drawn = 0
    for run in runs:
        for offset, sprite in run.pieces:
            left = start + offset
            if left > drawn:
                cells.append(_Cell(drawn, left - drawn))
            cells.append(_Cell(left, sprite.width, sprite, run.down))
            drawn = max(drawn, left + sprite.width)
        start += run.width
    if drawn < width:
        cells.append(_Cell(drawn, width - drawn))
    return cells
