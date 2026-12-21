# SPDX-License-Identifier: GPL-3.0-only
"""Small helpers shared by the database modules."""

import json
import time

type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None


def now() -> int:
    """Current time as UTC unix seconds, the timestamp format of the database."""
    return int(time.time())


def to_json(value: object) -> str:
    """Serialize strictly: NaN/Infinity and non-JSON types raise instead of being stored."""
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def from_json(text: str) -> JsonValue:
    value: JsonValue = json.loads(text)
    return value
