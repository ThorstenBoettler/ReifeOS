# SPDX-License-Identifier: GPL-3.0-only
"""Draws the picture of the database model in ``docs/technik/datenbank.md``.

Tables, columns and references come from the real schema (every migration on an empty
database); only the place of each table is written here, in :data:`LAYOUT`. After a new
migration, in the folder ``backend``:

    uv run python tests/schema_picture.py

``test_docs_technik.py`` fails while the picture does not fit the schema.
"""

import re
import sqlite3
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Final

from reifeos.db.migrate import migrate

PICTURE: Final = Path(__file__).parents[2] / "docs" / "technik" / "bilder" / "datenbankmodell.svg"

GROUPS: Final = {
    "Reifeprogramme": "#8A2E3B",
    "Verlauf": "#1F6EA8",
    "Timelapse": "#B86E12",
    "Einstellungen": "#1E7A33",
    "Benutzer": "#6A4CE2",
}
LAYOUT: Final = (
    {
        "programs": "Reifeprogramme",
        "program_phases": "Reifeprogramme",
        "languages": "Einstellungen",
    },
    {
        "program_runs": "Reifeprogramme",
        "timelapses": "Timelapse",
        "timelapse_pictures": "Timelapse",
    },
    {"measurements": "Verlauf", "relay_changes": "Verlauf", "calibrations": "Einstellungen"},
    {"events": "Verlauf", "settings": "Einstellungen", "users": "Benutzer", "sessions": "Benutzer"},
)
"""The columns of the picture from left to right, each with its tables from top to bottom
and the group they belong to."""

MARGIN: Final = 24
TOP: Final = 84
WIDTH: Final = 244
GAP_X: Final = 52
GAP_Y: Final = 44
HEAD: Final = 32
ROW: Final = 21
FOOT: Final = 8

STYLE: Final = """\
    text { font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
    .grund { fill: #E7ECE6; }
    .tabelle { fill: #F8FAF6; stroke: #B9C4BD; }
    .name { font-size: 15px; font-weight: 650; fill: #FFFFFF; }
    .spalte { font-size: 13px; fill: #1D2A28; }
    .schluessel { font-size: 13px; font-weight: 700; fill: #1D2A28; }
    .typ { font-size: 11.5px; fill: #53635F; }
    .titel { font-size: 17px; font-weight: 700; fill: #1D2A28; }
    .legende { font-size: 13px; fill: #53635F; }
    .bezug { fill: none; stroke: #1D2A28; stroke-width: 1.6; }
    .lose { stroke-dasharray: 5 4; }
    .anzahl { font-size: 13px; font-weight: 700; fill: #1D2A28; }"""


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: str
    key: bool
    refers_to: str | None


@dataclass(frozen=True, slots=True)
class Reference:
    child: str
    column: str
    parent: str
    cascade: bool
    """The row goes with the one it refers to; otherwise the reference becomes empty."""


@dataclass(frozen=True, slots=True)
class Schema:
    tables: dict[str, list[Column]]
    references: list[Reference]


def read_schema() -> Schema:
    """The schema this version of ReifeOS creates."""
    conn = sqlite3.connect(":memory:", autocommit=True)
    try:
        migrate(conn)
        rows = conn.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        tables = {}
        references = []
        for table, sql in rows:
            found = [
                Reference(table, column, parent, on_delete == "CASCADE")
                for _, _, parent, column, _, _, on_delete, _ in conn.execute(
                    f"PRAGMA foreign_key_list({table})"
                )
            ]
            references += found
            parents = {reference.column: reference.parent for reference in found}
            json = set(re.findall(r"json_\w+\((\w+)\)", sql))
            tables[table] = [
                Column(name, "JSON" if name in json else kind, key > 0, parents.get(name))
                for _, name, kind, _, _, key in conn.execute(f"PRAGMA table_info({table})")
            ]
        return Schema(tables, references)
    finally:
        conn.close()


