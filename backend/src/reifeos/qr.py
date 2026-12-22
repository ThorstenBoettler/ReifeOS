# SPDX-License-Identifier: GPL-3.0-only
"""A QR code for the address of the web interface, on the cabinet display.

Only what that needs: version 3 (29 x 29 points) with error correction M, which holds 42
bytes, and always mask 0 (the standard lets the maker choose the mask, a reader finds it
in the code itself). ISO/IEC 18004.
"""

from typing import Final

SIZE: Final = 29
MAX_BYTES: Final = 42
DATA_WORDS: Final = 44
CHECK_WORDS: Final = 26
FORMAT_M_MASK_0: Final = 0b101010000010010
"""Error correction M and mask 0 with their own check bits (table C.1)."""


def _tables() -> tuple[list[int], list[int]]:
    exp, log, value = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i] = exp[i + 255] = value
        log[value] = i
        value <<= 1
        if value & 0x100:
            value ^= 0x11D
    return exp, log


_EXP, _LOG = _tables()


def _multiply(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _check_words(data: list[int]) -> list[int]:
    """Reed-Solomon check words for ``data``."""
    generator = [1]
    for i in range(CHECK_WORDS):
        longer = [*generator, 0]
        for j, factor in enumerate(generator):
            longer[j + 1] ^= _multiply(factor, _EXP[i])
        generator = longer
    rest = [*data, *([0] * CHECK_WORDS)]
    for i in range(len(data)):
        factor = rest[i]
        for j, g in enumerate(generator):
            rest[i + j] ^= _multiply(g, factor)
    return rest[len(data) :]


def _words(text: bytes) -> list[int]:
    if len(text) > MAX_BYTES:
        raise ValueError(f"at most {MAX_BYTES} bytes, not {len(text)}")
    bits = f"0100{len(text):08b}" + "".join(f"{byte:08b}" for byte in text) + "0000"
    bits = bits.ljust(-(-len(bits) // 8) * 8, "0")
    words = [int(bits[i : i + 8], 2) for i in range(0, len(bits), 8)][:DATA_WORDS]
    fill = (0xEC, 0x11)
    words += [fill[i % 2] for i in range(DATA_WORDS - len(words))]
    return words + _check_words(words)


def matrix(text: str) -> list[list[bool]]:
    """The code for ``text``, row by row, ``True`` for a dark point (without a margin)."""
    grid: list[list[bool | None]] = [[None] * SIZE for _ in range(SIZE)]

    def block(top: int, left: int, rows: tuple[str, ...]) -> None:
        for y, row in enumerate(rows, top):
            for x, char in enumerate(row, left):
                if 0 <= y < SIZE and 0 <= x < SIZE:
                    grid[y][x] = char == "#"

    finder = (
        "         ",
        " ####### ",
        " #     # ",
        " # ### # ",
        " # ### # ",
        " # ### # ",
        " #     # ",
        " ####### ",
        "         ",
    )
    for top, left in ((-1, -1), (-1, SIZE - 8), (SIZE - 8, -1)):
        block(top, left, finder)
    block(20, 20, ("#####", "#   #", "# # #", "#   #", "#####"))
    for i in range(8, SIZE - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    _write_format(grid)

    bits = iter("".join(f"{word:08b}" for word in _words(text.encode("utf-8"))))
    upwards = True
    for right in range(SIZE - 1, 0, -2):
        column = right if right > 6 else right - 1  # past the dotted column
        for step in range(SIZE):
            y = SIZE - 1 - step if upwards else step
            for x in (column, column - 1):
                if grid[y][x] is None:
                    grid[y][x] = (next(bits, "0") == "1") != ((x + y) % 2 == 0)
        upwards = not upwards
    return [[bool(point) for point in row] for row in grid]


def _write_format(grid: list[list[bool | None]]) -> None:
    bits = [bool(FORMAT_M_MASK_0 >> i & 1) for i in range(15)]  # the lowest first
    for i in range(6):
        grid[i][8] = bits[i]
        grid[8][5 - i] = bits[9 + i]
    grid[7][8], grid[8][8], grid[8][7] = bits[6], bits[7], bits[8]
    for i in range(8):
        grid[8][SIZE - 1 - i] = bits[i]
    for i in range(7):
        grid[SIZE - 7 + i][8] = bits[8 + i]
    grid[SIZE - 8][8] = True


def bars(points: list[list[bool]]) -> list[tuple[int, int, int, int]]:
    """The dark points as few rectangles (x, y, width, height)."""
    left = [row[:] for row in points]
    found = []
    for y, row in enumerate(left):
        for x in range(len(row)):
            if not row[x]:
                continue
            width = 1
            while x + width < len(row) and row[x + width]:
                width += 1
            height = 1
            while y + height < len(left) and all(left[y + height][x : x + width]):
                height += 1
            for line in left[y : y + height]:
                line[x : x + width] = [False] * width
            found.append((x, y, width, height))
    return found
