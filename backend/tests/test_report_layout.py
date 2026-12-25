# SPDX-License-Identifier: GPL-3.0-only
"""The report on paper (``reifeos.report.layout``)."""

import ast
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest

import pdfreader
from pdfreader import PdfFile
from reifeos.db import Database
from reifeos.db.programs import Phase
from reifeos.hardware import Relay
from reifeos.report import collect, layout, render, words
from reifeos.report.layout import LEFT, RIGHT, TIMES, time_ticks
from reifeos.report.pdf import A4
from reifeos.report.words import DASH, Words
from reifeos.translate import Language
from reportstory import DAY, HOUR, START, Story, salami

pytestmark = pytest.mark.usefixtures("berlin")

PHASES = (
    Phase(24, 4, 15.0, 80.0, 600, 3600, 600, 28_800, "Reifen warm\nSchimmel abwischen."),
    Phase(48, humidity=75.0),
    Phase(24, temperature=12.0, comment="Trocknen"),
)
RELAYS = (
    (HOUR, "cooling", True),
    (3 * HOUR, "cooling", False),
    (30 * HOUR, "humidifier", True),
    (30 * HOUR + 90, "humidifier", False),
)


async def printed(db: Database, story: Story, **options: Any) -> PdfFile:
    run_id = await db.write(story.tell)
    report = await collect(db, run_id, story.end, store_interval_s=story.every_s, **options)
    assert report is not None
    file = pdfreader.read(render(report, "1.2.3", "schrank"))
    for page in file.pages:  # nothing runs out of the page
        for text in page:
            assert text.x >= LEFT - 1, text
            assert text.x + text.width <= RIGHT + 1, text
            assert 25 < text.y < A4[1] - 25, text
    return file


async def test_a_finished_run(db: Database) -> None:
    story = Story(
        PHASES,
        hours=96,
        description="Kaliber 50",
        relays=RELAYS,
        events=[(50 * HOUR, "temperature_high", "alarm", "Zu warm: 18,0 °C")],
    )
    file = await printed(db, story)
    text = file.text()
    for expected in (
        "Salami",
        "Fertig, das Programm ist bis zum Ende gelaufen.",
        "Kaliber 50",
        "01.12.2026",
        "Di., 10:00 Uhr",
        "05.12.2026",
        "4 Tage",
        "3 von 3",
        "Reifen warm",
        "Schimmel abwischen.",
        "Automatik mit Be- und Entfeuchtung, Umluft 10 min an, 1 h Pause, "
        "Abluft 10 min an, 8 h Pause",
        "Trocknen",
        "Kühlung",
        "Befeuchter",
        f"1 {TIMES} 2,0 h",
        f"1 {TIMES} 2 min",
        "Zu warm: 18,0 °C",
        "Alarm",
        f"{DASH}4,0 %",
        "ReifeOS 1.2.3 · schrank · erstellt am 05.12.2026 10:00",
        "Seite 1 von ",
    ):
        assert expected in text, expected
    headings = [
        "Phasen",
        "Verlauf",
        "Schaltungen insgesamt",
        "Messwerte je Tag",
        "Schaltungen je Tag",
        "Ereignisse",
    ]
    places = [text.split("\n").index(heading) for heading in headings]
    assert places == sorted(places)
    assert "Alle Schaltungen" not in text
    # its own name is not repeated in the events
    assert "\nPhase 2 von 3 (48 h). " in text


async def test_every_switching_as_an_appendix(db: Database) -> None:
    file = await printed(db, Story(PHASES, hours=96, relays=RELAYS), switchings=True)
    text = file.text()
    assert "Alle Schaltungen" in text
    assert f"11:00:00{DASH}13:00:00\nKühlung\n2:00:00" in text
    assert f"16:00:00{DASH}16:01:30\nBefeuchter\n1:30" in text


async def test_a_running_program(db: Database) -> None:
    relays = [(20 * HOUR, "cooling", True)]
    file = await printed(
        db, Story(PHASES, hours=30, end_reason=None, relays=relays), switchings=True
    )
    text = file.text()
    assert "Läuft noch, gerade in Phase 2 von 3. Zwischenstand vom 02.12.2026 16:00 Uhr." in text
    assert "\n6 h\n" in text
    assert "Läuft noch, geplant 2 Tage" in text
    assert "nicht erreicht" in text
    assert "noch an" in text


