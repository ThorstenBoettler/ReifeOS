# SPDX-License-Identifier: GPL-3.0-only
"""The PDF writer (``reifeos.report.pdf``)."""

from datetime import datetime

import pytest

import pdfreader
from reifeos.report.pdf import FONT_KEYS, Pdf, encode, load_font, tint


def pdf(title: str = "Versuch") -> Pdf:
    return Pdf(title, datetime(2026, 12, 23, 13, 0))


def test_a_file_with_two_pages() -> None:
    file = pdf("Käse")
    page = file.page()
    page.text(50, 60, "Größe (in g): 20 % \\ „fertig“", 10)
    page.total_pages(50, 80)
    page.line([(0, 0), (10, 10)], "#ff0000", 1)
    page.rect(10, 10, 5, 5, "#00ff00")
    page.fill([(0, 0), (1, 0), (1, 1)], "#0000ff")
    page.hook(0, 0, 32, "#8a2e3b")
    file.page().text(50, 60, "Seite 2", 10, "bold")
    read = pdfreader.read(file.finish())
    assert [text.text for text in read.pages[0]] == ["Größe (in g): 20 % \\ „fertig“"]
    assert [text.text for text in read.pages[1]] == ["Seite 2"]
    assert read.pages[0][0].x == 50
    assert read.pages[0][0].y == pytest.approx(841.89 - 60)
    total = next(body for body in read.objects.values() if b"/Subtype /Form" in body)
    assert b"(2) Tj" in pdfreader._stream(total)
    assert any("Käse".encode("utf-16-be").hex().encode() in b for b in read.objects.values())


def test_only_the_fonts_in_use_are_in_the_file() -> None:
    file = pdf()
    file.page().text(50, 60, "nur fett", 10, "bold")
    names = b" ".join(
        b for b in pdfreader.read(file.finish()).objects.values() if b"/BaseFont" in b
    )
    assert b"Archivo-Bold" in names
    assert b"Archivo-Narrow" not in names


def test_the_same_colour_is_not_written_twice() -> None:
    file = pdf()
    page = file.page()
    page.text(0, 10, "a", color="#102030")
    page.text(0, 20, "b", color="#102030")
    assert pdfreader.read(file.finish()).drawing[0].count(b" rg\n") == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Größe 5 €", "Größe 5 €"),
        ("Budějovice Łódź", "Budejovice Lódz"),
        ("Σ", "?"),
        ("Salami 🌶️", "Salami "),
        ("\u22122 °C", "\u20132 °C"),
        ("a\tb\nc", "a b c"),
        ("fu\u0308r", "für"),
        ("\u202f%", "\u00a0%"),
    ],
)
def test_letters_the_font_does_not_have(text: str, expected: str) -> None:
    assert encode(text, load_font("regular")).decode("cp1252") == expected


def test_digits_are_all_equally_wide() -> None:
    """So that the numbers in a table stand below each other."""
    for name in FONT_KEYS:
        if name != "wide":  # that one has only the letters of the logo
            font = load_font(name)
            assert len({font.widths[ord(digit) - 32] for digit in "0123456789"}) == 1


def test_wrap() -> None:
    file = pdf()
    text = "Ein paar Wörter, die nicht in eine Zeile passen.\n\nNeuer Absatz mit 12\u00a0°C"
    lines = file.wrap(text, 100, 10)
    assert " ".join(lines) == text.replace("\n\n", " ")
    assert all(file.text_width(line, 10) <= 100 for line in lines)
    assert any("12\u00a0°C" in line for line in lines)


def test_wrap_breaks_a_word_longer_than_the_line() -> None:
    file = pdf()
    lines = file.wrap("x " + "W" * 5000, 100, 10)
    assert "".join(lines) == "x" + "W" * 5000
    assert all(file.text_width(line, 10) <= 100 for line in lines)
    assert len(file.wrap("WWW", 1, 10)) == 3  # and never hangs


def test_fit() -> None:
    file = pdf()
    assert file.fit("kurz", 100, 10) == "kurz"
    cut = file.fit("Nachtrocknen mit wenig Umluft", 80, 10)
    assert cut.endswith("…") and cut.startswith("Nachtrock")
    assert file.text_width(cut, 10) <= 80


def test_tint() -> None:
    assert tint("#102030", 1) == "#102030"
    assert tint("#102030", 0) == "#ffffff"
