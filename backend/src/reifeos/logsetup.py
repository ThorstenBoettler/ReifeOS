# SPDX-License-Identifier: GPL-3.0-only
"""Logging setup.

Under systemd, stderr is connected to the journal. Each line then gets a syslog
priority prefix such as ``<4>`` so that ``journalctl -p warning`` works, and no
timestamp, because the journal adds its own. Outside systemd (development, tests) a
normal human-readable format with timestamps is used.

No dependency on python-systemd is needed for this.

The lines are in the system language (:func:`use_language`, a setting since 0.18.0); with an
uploaded language (:mod:`reifeos.languages`), which has no texts for the log, in English. In the
code a line is English; its German is in :mod:`reifeos.logtexts`. The values in it are the
other way round: what went wrong is a German text of the service, its English is in
:mod:`reifeos.translate`. Libraries and tracebacks write English in both languages.
"""

import contextlib
import json
import logging
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Final, Literal, TextIO, override

from reifeos.logtexts import GERMAN, WORDS
from reifeos.translate import Language, phrase_text

# logging level -> syslog priority (see sd-daemon(3))
_SYSLOG_PRIORITY = {
    logging.CRITICAL: 2,
    logging.ERROR: 3,
    logging.WARNING: 4,
    logging.INFO: 6,
    logging.DEBUG: 7,
}

CONSOLE_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
JOURNAL_FORMAT = "%(name)s: %(message)s"


def syslog_priority(levelno: int) -> int:
    """Map a logging level (including custom ones) to a syslog priority."""
    for level, priority in sorted(_SYSLOG_PRIORITY.items(), reverse=True):
        if levelno >= level:
            return priority
    return 7


_CONVERSION: Final = re.compile(r"%%|%[-+ #0]*\d*(?:\.\d+)?([a-zA-Z])")
"""One value in a %-template, its letter says what is made of it; or a percent sign."""


def _conversions(template: str) -> list[str]:
    return [match[1] for match in _CONVERSION.finditer(template) if match[1]]


EVENT: Final = "Event %s: %s %s"
"""The line of an event: its kind, its text and its data."""
type LogLanguage = Literal["de", "en"]
_language: LogLanguage = "de"


def language() -> LogLanguage:
    """The system language, in which this process writes its log."""
    return _language


def use_language(new: Language) -> None:
    """Write the log in this language from now on, in English for an uploaded one."""
    global _language
    _language = "de" if new == "de" else "en"


def stored_language(database: Path) -> LogLanguage:
    """The system language as the settings have it, before the service opens its database.

    German if there is none yet, or if the database cannot be read: that is for the service
    to report, not for the first line of the log.
    """
    uri = f"{database.resolve().as_uri()}?mode=ro"
    with (
        contextlib.suppress(sqlite3.Error, ValueError, TypeError, KeyError),
        contextlib.closing(sqlite3.connect(uri, uri=True)) as conn,
    ):
        row = conn.execute("SELECT value FROM settings WHERE key = 'system'").fetchone()
        if row is not None and json.loads(row[0])["language"] != "de":
            return "en"
    return "de"


def _german(template: str, args: tuple[object, ...]) -> str:
    german = GERMAN.get(template, template)
    if not args:
        return german
    values = iter(args)

    def fill(conversion: re.Match[str]) -> str:
        kind = conversion[1]
        if not kind:  # a percent sign
            return "%"
        value = next(values)
        if kind == "t":  # a value with a German word, or several of them
            return ", ".join(WORDS.get(word, word) for word in str(value).split(", "))
        text = conversion[0] % (value,)
        return text.replace(".", ",") if kind in "fg" else text

    return _CONVERSION.sub(fill, german)


def _in_english(value: object, kind: str) -> object:
    if isinstance(value, str | Exception):
        return phrase_text(str(value), kind)
    if isinstance(value, dict):  # the data of an event
        return {key: _in_english(item, kind) for key, item in value.items()}
    return value


def _english(template: str, args: tuple[object, ...]) -> str:
    about = str(args[0]) if template == EVENT else ""  # its text is one of this kind
    values = [
        _in_english(arg, about) if kind == "s" else arg
        for kind, arg in zip(_conversions(template), args, strict=True)
    ]
    return template % tuple(values)


def message_text(record: logging.LogRecord) -> str:
    """The message of a record in the system language."""
    template, args = str(record.msg), record.args or ()
    if not isinstance(args, tuple):  # logging takes a single dictionary out of the tuple
        args = (args,)
    try:
        if _language == "de":
            return _german(template, args)
        return _english(template, args) if args else template
    except Exception:  # better as the code has it than not at all
        return record.getMessage()


class TextFormatter(logging.Formatter):
    """Writes the message in the system language."""

    @override
    def format(self, record: logging.LogRecord) -> str:
        if record.name.partition(".")[0] == "reifeos":
            record = logging.makeLogRecord(record.__dict__)  # other handlers keep theirs
            record.msg, record.args = message_text(record), None
        return super().format(record)


class JournalFormatter(TextFormatter):
    """Prefix every line of a record with its syslog priority.

    Prefixing every line keeps multi-line messages such as tracebacks at the right
    priority instead of letting the journal file the continuation lines under INFO.
    """

    def __init__(self) -> None:
        super().__init__(JOURNAL_FORMAT)

    @override
    def format(self, record: logging.LogRecord) -> str:
        prefix = f"<{syslog_priority(record.levelno)}>"
        return "\n".join(prefix + line for line in super().format(record).splitlines())


def stream_is_journal(stream: TextIO, environ: dict[str, str] | None = None) -> bool:
    """Whether ``stream`` is connected to the systemd journal.

    systemd sets ``JOURNAL_STREAM=<device>:<inode>`` for the stream it connected; the
    check compares that with the actual file behind ``stream``.
    """
    value = (os.environ if environ is None else environ).get("JOURNAL_STREAM", "")
    try:
        device, inode = (int(part) for part in value.split(":"))
        stat = os.fstat(stream.fileno())
    except (ValueError, OSError):
        return False
    return (stat.st_dev, stat.st_ino) == (device, inode)


def setup_logging(level: str = "INFO", stream: TextIO | None = None) -> None:
    """Configure the root logger. Safe to call more than once."""
    target = sys.stderr if stream is None else stream
    handler = logging.StreamHandler(target)
    if stream_is_journal(target):
        handler.setFormatter(JournalFormatter())
    else:
        handler.setFormatter(TextFormatter(CONSOLE_FORMAT))

    root = logging.getLogger()
    for old in root.handlers[:]:
        root.removeHandler(old)
        old.close()
    root.addHandler(handler)
    root.setLevel(level)
    logging.captureWarnings(True)