async def test_a_stopped_program(db: Database) -> None:
    text = (await printed(db, Story(PHASES, hours=30, end_reason="stopped"))).text()
    assert "Angehalten in Phase 2 von 3." in text
    assert "In dieser Zeit war nichts eingeschaltet." in text


async def test_a_program_that_could_not_run(db: Database) -> None:
    text = (await printed(db, Story(PHASES, hours=0.01, end_reason="failed"))).text()
    assert "Abgebrochen, das Programm konnte nicht laufen." in text


async def test_a_program_started_in_the_middle(db: Database) -> None:
    text = (await printed(db, Story(PHASES, hours=72, first_phase=2))).text()
    assert "übersprungen" in text
    assert "2 von 3" in text


async def test_no_measurements(db: Database) -> None:
    text = (await printed(db, Story(PHASES, hours=96, silent=(0, 4 * DAY)))).text()
    assert "Aus dieser Zeit gibt es keine Messwerte." in text
    assert "Keine Messwerte vom 01.12.2026 10:00 bis 05.12.2026 10:00 (4 Tage)." in text


async def test_a_setpoint_changed_by_hand(db: Database) -> None:
    """The report says what was set, not what the program had wanted."""

    def values(elapsed: int) -> dict[str, float]:
        return salami(elapsed) | {"setpoint_temperature": 15.0 if elapsed < DAY else 13.0}

    phases = [Phase(24, temperature=15.0), Phase(24, temperature=14.0)]
    text = (await printed(db, Story(phases, hours=48, values=values))).text()
    assert "\n24 h\n15,0\n" in text
    assert "\n24 h\n13,0\n" in text


def everything(elapsed: int) -> dict[str, float]:
    """Two scales, four probes and the sensor outside."""
    return salami(elapsed) | {
        "weight_1": 12_345.0,
        "weight_2": 23_456.0 - elapsed / 1000,
        "temperature_ext": 21.0,
        "humidity_ext": 50.0,
        "meat_1": 14.1,
        "meat_2": 14.2,
        "meat_3": 14.3,
        "meat_4": 14.4,
    }


@pytest.mark.parametrize(
    "story",
    [
        Story(PHASES, hours=96, values=everything, relays=RELAYS),
        Story([Phase(12, comment=f"Tag {n}") for n in range(1, 101)], hours=1200, every_s=3600),
        Story(
            [
                Phase(24, comment="Ein sehr langer Name " * 20),
                Phase(24, comment="\n".join("ab" * 500)),
            ],
            hours=48,
            name="Donaudampfschifffahrtsgesellschaftswurst nach Omas Art mit extra viel Paprika 🌶️",
            description="Rezept " * 700,
        ),
        Story([Phase(2400)], hours=2400, every_s=3600, end_reason="stopped"),
        Story([Phase(1)], hours=0.2, every_s=60),
        Story([Phase(1)], hours=0.001, every_s=60),
        Story(
            [Phase(24)],
            hours=24,
            events=[(HOUR, "task_crashed", "alarm", "W" * 9000)],
            relays=[
                (m * 60, f"{relay}", m % 2 == 0) for m in range(600) for relay in ("uv", "light")
            ],
        ),
    ],
    ids=["all sensors", "100 phases", "long texts", "100 days", "12 min", "4 s", "long event"],
)
async def test_odd_runs(db: Database, story: Story) -> None:
    file = await printed(db, story, switchings=True)
    assert 1 <= len(file.pages) < 30


# --- in English ---------------------------------------------------------------------------


