# SPDX-License-Identifier: GPL-3.0-only
"""The log of the service in the system language (``reifeos.logsetup``, ``logtexts``)."""

import ast
import io
import logging
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

import reifeos
from reifeos.db.migrate import migrate
from reifeos.hardware import Relay
from reifeos.logsetup import (
    EVENT,
    JournalFormatter,
    language,
    message_text,
    setup_logging,
    stored_language,
    use_language,
)
from reifeos.logtexts import GERMAN, WORDS
from reifeos.notify.channels import Channel
from reifeos.report.data import SENSOR_NAMES
from reifeos.translate import Language

SOURCE = Path(reifeos.__file__).parent
LEVELS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
CONVERSION = re.compile(r"%%|%([-+ #0]*\d*(?:\.\d+)?[a-zA-Z])")


def lines_of_the_code() -> Iterator[tuple[str, str]]:
    """Every template a logger gets, with where it stands."""
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in LEVELS
                and ast.unparse(node.func.value) == "logger"
            ):
                continue
            template = node.args[1 if node.func.attr == "log" else 0]
            where = f"{path.relative_to(SOURCE)}:{node.lineno}"
            if isinstance(template, ast.Name) and template.id == "EVENT":
                yield where, EVENT
                continue
            assert isinstance(template, ast.Constant), f"{where}: write the text as it is"
            yield where, str(template.value)


def test_every_logger_is_called_where_it_stands() -> None:
    """``log = logger.info if new else logger.debug`` hides its line from the search:
    ``logger.log(level, ...)`` does the same."""
    hidden = []
    for path in sorted(SOURCE.rglob("*.py")):
        nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"))))
        called = {id(node.func) for node in nodes if isinstance(node, ast.Call)}
        hidden += [
            f"{path.relative_to(SOURCE)}:{node.lineno}"
            for node in nodes
            if isinstance(node, ast.Attribute)
            and ast.unparse(node.value) == "logger"
            and node.attr in LEVELS
            and id(node) not in called
        ]
    assert hidden == []


def test_every_line_has_its_german() -> None:
    """A new or changed line of the log needs its German in reifeos/logtexts.py."""
    lines = list(lines_of_the_code())
    assert len(lines) > 180  # the search still finds them
    missing = [
        f"{where} {template}"
        for where, template in lines
        if template not in GERMAN and re.search(r"[^\W\d_]", CONVERSION.sub("", template))
    ]
    assert missing == []
    unused = set(GERMAN) - {template for _, template in lines}
    assert unused == set()


@pytest.mark.parametrize(("english", "german"), GERMAN.items())
def test_the_german_takes_the_same_values(english: str, german: str) -> None:
    kinds = CONVERSION.findall(german)
    assert ["s" if kind == "t" else kind for kind in kinds] == CONVERSION.findall(english)
    assert german.count("%%") == english.count("%%")


def test_the_words_for_relays_sensors_and_channels() -> None:
    assert {str(relay) for relay in Relay} <= WORDS.keys()
    assert {str(channel) for channel in Channel} <= WORDS.keys()
    for sensor, name in SENSOR_NAMES.items():
        assert WORDS[sensor] == name


def record(template: str, *args: object, name: str = "reifeos.x") -> logging.LogRecord:
    return logging.LogRecord(name, logging.INFO, __file__, 1, template, args, None)


