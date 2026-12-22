# SPDX-License-Identifier: GPL-3.0-only
"""The letters and symbols of the display pages."""

from reifeos.control.describe import MODE_NAMES
from reifeos.display_pages import MODES
from reifeos.display_sheets import HEIGHT, SHEET_BYTES, WIDTH, load, pictures


def test_every_piece_is_on_a_sheet() -> None:
    sheets = load()
    images = pictures()
    assert len(images) == sheets.count + 1  # and the start picture
    assert {len(image) for image in images} == {SHEET_BYTES}
    pieces = list(sheets.sprites.values())
    for font in sheets.fonts.values():
        pieces += [sprite for sprite, _ in font.glyphs.values()]
    for piece in pieces:
        assert 0 <= piece.sheet < sheets.count
        assert piece.x + piece.width <= WIDTH
        assert piece.y + piece.height <= HEIGHT


def test_place_and_fit() -> None:
    font = load().fonts["text"]
    placed, width = font.place("Tag 5")
    assert len(placed) == 4
    assert placed[0][0] == 0
    assert placed[-1][0] + placed[-1][1].width <= width + 1
    assert font.fit("Tag 5", width) == "Tag 5"
    assert font.fit("Tag 5 von 22", width) == "Ta…"
    assert font.place("") == ([], 0)
    assert font.place("漢")[0] == font.place("?")[0]  # what it does not have


def test_lines() -> None:
    font = load().fonts["alarm"]
    text = "Alle Geräte sind aus, bis er wieder misst. Prüfe das Kabel."
    lines = font.lines(text, 200, 3)
    assert len(lines) == 3
    assert " ".join(lines) == text
    assert all(font.place(line)[1] <= 200 for line in lines)
    assert font.lines(text, 200, 2)[1].endswith("…")
    # a hard blank keeps number and unit together
    width = font.place("Grenze 16,0")[1] + 4
    assert font.lines("Grenze 16,0\u00a0°C", width, 2) == ["Grenze", "16,0\u00a0°C"]


def test_every_mode_has_a_name_that_fits() -> None:
    assert len(MODES) == len(MODE_NAMES)
    font = load().fonts["strong"]
    assert [font.fit(name, 280) for name in MODES] == list(MODES)