@pytest.fixture
def complete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fails where a text of the layout has no English."""

    class Complete(dict[str, str]):
        def get(self, key: str, default: object = None) -> str:
            return self[key]

    monkeypatch.setattr(words, "ENGLISH", Complete(words.ENGLISH))


@pytest.mark.usefixtures("complete")
async def test_a_report_in_english(db: Database) -> None:
    too_warm = (
        "Die Temperatur im Schrank hat die Obergrenze von 17 °C erreicht: 18 °C im Mittel der "
        "letzten 40 min."
    )
    story = Story(
        PHASES,
        hours=96,
        description="Kaliber 50",
        values=everything,
        silent=(26 * HOUR, 32 * HOUR),
        relays=RELAYS,
        events=[
            (HOUR, "defrost_started", "info", "Abtauen begonnen."),
            (50 * HOUR, "temperature_high", "alarm", too_warm),
        ],
    )
    text = (await printed(db, story, language="en", switchings=True)).text()
    for expected in (
        "Curing report",
        "Finished, the program ran through to the end.",
        "Dec 1, 2026",
        "Tue, 10:00",
        "4 days",
        "planned 4 days",
        "3 of 3",
        "Automatic with humidifying and dehumidifying, Circulation 10 min on, 1 h pause, "
        "Exhaust 10 min on, 8 h pause",
        "Dec 1, 10:00",
        "Temperature",
        "Cooling",
        "Humidifier",
        f"1 {TIMES} 2.0 h",
        "Tue, Dec 1, 2026",
        "Dec 3, 2026, 12:00",
        "No measurements from Dec 2, 2026, 11:50 to Dec 2, 2026, 18:00 (6 h 10 min).",
        "Curing program “Salami” started: phase 1 of 3 (24 h). ",
        "Phase 2 of 3 (48 h). ",
        "The temperature in the cabinet has reached the upper limit of 17 °C: 18 °C on average ",
        "Defrost cycles: 1.",
        "All switchings",
        "ReifeOS 1.2.3 · schrank · created on Dec 5, 2026, 10:00",
        "Page 1 of ",
        # as the user typed them
        "Kaliber 50",
        "Reifen warm",
        "Schimmel abwischen.",
    ):
        assert expected in text, expected
    typed = ("Schimmel abwischen.", "Reifen warm", "Trocknen", "Kaliber 50")
    for line in text.split("\n"):
        if line not in typed:
            assert not re.search(r"[äöüßÄÖÜ„]|\b(von|bis|und|der|die|das|Tage?|Uhr)\b", line), line


@pytest.mark.usefixtures("complete")
async def test_the_other_ways_a_run_goes_in_english(db: Database) -> None:
    story = Story(PHASES, hours=30, name="Coppa", first_phase=2, end_reason="stopped")
    text = (await printed(db, story, language="en")).text()
    assert "Stopped in phase 2 of 3." in text
    assert "Did not run to its end, planned 2 days" in text
    assert "skipped" in text

    story = Story(
        PHASES,
        hours=0.01,
        name="Speck",
        start=START + 9 * DAY,
        end_reason="failed",
        silent=(0, DAY),
    )
    text = (await printed(db, story, language="en")).text()
    assert "Aborted, the program could not run." in text
    assert "Curing program “Speck” cannot run: “Speck” has no phases." in text
    assert "There are no measurements from this time." in text

    relays = [(20 * HOUR, "cooling", True)]
    story = Story(PHASES, hours=30, end_reason=None, relays=relays)
    text = (await printed(db, story, language="en", switchings=True)).text()
    assert "Still running, now in phase 2 of 3. As of Dec 2, 2026, 16:00." in text
    assert "Still running, planned 2 days" in text
    assert "not reached" in text
    assert "still on" in text


@pytest.mark.usefixtures("complete")
@pytest.mark.parametrize("language", ["de", "en"])
async def test_no_column_is_too_narrow(db: Database, language: str) -> None:
    """Only the texts of the user may be cut off with an ellipsis."""
    story = Story(PHASES, hours=96, values=everything, relays=RELAYS)
    file = await printed(db, story, language=language, switchings=True)
    cut = [text.text for page in file.pages for text in page if text.text.endswith("…")]
    assert cut == []


def test_every_text_has_its_english() -> None:
    """Also those of the lines that no test draws."""
    source = ast.parse(Path(layout.__file__).read_text(encoding="utf-8"))
    said = {
        node.args[0].value
        for node in ast.walk(source)
        if isinstance(node, ast.Call)
        and ast.unparse(node.func).split(".")[-1] == "words"
        and isinstance(node.args[0], ast.Constant)
    }
    assert len(said) > 50
    missing = (said | set(layout.RELAY_NAMES.values())) - set(words.ENGLISH)
    assert missing == set()


@pytest.mark.parametrize(("german", "english"), words.ENGLISH.items())
def test_the_english_has_the_same_places(german: str, english: str) -> None:
    def places(text: str) -> list[str]:
        return sorted(re.findall(r"{\w+}", text))

    assert places(german) == places(english)
    assert german.count("\n") == english.count("\n")
    assert german.endswith(".") == english.endswith(".")


async def test_the_file_says_its_language(db: Database) -> None:
    run_id = await db.write(Story(PHASES, hours=1).tell)
    for language, code, title in (
        ("de", b"/Lang (de)", "Reifeprotokoll Salami, 01.12.2026"),
        ("en", b"/Lang (en)", "Curing report Salami, Dec 1, 2026"),
    ):
        report = await collect(
            db, run_id, START + HOUR, store_interval_s=600, language=cast(Language, language)
        )
        assert report is not None
        data = render(report, "1.2.3")
        assert code in data
        assert title.encode("utf-16-be").hex().encode() in data


# --- words and numbers --------------------------------------------------------------------

DE, EN = Words("de"), Words("en")


@pytest.mark.parametrize(
    ("function", "argument", "expected"),
    [
        (DE.number, 1234.56, "1.234,6"),
        (DE.number, -0.04, "0,0"),
        (DE.number, -2.5, f"{DASH}2,5"),
        (DE.duration, 45, "45 s"),
        (DE.duration, 8 * HOUR + 720, "8 h 12 min"),
        (DE.duration, 47 * HOUR, "47 h"),
        (DE.duration, 28 * DAY + 3 * HOUR, "28 Tage 3 h"),
        (DE.percent, 38.16, f"{DASH}38,2 %"),
        (DE.percent, -1.0, "+1,0 %"),
        (DE.percent, 0.0, "0,0 %"),
        (DE.percent, None, DASH),
        (DE.day, START, "Di. 01.12.2026"),
        (DE.short_moment, START, "01.12.26 10:00"),
        (DE.month_year, START, "12.2026"),
        (EN.number, 1234.56, "1,234.6"),
        (EN.number, -0.04, "0.0"),
        (EN.number, -2.5, f"{DASH}2.5"),
        (EN.duration, 28 * DAY + 3 * HOUR, "28 days 3 h"),
        (EN.percent, 38.16, f"{DASH}38.2 %"),
        (EN.percent, -1.0, "+1.0 %"),
        (EN.day, START, "Tue, Dec 1, 2026"),
        (EN.moment, START, "Dec 1, 2026, 10:00"),
        (EN.short_moment, START, "Dec 1, 10:00"),
        (EN.month_year, START, "Dec 2026"),
        (EN.day_month, START, "Dec 1"),
    ],
)
def test_words(function: Callable[[Any], str], argument: Any, expected: str) -> None:
    assert function(argument) == expected


@pytest.mark.parametrize(
    ("hours", "first", "count"),
    [
        (0.2, "10:00", 1),
        (5, "10:00", 6),
        (48, "12:00", 8),
        (24 * 9, "02.12.", 9),
        (24 * 28, "02.12.", 10),
        (24 * 1000, "02.12.", 9),
    ],
)
def test_the_time_axis(hours: float, first: str, count: int) -> None:
    ticks = time_ticks(Words(), START, START + round(hours * HOUR))
    assert ticks[0][1] == first
    assert len(ticks) == count
    assert ticks[0][0] >= START


def test_the_time_axis_keeps_to_midnight_when_the_clocks_change() -> None:
    begin = int(datetime(2027, 3, 20, 9).timestamp())
    for ts, _ in time_ticks(Words(), begin, begin + 14 * DAY):
        assert datetime.fromtimestamp(ts).hour == 0


def test_every_relay_has_a_name() -> None:
    assert set(layout.RELAY_NAMES) == {str(relay) for relay in Relay}
