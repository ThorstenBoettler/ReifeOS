# SPDX-License-Identifier: GPL-3.0-only
"""The checks of every argument of the system helper (step 3.5).

The helper runs as root, so it checks what it gets itself, even though the API checked
it before: these functions are used on both sides, the messages are the same. Each one
returns the value as the helper uses it or raises :class:`InvalidRequestError` with the
reason in German.
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from reifeos.helper.protocol import InvalidRequestError

SSID_MAX_BYTES: Final = 32
PASSWORD_MIN: Final = 8
PASSWORD_MAX: Final = 63
"""A WPA passphrase; 64 hexadecimal digits are the key itself and allowed too."""
COUNTRY_CODES_FILE: Final = Path("/usr/share/zoneinfo/iso3166.tab")
ZONEINFO_DIR: Final = Path("/usr/share/zoneinfo")
TIMESTAMP_MIN: Final = 1704067200
"""2024-01-01 00:00 UTC: an older time is a mistake."""
TIMESTAMP_MAX: Final = 4102444800
"""2100-01-01 00:00 UTC."""
KEEP_MAX: Final = 100

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_HEX_KEY = re.compile(r"[0-9a-fA-F]{64}")
_PASSPHRASE = re.compile(r"[\x20-\x7e]*")
_COUNTRY = re.compile(r"[A-Z]{2}")
_SHARE = re.compile(
    r"(?P<host>\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?):(?P<path>/.*)"
)
_BACKUP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}")

MOUNT_FLAGS: Final = frozenset(
    {
        "soft",
        "softerr",
        "hard",
        "nolock",
        "lock",
        "noatime",
        "relatime",
        "nodiratime",
        "intr",
        "nointr",
        "noac",
        "sync",
        "async",
        "tcp",
        "udp",
        "rw",
        "nosuid",
        "nodev",
        "noexec",
    }
)
"""Options without a value that a share may need. ``nosuid``, ``nodev`` and ``noexec``
are always added, ``suid``, ``dev`` and ``exec`` are not allowed."""
MOUNT_CHOICES: Final[Mapping[str, frozenset[str]]] = {
    "nfsvers": frozenset({"3", "4", "4.0", "4.1", "4.2"}),
    "vers": frozenset({"3", "4", "4.0", "4.1", "4.2"}),
    "proto": frozenset({"tcp", "tcp6", "udp", "udp6"}),
    "mountproto": frozenset({"tcp", "tcp6", "udp", "udp6"}),
    "sec": frozenset({"sys", "none", "krb5", "krb5i", "krb5p"}),
}
MOUNT_NUMBERS: Final[Mapping[str, tuple[int, int]]] = {
    "port": (0, 65535),
    "mountport": (0, 65535),
    "timeo": (1, 6000),
    "retrans": (0, 100),
    "rsize": (1024, 1048576),
    "wsize": (1024, 1048576),
    "actimeo": (0, 3600),
}


def _text(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise InvalidRequestError(f"{what} fehlt oder ist kein Text.")
    return value


def flag(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidRequestError(f"{what} muss true oder false sein.")
    return value


def ssid(value: object) -> str:
    name = _text(value, "Der WLAN-Name")
    if not name or len(name.encode()) > SSID_MAX_BYTES:
        raise InvalidRequestError(f"Ein WLAN-Name hat 1 bis {SSID_MAX_BYTES} Bytes.")
    if _CONTROL.search(name):
        raise InvalidRequestError("Der WLAN-Name enthält Steuerzeichen.")
    return name


def wifi_password(value: object) -> str:
    password = _text(value, "Das WLAN-Passwort")
    if _HEX_KEY.fullmatch(password):
        return password
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise InvalidRequestError(
            f"Das WLAN-Passwort braucht {PASSWORD_MIN} bis {PASSWORD_MAX} Zeichen."
        )
    if not _PASSPHRASE.fullmatch(password):
        raise InvalidRequestError(
            "Das WLAN-Passwort darf nur Buchstaben ohne Umlaute, Ziffern, Leerzeichen und "
            "die üblichen Sonderzeichen enthalten."
        )
    return password


def country(value: object, codes_file: Path = COUNTRY_CODES_FILE) -> str:
    """A WLAN country as ISO 3166 code (``DE``); checked against the list if there is one."""
    code = _text(value, "Das Land")
    if not _COUNTRY.fullmatch(code):
        raise InvalidRequestError("Das Land ist ein Code aus zwei Großbuchstaben, zum Beispiel DE.")
    try:
        lines = codes_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return code
    if not any(line.startswith(code + "\t") for line in lines):
        raise InvalidRequestError(f"{code} ist kein Ländercode nach ISO 3166.")
    return code


def connection_name(value: object) -> str:
    name = _text(value, "Der Name der Verbindung")
    if not name or len(name) > 255 or _CONTROL.search(name):
        raise InvalidRequestError("Den Namen der Verbindung gibt es so nicht.")
    return name


def share(value: object) -> str:
    """An NFS share as ``host:/path``, the host as name or IP address."""
    text = _text(value, "Die NFS-Freigabe")
    match = _SHARE.fullmatch(text)
    if match is None or _CONTROL.search(text) or "," in text:
        raise InvalidRequestError(
            "Die NFS-Freigabe sieht aus wie Adresse:/Pfad, zum Beispiel "
            "192.168.1.10:/volume1/backup."
        )
    return text


def mount_options(value: object) -> list[str]:
    """Comma separated NFS mount options, each from a fixed list."""
    text = _text(value, "Die Mount-Optionen")
    options = []
    for option in (part.strip() for part in text.split(",")):
        if not option:
            continue
        name, has_value, setting = option.partition("=")
        if not has_value:
            if name not in MOUNT_FLAGS:
                raise InvalidRequestError(f"Die Mount-Option „{option}“ ist nicht erlaubt.")
        elif name in MOUNT_CHOICES:
            if setting not in MOUNT_CHOICES[name]:
                choices = ", ".join(sorted(MOUNT_CHOICES[name]))
                raise InvalidRequestError(f"{name} kann sein: {choices}.")
        elif name in MOUNT_NUMBERS:
            low, high = MOUNT_NUMBERS[name]
            if not setting.isdigit() or not low <= int(setting) <= high:
                raise InvalidRequestError(f"{name} ist eine Zahl von {low} bis {high}.")
        else:
            raise InvalidRequestError(f"Die Mount-Option „{option}“ ist nicht erlaubt.")
        options.append(option)
    return options


def backup_name(value: object) -> str:
    name = _text(value, "Der Name des Backups")
    if not _BACKUP_NAME.fullmatch(name):
        raise InvalidRequestError(
            "Der Name des Backups hat bis zu 64 Zeichen: Buchstaben ohne Umlaute, Ziffern, "
            "Punkt, Minus und Unterstrich, vorne kein Satzzeichen."
        )
    return name


def keep(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= KEEP_MAX:
        raise InvalidRequestError(f"Aufheben lassen sich 1 bis {KEEP_MAX} Backups.")
    return value


def size(value: object) -> int:
    """The size of a file to store, in bytes."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidRequestError("Die Größe der Datei fehlt.")
    return value


def zone(value: object, zoneinfo_dir: Path = ZONEINFO_DIR) -> str:
    """A time zone like ``Europe/Berlin`` that the system knows."""
    name = _text(value, "Die Zeitzone")
    if not _ZONE.fullmatch(name) or not (zoneinfo_dir / name).is_file():
        raise InvalidRequestError(f"Die Zeitzone „{name}“ gibt es nicht.")
    return name


def timestamp(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRequestError("Die Zeit fehlt (Unix-Sekunden).")
    if not TIMESTAMP_MIN <= value < TIMESTAMP_MAX:
        raise InvalidRequestError("Die Zeit muss zwischen 2024 und 2100 liegen.")
    return value
