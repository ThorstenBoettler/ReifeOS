# SPDX-License-Identifier: GPL-3.0-only
"""What the service and the system helper send each other (step 3.5).

One request per connection, as one line of JSON, file descriptors (at most
:data:`MAX_FDS`) along with its first bytes:

    {"action": "wifi.connect", "args": {"ssid": "...", ...}}

and one line back:

    {"ok": true, "result": ...}
    {"ok": false, "kind": "invalid", "error": "Text auf Deutsch"}

``kind`` says why it failed (:class:`Kind`). Some actions answer before they are done,
because what they do cuts the connection of the browser (switching the WLAN, a restart);
what happened then shows up in the status later.
"""

import json
from enum import StrEnum
from typing import Any, Final

SOCKET_PATH: Final = "/run/reifeos-helper.sock"
MAX_MESSAGE: Final = 64 * 1024
"""Bytes of one request or answer at most."""
MAX_FDS: Final = 1


class Kind(StrEnum):
    INVALID = "invalid"
    """An argument is not allowed; nothing was done."""
    CONFLICT = "conflict"
    """Not possible right now (the clock is set from the internet, for example)."""
    FAILED = "failed"
    """Tried, but the system said no; the text says what it said."""
    UNKNOWN = "unknown"
    """No such action."""


class HelperError(Exception):
    """An action did not work; ``str()`` is the reason in German."""

    def __init__(self, message: str, kind: Kind = Kind.FAILED) -> None:
        super().__init__(message)
        self.kind = kind


class InvalidRequestError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, Kind.INVALID)


def encode(message: dict[str, Any]) -> bytes:
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    if len(data) > MAX_MESSAGE:
        raise ValueError(f"message longer than {MAX_MESSAGE} bytes")
    return data


def decode(data: bytes) -> dict[str, Any]:
    """One message; raises :class:`ValueError` if it is none."""
    message = json.loads(data)
    if not isinstance(message, dict):
        raise ValueError("not a JSON object")
    return message
