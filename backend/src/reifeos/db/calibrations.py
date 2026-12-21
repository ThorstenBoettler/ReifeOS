# SPDX-License-Identifier: GPL-3.0-only
"""Calibration parameters per device (``scale_1``, ``meat_probe_3``, ...)."""

import sqlite3

from reifeos.db._common import JsonValue, from_json, now, to_json


def save(
    conn: sqlite3.Connection, device: str, value: dict[str, JsonValue], ts: int | None = None
) -> None:
    conn.execute(
        "INSERT INTO calibrations (device, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT (device) DO UPDATE "
        "SET value = excluded.value, updated_at = excluded.updated_at",
        (device, to_json(value), now() if ts is None else ts),
    )


def _decode(device: str, text: str) -> dict[str, JsonValue]:
    value = from_json(text)
    if not isinstance(value, dict):
        raise ValueError(f"calibration of {device!r} is not a JSON object")
    return value


def get(conn: sqlite3.Connection, device: str) -> dict[str, JsonValue] | None:
    row = conn.execute("SELECT value FROM calibrations WHERE device = ?", (device,)).fetchone()
    return None if row is None else _decode(device, row["value"])


def get_all(conn: sqlite3.Connection) -> dict[str, dict[str, JsonValue]]:
    rows = conn.execute("SELECT device, value FROM calibrations ORDER BY device").fetchall()
    return {row["device"]: _decode(row["device"], row["value"]) for row in rows}


def delete(conn: sqlite3.Connection, device: str) -> bool:
    """Remove the calibration of ``device``; ``True`` if there was one."""
    return conn.execute("DELETE FROM calibrations WHERE device = ?", (device,)).rowcount > 0