GONE = OSError(2, "No such file or directory")
LINES = [
    (
        ("Relay %s %s (%s)", Relay.COOLING, "on", "control"),
        "Relais Kühlung an (Regelung)",
        "Relay cooling on (control)",
    ),
    (
        (
            EVENT,
            "program_phase",
            "Reifeprogramm „Salami“: Phase 2 von 3 (48 h). Neue Werte: 14,0 °C (vorher 15,0 °C)",
            {"run": 3},
        ),
        "Ereignis program_phase: Reifeprogramm „Salami“: Phase 2 von 3 (48 h). Neue Werte: "
        "14,0 °C (vorher 15,0 °C) {'run': 3}",
        "Event program_phase: Curing program “Salami”: phase 2 of 3 (48 h). New values: "
        "14.0 °C (was 15.0 °C) {'run': 3}",
    ),
    (
        ("Reading %s failed: %s", "climate_external", "Der Bluetooth-Dienst antwortet nicht."),
        "Außensensor nicht lesbar: Der Bluetooth-Dienst antwortet nicht.",
        "Reading climate_external failed: The Bluetooth service does not answer.",
    ),
    (
        ("Message %s not sent on %s (attempt %d of %d): %s", "power_failed", "email", 1, 3, GONE),
        "Nachricht power_failed nicht verschickt über E-Mail (Versuch 1 von 3): "
        "[Errno 2] No such file or directory",
        "Message power_failed not sent on email (attempt 1 of 3): "
        "[Errno 2] No such file or directory",
    ),
    (
        ("Notifications: %s", "email, webpush"),
        "Benachrichtigungen: E-Mail, Browser-Push",
        "Notifications: email, webpush",
    ),
    (("Uploaded: %d %%", 40), "Übertragen: 40 %", "Uploaded: 40 %"),
    (
        ("Webcam %s busy, trying again in %.1f s", "/dev/video0", 0.5),
        "Webcam /dev/video0 ist belegt, neuer Versuch in 0,5 s",
        "Webcam /dev/video0 busy, trying again in 0.5 s",
    ),
    (("ReifeOS ready",), "ReifeOS ist bereit", "ReifeOS ready"),
    # names stay as people typed them
    (
        ("Timelapse %r deleted (%d pictures)", "E-Mail", 3),
        "Timelapse 'E-Mail' gelöscht (3 Bilder)",
        "Timelapse 'E-Mail' deleted (3 pictures)",
    ),
    (("Login of %s from %s", "light", "::1"), "Anmeldung von light, Adresse ::1", None),
    # nobody translated it, or it does not fit: as the code has it
    (("Something %s", "new"), "Something new", "Something new"),
    (("100% sure",), "100% sure", "100% sure"),
]


@pytest.mark.parametrize(("line", "german", "english"), LINES)
def test_a_line_in_both_languages(
    line: tuple[str, object], german: str, english: str | None
) -> None:
    use_language("de")
    assert message_text(record(*line)) == german
    use_language("en")
    if english is not None:
        assert message_text(record(*line)) == english


def test_a_dictionary_alone_is_a_value_too() -> None:
    # logging takes it out of the tuple
    assert message_text(record("Timelapse settings: %s", {"on": 1})) == (
        "Timelapse-Einstellungen: {'on': 1}"
    )


def test_the_log_changes_its_language_while_it_runs() -> None:
    stream = io.StringIO()
    setup_logging("INFO", stream)
    log = logging.getLogger("reifeos.service")
    log.info("ReifeOS ready")
    use_language("en")
    log.info("ReifeOS ready")
    logging.getLogger("uvicorn").warning("ReifeOS ready")  # not ours
    use_language("de")
    logging.getLogger("uvicorn").warning("ReifeOS ready")
    texts = [line.partition(": ")[2] for line in stream.getvalue().splitlines()]
    assert texts == ["ReifeOS ist bereit", "ReifeOS ready", "ReifeOS ready", "ReifeOS ready"]


def test_other_handlers_get_the_line_as_it_is() -> None:
    line = record("Relay %s %s (%s)", "light", "off", "control")
    assert JournalFormatter().format(line) == "<6>reifeos.x: Relais Licht aus (Regelung)"
    assert line.getMessage() == "Relay light off (control)"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('{"language": "en"}', "en"),
        ('{"language": "de"}', "de"),
        ('{"language": "fr"}', "en"),  # an uploaded one has no texts for the log
        ("[]", "de"),
        (None, "de"),
    ],
)
def test_the_stored_language(tmp_path: Path, value: str | None, expected: Language) -> None:
    path = tmp_path / "reifeos.db"
    assert stored_language(path) == "de"  # no database yet, and none afterwards
    assert not path.exists()
    conn = sqlite3.connect(path, autocommit=True)
    migrate(conn)
    if value is not None:
        conn.execute("INSERT INTO settings VALUES ('system', ?, 0)", (value,))
    assert stored_language(path) == expected
    conn.close()
    assert language() == "de"  # it only looks