def draw(schema: Schema) -> str:
    placed = [table for column in LAYOUT for table in column]
    if sorted(placed) != sorted(schema.tables):
        different = ", ".join(sorted(set(placed) ^ set(schema.tables)))
        raise ValueError(f"LAYOUT does not fit the schema: {different}")

    corners: dict[str, tuple[int, int]] = {}
    height = 0
    for number, column in enumerate(LAYOUT):
        y = TOP
        for table in column:
            corners[table] = (MARGIN + number * (WIDTH + GAP_X), y)
            y += _height(schema.tables[table]) + GAP_Y
        height = max(height, y - GAP_Y + MARGIN)
    width = 2 * MARGIN + len(LAYOUT) * WIDTH + (len(LAYOUT) - 1) * GAP_X

    parts = [_legend()]
    parts += [_line(schema, corners, reference) for reference in schema.references]
    for column in LAYOUT:
        for table, group in column.items():
            parts.append(_table(table, schema.tables[table], corners[table], GROUPS[group]))
    body = "\n".join(parts)
    return f"""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" \
height="{height}" role="img" aria-labelledby="titel beschreibung">
  <!-- drawn by backend/tests/schema_picture.py, do not edit -->
  <title id="titel">Datenbankmodell von ReifeOS</title>
  <desc id="beschreibung">Alle Tabellen mit Spalten, Typen und Bezügen. Was die Spalten \
bedeuten, steht im Kapitel Datenbank.</desc>
  <style>
{STYLE}
  </style>
  <rect class="grund" width="{width}" height="{height}"/>
{body}
</svg>
"""


def _height(columns: list[Column]) -> int:
    return HEAD + len(columns) * ROW + FOOT


def _legend() -> str:
    parts = [f'  <text class="titel" x="{MARGIN}" y="38">Datenbankmodell</text>']
    x = MARGIN
    for group, color in GROUPS.items():
        parts.append(f'  <rect x="{x}" y="52" width="13" height="13" rx="3" fill="{color}"/>')
        parts.append(f'  <text class="legende" x="{x + 20}" y="63">{group}</text>')
        x += 42 + 8 * len(group)
    for text, css, length in (
        ("wird mit gelöscht", "bezug", 170),
        ("Bezug wird leer", "bezug lose", 0),
    ):
        parts.append(f'  <path class="{css}" d="M{x + 40} 59h34"/>')
        parts.append(f'  <text class="legende" x="{x + 82}" y="63">{text}</text>')
        x += length
    return "\n".join(parts)


def _table(name: str, columns: list[Column], corner: tuple[int, int], color: str) -> str:
    x, y = corner
    parts = [
        f'  <g id="{name}">',
        f'    <rect class="tabelle" x="{x}" y="{y}" width="{WIDTH}" '
        f'height="{_height(columns)}" rx="8"/>',
        f'    <path fill="{color}" d="M{x} {y + HEAD - 4}v-{HEAD - 12}a8 8 0 0 1 8-8'
        f'h{WIDTH - 16}a8 8 0 0 1 8 8v{HEAD - 12}z"/>',
        f'    <text class="name" x="{x + 12}" y="{y + 20}">{name}</text>',
    ]
    for number, column in enumerate(columns):
        line = y + HEAD + number * ROW + 15
        marks = "PK " * column.key + "FK " * (column.refers_to is not None)
        css = "schluessel" if column.key else "spalte"
        parts.append(f'    <text class="{css}" x="{x + 12}" y="{line}">{column.name}</text>')
        parts.append(
            f'    <text class="typ" x="{x + WIDTH - 12}" y="{line}" text-anchor="end">'
            f"{escape(marks + column.type)}</text>"
        )
    parts.append("  </g>")
    return "\n".join(parts)


def _line(schema: Schema, corners: dict[str, tuple[int, int]], reference: Reference) -> str:
    """From the row that is referred to (1) to those that refer to it (n)."""
    (x1, y1), (x2, y2) = corners[reference.parent], corners[reference.child]
    if x1 == x2:  # below each other, with nothing in between
        x, start = x1 + WIDTH // 2, y1 + _height(schema.tables[reference.parent])
        path = f"M{x} {start}V{y2}"
        one, many = (x + 8, start + 16), (x + 8, y2 - 7)
    else:  # beside each other
        names = [column.name for column in schema.tables[reference.child]]
        start_x, start = x1 + WIDTH, y1 + HEAD + ROW // 2
        end = y2 + HEAD + names.index(reference.column) * ROW + ROW // 2
        path = f"M{start_x} {start}H{start_x + GAP_X // 2}V{end}H{x2}"
        one, many = (start_x + 7, start - 6), (x2 - 15, end - 6)
    css = "bezug" if reference.cascade else "bezug lose"
    return "\n".join(
        (
            f'  <path class="{css}" d="{path}"/>',
            f'  <text class="anzahl" x="{one[0]}" y="{one[1]}">1</text>',
            f'  <text class="anzahl" x="{many[0]}" y="{many[1]}">n</text>',
        )
    )


def main() -> None:
    PICTURE.write_text(draw(read_schema()), encoding="utf-8")


if __name__ == "__main__":
    main()
