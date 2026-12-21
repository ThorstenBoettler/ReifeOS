# SPDX-License-Identifier: GPL-3.0-only
import io
import logging
import os
import sys
from pathlib import Path

import pytest

from reifeos.logsetup import (
    JournalFormatter,
    setup_logging,
    stream_is_journal,
    syslog_priority,
)


@pytest.mark.parametrize(
    ("level", "priority"),
    [
        (logging.DEBUG, 7),
        (logging.INFO, 6),
        (25, 6),  # custom level between INFO and WARNING
        (logging.WARNING, 4),
        (logging.ERROR, 3),
        (logging.CRITICAL, 2),
        (5, 7),
    ],
)
def test_syslog_priority(level: int, priority: int) -> None:
    assert syslog_priority(level) == priority


def test_journal_formatter_prefixes_every_line() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        exc_info = sys.exc_info()
    record = logging.LogRecord(
        "reifeos.test", logging.ERROR, __file__, 1, "failed", None, exc_info=exc_info
    )
    lines = JournalFormatter().format(record).splitlines()
    assert lines[0] == "<3>reifeos.test: failed"
    assert len(lines) > 2
    assert all(line.startswith("<3>") for line in lines)
    assert any("RuntimeError: boom" in line for line in lines)


def test_stream_is_journal_matches_device_and_inode(tmp_path: Path) -> None:
    with (tmp_path / "log").open("w") as stream:
        stat = os.fstat(stream.fileno())
        assert stream_is_journal(stream, {"JOURNAL_STREAM": f"{stat.st_dev}:{stat.st_ino}"})
        assert not stream_is_journal(stream, {"JOURNAL_STREAM": f"{stat.st_dev}:1"})
        assert not stream_is_journal(stream, {"JOURNAL_STREAM": "garbage"})
        assert not stream_is_journal(stream, {})


def test_stream_without_fileno_is_not_journal() -> None:
    assert not stream_is_journal(io.StringIO(), {"JOURNAL_STREAM": "1:2"})


def test_setup_logging_uses_journal_format_under_systemd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (tmp_path / "log").open("w+") as stream:
        stat = os.fstat(stream.fileno())
        monkeypatch.setenv("JOURNAL_STREAM", f"{stat.st_dev}:{stat.st_ino}")
        setup_logging("INFO", stream)
        logging.getLogger("reifeos.x").warning("careful")
        logging.getLogger("reifeos.x").debug("hidden")
        stream.seek(0)
        assert stream.read() == "<4>reifeos.x: careful\n"


def test_setup_logging_console_format_and_replaces_handlers() -> None:
    first, second = io.StringIO(), io.StringIO()
    setup_logging("DEBUG", first)
    setup_logging("DEBUG", second)
    logging.getLogger("reifeos.y").debug("hello")
    assert first.getvalue() == ""
    assert "DEBUG   reifeos.y: hello" in second.getvalue()
    assert len(logging.getLogger().handlers) == 1
