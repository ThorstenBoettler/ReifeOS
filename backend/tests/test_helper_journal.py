# SPDX-License-Identifier: GPL-3.0-only
"""The newest lines of the service's log for the browser (step 4.7)."""

import json

import pytest

from fakesystem import FakeSystem
from reifeos.helper.journal import MAX_TEXT, Journal, newest
from reifeos.helper.protocol import HelperError, InvalidRequestError, encode

LINES = (
    "2026-12-22T21:30:00+01:00 reifeos[612]: Regelung gestartet\n"
    "2026-12-22T21:30:10+01:00 reifeos[612]: Kühlung an\n"
)


def test_reads_the_service_log() -> None:
    fake = FakeSystem().on("journalctl", stdout=LINES)
    result = Journal(fake).read({"unit": "reifeos", "lines": 50}, []).result
    assert result == {
        "unit": "reifeos",
        "lines": LINES.splitlines(),
        "truncated": False,
    }
    assert fake.calls == [
        [
            "journalctl",
            "--unit",
            "reifeos.service",
            "--lines",
            "50",
            "--output",
            "short-iso",
            "--no-hostname",
            "--no-pager",
            "--quiet",
        ]
    ]


def test_only_warnings_of_the_helper() -> None:
    fake = FakeSystem().on("journalctl", stdout="")
    result = Journal(fake).read({"unit": "helper", "warnings": True}, []).result
    assert result["lines"] == []
    command = fake.ran("journalctl")[0]
    assert command[2] == "reifeos-helper.service"
    assert command[4] == "200"
    assert command[-2:] == ["--priority", "warning"]


@pytest.mark.parametrize(
    "args",
    [
        {"unit": "ssh"},
        {"unit": "reifeos.service"},
        {},
        {"unit": "reifeos", "lines": 0},
        {"unit": "reifeos", "lines": 501},
        {"unit": "reifeos", "lines": True},
        {"unit": "reifeos", "lines": "10"},
        {"unit": "reifeos", "warnings": "ja"},
    ],
)
def test_reads_nothing_else(args: dict[str, object]) -> None:
    fake = FakeSystem().on("journalctl")
    with pytest.raises(InvalidRequestError):
        Journal(fake).read(args, [])
    assert fake.calls == []


def test_says_why_journalctl_failed() -> None:
    fake = FakeSystem().on("journalctl", returncode=1, stderr="Failed to open journal\n")
    with pytest.raises(HelperError, match="journalctl meldet: Failed to open journal"):
        Journal(fake).read({"unit": "reifeos"}, [])


def test_keeps_the_newest_lines_that_fit_into_one_answer() -> None:
    lines = [f'{n:04d} „{"ä" * 150}“ "quoted"' for n in range(500)]
    kept, truncated = newest(lines)
    assert truncated
    assert kept == lines[-len(kept) :]
    assert len(json.dumps(kept, ensure_ascii=False, separators=(",", ":")).encode()) <= MAX_TEXT
    fake = FakeSystem().on("journalctl", stdout="\n".join(lines))
    outcome = Journal(fake).read({"unit": "reifeos", "lines": 500}, [])
    encode({"ok": True, "result": outcome.result})  # fits into one message
    assert newest(["a", "b"]) == (["a", "b"], False)
