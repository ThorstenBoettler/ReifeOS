# SPDX-License-Identifier: GPL-3.0-only
"""The technical documentation (``docs/technik``) says what the code does.

Tables of the database, endpoints with their roles, GPIOs and links change easily without
anyone thinking of the documentation; here that shows at once.
"""

import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

from reifeos.api.auth import PUBLIC_PATHS
from reifeos.api.openapi import schema as api_description
from reifeos.api.permissions import needed_role
from reifeos.db.users import Role
from reifeos.hardware import Relay
from reifeos.hardware.gpio import (
    BUZZER_PIN,
    HEADER_PINS,
    POWER_MONITOR_PIN,
    RELAY_PINS,
    SCALE_PINS,
    SWITCH_PIN,
    UPS_BATTERY_PIN,
)
from schema_picture import PICTURE, draw, read_schema

DOCS: Final = Path(__file__).parents[2] / "docs" / "technik"
CHAPTERS: Final = sorted(DOCS.glob("*.md"))
COMING: Final = DOCS.parent / "handbuch" / "README.md"
"""The user manual comes with a pull request of its own; until then links to it lead nowhere."""

ROLES: Final = {Role.VIEWER: "Viewer", Role.USER: "User", Role.ADMIN: "Admin"}
RELAYS: Final = {
    Relay.HEATING: "Heizung",
    Relay.COOLING: "Kühlung",
    Relay.HUMIDIFIER: "Befeuchter",
    Relay.EXHAUST_FAN: "Abluft",
    Relay.CIRCULATION_FAN: "Umluft",
    Relay.UV: "UV-Licht",
    Relay.LIGHT: "Licht",
    Relay.DEHUMIDIFIER: "Entfeuchter",
}

CODE_BLOCK: Final = re.compile(r"^```.*?^```$", re.MULTILINE | re.DOTALL)
CODE: Final = re.compile(r"`([^`]+)`")
LINK: Final = re.compile(r"\]\(([^)\s]+)\)")
HEADING: Final = re.compile(r"^#+ (.+)$", re.MULTILINE)


def _read(name: str) -> str:
    return (DOCS / name).read_text("utf-8")


def _rows(text: str) -> Iterator[list[str]]:
    """The cells of every row of the tables in ``text``, without the lines below the heads."""
    for line in text.splitlines():
        if line.startswith("|") and not re.fullmatch(r"[|\s:-]+", line):
            yield [cell.strip() for cell in line.strip("|").split("|")]


def _first_table(section: str) -> str:
    return section[section.index("\n|") :].lstrip("\n").split("\n\n", 1)[0]


def test_every_table_and_column_of_the_database_is_explained() -> None:
    sections = dict(re.findall(r"^### (\w+)\n(.*?)(?=^#|\Z)", _read("datenbank.md"), re.M | re.S))
    explained = {
        table: sorted(
            name
            for first, *_ in list(_rows(_first_table(text)))[1:]
            for name in CODE.findall(first)
        )
        for table, text in sections.items()
    }
    schema = read_schema()
    assert explained == {
        table: sorted(column.name for column in columns) for table, columns in schema.tables.items()
    }


def test_the_picture_of_the_database_fits_the_schema() -> None:
    assert PICTURE.read_text("utf-8") == draw(read_schema()), (
        "draw it again: uv run python tests/schema_picture.py"
    )


def test_every_endpoint_is_listed_with_its_role() -> None:
    listed = {
        found[1]: role
        for first, role, *_ in (row for row in _rows(_read("schnittstellen.md")) if len(row) > 2)
        if (found := re.fullmatch(r"`([A-Z]+ /api/\S*)`", first))
    }
    endpoints = [
        (method.upper(), path)
        for path, methods in api_description()["paths"].items()
        for method in methods
    ]
    assert listed == {
        f"{method} {path}": "ohne Anmeldung"
        if (method, path) in PUBLIC_PATHS
        else ROLES[needed_role(method, path)]
        for method, path in endpoints
    }


def test_the_gpios_are_those_of_the_code() -> None:
    documented: dict[str, tuple[int, int]] = {}
    part = ""
    for cells in _rows(_read("hardware.md")):
        numbers = [int(cell) for cell in cells if cell.isdecimal()]
        if len(numbers) != 2:
            continue
        part = cells[0] or part
        wire = cells[1] if not cells[1].isdecimal() else ""
        documented[f"{part} {wire}".strip()] = (numbers[0], numbers[1])

    expected = {RELAYS[relay]: gpio for relay, gpio in RELAY_PINS.items()} | {
        "Schalter, meist ein Türkontakt": SWITCH_PIN,
        "USV: Akku schwach": UPS_BATTERY_PIN,
        "Netzwächter: Strom weg": POWER_MONITOR_PIN,
        "Summer": BUZZER_PIN,
    }
    for number, (data, clock) in SCALE_PINS.items():
        expected[f"Waage {number} (HX711) DT"] = data
        expected[f"Waage {number} (HX711) SCK"] = clock
    assert {name: documented.get(name) for name in expected} == {
        name: (gpio, HEADER_PINS[gpio]) for name, gpio in expected.items()
    }
    # the buses are set up in config.txt, not in the code; nothing may be used twice
    assert len(set(documented.values())) == len(documented)


def _anchors(markdown: Path) -> set[str]:
    """The anchors GitHub gives the headings of a file."""
    anchors = set()
    seen: Counter[str] = Counter()
    for heading in HEADING.findall(CODE_BLOCK.sub("", markdown.read_text("utf-8"))):
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        anchor = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
        anchors.add(f"{anchor}-{seen[anchor]}" if seen[anchor] else anchor)
        seen[anchor] += 1
    return anchors


@pytest.mark.parametrize("chapter", CHAPTERS, ids=lambda path: path.name)
def test_no_link_leads_nowhere(chapter: Path) -> None:
    broken = []
    for link in LINK.findall(CODE_BLOCK.sub("", chapter.read_text("utf-8"))):
        if link.startswith("https://"):
            continue
        name, _, anchor = link.partition("#")
        target = (chapter.parent / name).resolve() if name else chapter
        if target == COMING and not target.exists():
            continue
        if not target.exists() or (anchor and anchor not in _anchors(target)):
            broken.append(link)
    assert broken == []


def test_every_chapter_and_picture_is_used() -> None:
    overview = _read("README.md")
    assert [path.name for path in CHAPTERS if f"]({path.name})" not in overview] == ["README.md"]
    everything = "".join(path.read_text("utf-8") for path in CHAPTERS)
    pictures = sorted(path.name for path in (DOCS / "bilder").iterdir())
    assert [name for name in pictures if f"](bilder/{name})" not in everything] == []
