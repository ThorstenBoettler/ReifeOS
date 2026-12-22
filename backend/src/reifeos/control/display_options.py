# SPDX-License-Identifier: GPL-3.0-only
"""How bright the cabinet display is and when it goes dark, kept in the database.

Only ReifeOS' own pages use it (:mod:`reifeos.display_pages`); Pi-Ager's display keeps the
brightness in its own memory. The person changes both on the display itself.
"""

import sqlite3
from typing import Final

from reifeos.db import settings
from reifeos.db._common import JsonValue
from reifeos.hardware.interfaces import DisplayOptions

OPTIONS_KEY: Final = "display"
BRIGHTNESS_MIN: Final = 10
"""Darker than that, nobody finds the button to make it brighter again."""


def load(conn: sqlite3.Connection) -> DisplayOptions:
    """The stored options; whatever is missing or makes no sense has its default."""
    stored = settings.get(conn, OPTIONS_KEY, None)
    if not isinstance(stored, dict):
        return DisplayOptions()
    default = DisplayOptions()
    brightness, dark = stored.get("brightness"), stored.get("dark_after_s")
    return DisplayOptions(
        brightness=min(max(brightness, BRIGHTNESS_MIN), 100)
        if isinstance(brightness, int) and not isinstance(brightness, bool)
        else default.brightness,
        dark_after_s=max(dark, 0)
        if isinstance(dark, int) and not isinstance(dark, bool)
        else default.dark_after_s,
    )


def save(conn: sqlite3.Connection, options: DisplayOptions) -> None:
    value: dict[str, JsonValue] = {
        "brightness": options.brightness,
        "dark_after_s": options.dark_after_s,
    }
    settings.save(conn, {OPTIONS_KEY: value})
