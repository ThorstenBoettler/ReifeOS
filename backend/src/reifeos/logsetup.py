# SPDX-License-Identifier: GPL-3.0-only
"""Logging setup.

Under systemd, stderr is connected to the journal. Each line then gets a syslog
priority prefix such as ``<4>`` so that ``journalctl -p warning`` works, and no
timestamp, because the journal adds its own. Outside systemd (development, tests) a
normal human-readable format with timestamps is used.

No dependency on python-systemd is needed for this.
"""

import logging
import os
import sys
from typing import TextIO, override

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


class JournalFormatter(logging.Formatter):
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
        handler.setFormatter(logging.Formatter(CONSOLE_FORMAT))

    root = logging.getLogger()
    for old in root.handlers[:]:
        root.removeHandler(old)
        old.close()
    root.addHandler(handler)
    root.setLevel(level)
    logging.captureWarnings(True)
