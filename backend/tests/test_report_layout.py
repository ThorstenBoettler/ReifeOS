# SPDX-License-Identifier: GPL-3.0-only
"""The report on paper (``reifeos.report.layout``)."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest

import pdfreader
from pdfreader import PdfFile
from reifeos.db import Database
from reifeos.db.programs import Phase
from reifeos.hardware import Relay
from reifeos.report import collect, layout, render
from reifeos.report.layout import DASH, LEFT, RIGHT, TIMES, duration, number, percent, time_ticks
from reifeos.report.pdf import A4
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
    assert "\nPhase 1 von 3\n" in text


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


# --- words and numbers --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("function", "argument", "expected"),
    [
        (number, 1234.56, "1.234,6"),
        (number, -0.04, "0,0"),
        (number, -2.5, f"{DASH}2,5"),
        (duration, 45, "45 s"),
        (duration, 8 * HOUR + 720, "8 h 12 min"),
        (duration, 47 * HOUR, "47 h"),
        (duration, 28 * DAY + 3 * HOUR, "28 Tage 3 h"),
        (percent, 38.16, f"{DASH}38,2 %"),
        (percent, -1.0, "+1,0 %"),
        (percent, 0.0, "0,0 %"),
        (percent, None, DASH),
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
    ticks = time_ticks(START, START + round(hours * HOUR))
    assert ticks[0][1] == first
    assert len(ticks) == count
    assert ticks[0][0] >= START


def test_the_time_axis_keeps_to_midnight_when_the_clocks_change() -> None:
    begin = int(datetime(2027, 3, 20, 9).timestamp())
    for ts, _ in time_ticks(begin, begin + 14 * DAY):
        assert datetime.fromtimestamp(ts).hour == 0


def test_every_relay_has_a_name() -> None:
    assert set(layout.RELAY_NAMES) == {str(relay) for relay in Relay}
