# SPDX-License-Identifier: GPL-3.0-only
"""The comparison with a Pi-Ager recording (step 2.12), on recordings made up here."""

import random
import shutil
import sqlite3
from collections.abc import Iterable
from pathlib import Path

import pytest

from reifeos.cli import EXIT_FAILURE, EXIT_OK, main
from reifeos.control import settings as control_settings
from reifeos.control.strategy import ClimateStrategy
from reifeos.hardware import ClimateReading, Relay
from reifeos.piager_compare import (
    CompareError,
    Pass,
    Sample,
    compare,
    passes,
    read_relay_changes,
    report,
)
from reifeos.piager_import import key_values, open_copy, piager_values, tables_of

SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"
START = 1_795_000_000
"""Pi-Ager's start in the made-up recordings, after the sample's last settings change."""
TABLES = {
    Relay.COOLING: "cooling_compressor_status",
    Relay.HEATING: "heater_status",
    Relay.HUMIDIFIER: "humidifier_status",
    Relay.DEHUMIDIFIER: "dehumidifier_status",
    Relay.CIRCULATION_FAN: "circulating_air_status",
    Relay.EXHAUST_FAN: "exhaust_air_status",
    Relay.LIGHT: "light_status",
    Relay.UV: "uv_status",
}
TIMERS_OFF = [
    ("circulation_air_period", 0.0),
    ("circulation_air_duration", 0.0),
    ("exhaust_air_period", 0.0),
    ("exhaust_air_duration", 0.0),
    ("uv_modus", 0.0),
    ("light_modus", 0.0),
]


def cabinet_copy(tmp_path: Path, *, defrost_hours: int = 0, timers: bool = True) -> Path:
    """Pi-Ager's sample database as a cabinet that cools to 7 °C (on at 8, off at 7)."""
    path = tmp_path / "pi-ager-kopie.sqlite3"
    shutil.copy(SAMPLE, path)
    config = [
        ("modus", 0.0),
        ("setpoint_temperature", 7.0),
        ("cooling_hysteresis", 1.0),
        ("delay_cooler", 60.0),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO config (key, value, last_change) VALUES (?, ?, 1)",
            config + ([] if timers else TIMERS_OFF),
        )
        conn.execute(
            "UPDATE config_defrost SET active = ?, cycle_hours = ?, temperature = 4.0",
            (int(defrost_hours > 0), max(defrost_hours, 1)),
        )
        conn.execute(
            "UPDATE current_values SET value = 1, last_change = ? WHERE key = 'status_piager'",
            (START,),
        )
    conn.close()
    return path


def write_recording(
    path: Path,
    records: Iterable[tuple[int, float | None]],
    changes: Iterable[tuple[int, Relay, bool]],
) -> None:
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO all_sensors (tempint, humint, last_change) VALUES (?, ?, ?)",
            [(t, None if t is None else 75.0, ts) for ts, t in records],
        )
        for ts, relay, on in changes:
            conn.execute(
                f"INSERT INTO {TABLES[relay]} (value, last_change, key) VALUES (?, ?, 'x')",
                (float(on), ts),
            )
    conn.close()


class Recorder:
    """Stands in for Pi-Ager on a simple cabinet: the control runs every 6 s (at any
    fraction of a second), every 12th pass is recorded, each relay change at once, the
    way Pi-Ager writes them (whole seconds)."""

    def __init__(self, path: Path, seed: int, temperature: float) -> None:
        source = open_copy(path)
        values = piager_values(source, tables_of(source), key_values(source, "config"))
        source.close()
        self.path = path
        self.rng = random.Random(seed)
        self.now = START + 1.5
        self.strategy = ClimateStrategy(
            control_settings.settings_from_piager(values),
            control_settings.timers_from_piager(values),
            control_settings.defrost_from_piager(values),
            control_settings.compressor_check_from_piager(values),
            clock=lambda: self.now,
            wall_clock=lambda: self.now,
            protect_compressor_at_start=False,  # as Pi-Ager
        )
        self.relays = dict.fromkeys(Relay, False)
        self.temperature = temperature
        self.velocity = 0.0
        self.records: list[tuple[int, float | None]] = []
        self.changes: list[tuple[int, Relay, bool]] = []
        self.passes = 0

    def run(self, seconds: float) -> None:
        from reifeos.core import CabinetStatus

        end = self.now + seconds
        while self.now < end:
            reading = ClimateReading(round(self.temperature, 2), 75.0)
            decision = self.strategy.decide(CabinetStatus(climate=reading, relays=self.relays))
            for relay, on in decision.items():
                if on != self.relays[relay]:
                    self.changes.append((int(self.now), relay, on))
            self.relays = dict(decision)
            if self.passes % 12 == 0:
                self.records.append((int(self.now), reading.temperature))
            self.passes += 1
            # like Thorsten's cabinet: about 0.13 K per record down and 0.07 K up, the
            # heater slows down towards the end of a defrost, and the air follows the
            # relays with a delay (the evaporator stays cold for a while)
            if self.relays[Relay.COOLING]:
                target = -0.011
            elif self.relays[Relay.HEATING]:
                target = 0.01 * (11.2 - self.temperature)
            else:
                target = 0.006
            self.velocity += (target - self.velocity) * 0.1
            self.temperature += self.velocity + self.rng.gauss(0, 0.003)
            self.now += 6.0 + self.rng.uniform(-0.4, 0.4)

    def save(self) -> None:
        write_recording(self.path, self.records, self.changes)


@pytest.mark.parametrize("seed", range(4))
def test_a_recording_of_the_same_control_has_no_unexplained_deviation(
    tmp_path: Path, seed: int
) -> None:
    """Fertig-wenn of step 2.12 in small: the control that made the recording, replayed
    from records every 72 s, switches the same; what differs is the grid or a shift."""
    path = cabinet_copy(tmp_path, defrost_hours=1)
    recorder = Recorder(path, seed, temperature=9.0)
    recorder.run(4 * 3600)
    recorder.save()

    recording, result = compare(path)

    assert recording.start == START
    assert result.unexplained == []
    cooling, heating = result.relays[Relay.COOLING], result.relays[Relay.HEATING]
    assert cooling.piager_switches >= 6
    assert heating.piager_switches >= 6  # three defrosts at least
    # once in a while Pi-Ager runs the compressor for a few seconds just before a defrost
    assert abs(cooling.reifeos_switches - cooling.piager_switches) <= 2
    assert heating.reifeos_switches == heating.piager_switches
    # ReifeOS waits the compressor delay at the start, Pi-Ager does not
    assert 50 <= cooling.later.max_s <= 70
    assert result.relays[Relay.CIRCULATION_FAN].deviations == 0
    assert Relay.LIGHT in result.not_compared
    assert Relay.UV not in result.not_compared  # no switch acts on it in the sample


def test_other_settings_give_unexplained_deviations(tmp_path: Path) -> None:
    path = cabinet_copy(tmp_path)
    recorder = Recorder(path, 1, temperature=7.5)
    recorder.run(2 * 3600)
    recorder.save()
    with sqlite3.connect(path) as conn:  # as if the setpoint had been 7.5 °C
        conn.execute(
            "INSERT INTO config (key, value, last_change) VALUES ('setpoint_temperature', 7.5, 1)"
        )
    conn.close()

    _, result = compare(path)

    assert result.unexplained
    assert all(Relay.COOLING in d.piager for d in result.unexplained)
    assert all(d.until is not None for d in result.unexplained[:-1])


def test_pi_ager_read_the_switching_point_between_two_records(tmp_path: Path) -> None:
    """The records show 7.98 °C and then 7.97 °C, but in between Pi-Ager read 8.00 °C and
    switched the compressor on: explained by the grid of the recording."""
    path = cabinet_copy(tmp_path, timers=False)
    temperatures = [7.70, 7.80, 7.90, 7.98, 7.97, 7.85, 7.70, 7.55, 7.40, 7.25]
    records = [(START + 2 + 72 * i, t) for i, t in enumerate(temperatures)]
    on = records[3][0] + 30
    changes = [(on, Relay.COOLING, True), (on, Relay.CIRCULATION_FAN, True)]
    write_recording(path, records, changes)

    recording, result = compare(path)

    assert len(result.deviations) == 1
    deviation = result.deviations[0]
    assert deviation.since == pytest.approx(on, abs=6)
    assert deviation.piager == {Relay.COOLING: True, Relay.CIRCULATION_FAN: True}
    assert deviation.shift is not None and deviation.shift[0] > 0
    assert result.relays[Relay.COOLING].piager_switches == 1
    assert result.relays[Relay.COOLING].reifeos_switches == 1
    text = "\n".join(report(recording, result, every_deviation=True))
    assert "erklärt (Messraster): mit Messwerten um +0,05 K" in text
    assert "1 durch das Messraster erklärt, 0 nicht erklärt" in text


def test_the_door_opens_just_after_a_record(tmp_path: Path) -> None:
    """Pi-Ager switched off at 7.00 °C right after a record of 7.03 °C, then the door
    opened and the next record is warmer: the run from the record before explains it."""
    path = cabinet_copy(tmp_path, timers=False)
    temperatures = [8.9, 8.6, 8.25, 7.9, 7.6, 7.38, 7.27, 7.13, 7.03, 7.6, 7.46, 7.33, 7.22]
    records = [(START + 2 + 72 * i, t) for i, t in enumerate(temperatures)]
    off = records[8][0] + 6
    changes = [
        (START + 2, Relay.COOLING, True),
        (START + 2, Relay.CIRCULATION_FAN, True),
        (off, Relay.COOLING, False),
        (off, Relay.CIRCULATION_FAN, False),
    ]
    write_recording(path, records, changes)

    _, result = compare(path)

    assert len(result.deviations) == 1
    assert result.deviations[0].explained


def test_a_gap_is_a_restart_of_pi_ager(tmp_path: Path) -> None:
    path = cabinet_copy(tmp_path, timers=False)
    records = [(START + 2 + 72 * i, 7.5) for i in range(5)]
    records += [(records[-1][0] + 1200 + 72 * i, 7.5) for i in range(5)]
    write_recording(path, records, [])

    _, result = compare(path)

    assert result.restarts == 1
    assert result.records == 10
    assert result.passes == 2 + 2 * 4 * 12
    assert result.seconds == pytest.approx(2 * 4 * 72)
    assert result.deviations == []


def test_passes_interpolate_between_records() -> None:
    a = Sample(1000.0, ClimateReading(7.0, 70.0), None)
    b = Sample(1072.0, ClimateReading(8.2, 76.0), ClimateReading(20.0, 50.0))
    c = Sample(1144.0, None, ClimateReading(20.0, 50.0))
    steps = list(passes([a, b, c], 12))

    assert len(steps) == 25
    assert steps[0] == Pass(1000.0, a.climate, None, record=True, restart=True)
    assert steps[6].ts == pytest.approx(1036.0)
    middle = steps[6].climate
    assert middle is not None
    assert (middle.temperature, middle.humidity) == pytest.approx((7.6, 73.0))
    assert steps[6].external is None  # no reading at one end: none in between
    assert steps[12] == Pass(1072.0, b.climate, b.external, record=True)
    assert all(step.climate is None for step in steps[13:])
    assert [step.record for step in steps].count(True) == 3


def test_relay_changes_start_from_the_state_before_the_period(tmp_path: Path) -> None:
    path = cabinet_copy(tmp_path)
    write_recording(
        path,
        [],
        [
            (START - 500, Relay.COOLING, True),
            (START + 10, Relay.COOLING, True),  # Pi-Ager writes it again, nothing changes
            (START + 20, Relay.COOLING, False),
            (START + 30, Relay.HEATING, True),
            (START + 9_999, Relay.HEATING, False),  # after the end
        ],
    )
    source = open_copy(path)
    try:
        initial, changes = read_relay_changes(
            source, [Relay.COOLING, Relay.HEATING], START, START + 100
        )
    finally:
        source.close()
    assert initial == {Relay.COOLING: True, Relay.HEATING: False}
    assert changes == [(START + 20, Relay.COOLING, False), (START + 30, Relay.HEATING, True)]


def test_the_period_needs_a_running_pi_ager(tmp_path: Path) -> None:
    path = cabinet_copy(tmp_path)
    write_recording(path, [(START + 2 + 72 * i, 7.5) for i in range(5)], [])
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE current_values SET value = 0 WHERE key = 'status_piager'")
    conn.close()

    with pytest.raises(CompareError, match="angehalten"):
        compare(path)
    recording, result = compare(path, START, START + 300)
    assert result.records == 5
    assert any("angehalten" in warning for warning in recording.warnings)


def test_warnings_for_a_period_with_other_settings(tmp_path: Path) -> None:
    path = cabinet_copy(tmp_path)
    write_recording(path, [(START + 2 + 72 * i, 7.5) for i in range(5)], [])
    before = 1_700_000_000  # before the sample's last change of settings

    recording, _ = compare(path, before, START + 300)

    assert len(recording.warnings) == 2
    assert "Einstellungen wurden zuletzt" in recording.warnings[0]
    assert "nicht mit einem Start" in recording.warnings[1]


def test_unusable_copies(tmp_path: Path) -> None:
    with pytest.raises(CompareError, match="nicht gefunden"):
        compare(tmp_path / "fehlt.sqlite3")
    path = cabinet_copy(tmp_path)
    with pytest.raises(CompareError, match="keine Messwerte"):
        compare(path)
    write_recording(path, [(START + 2, 7.5)], [])
    with pytest.raises(CompareError, match="enthält keine Messwerte"):
        compare(path, START + 100, START + 50)


def test_cli_compare(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = cabinet_copy(tmp_path, defrost_hours=1)
    recorder = Recorder(path, 7, temperature=9.0)
    recorder.run(3 * 3600)
    recorder.save()

    assert main(["compare-piager", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Regelung aus der Kopie: Kühlen, 7,0 °C" in out
    assert "Kühlung     ein ab 8,0 °C, aus bei 7,0 °C" in out
    assert "0 nicht erklärt" in out or "Keine Abweichungen" in out
    assert "Licht       nicht verglichen" in out

    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO config (key, value, last_change) VALUES ('setpoint_temperature', 7.5, 1)"
        )
    conn.close()
    assert main(["compare-piager", str(path), "--all"]) == EXIT_FAILURE
    assert "NICHT erklärt" in capsys.readouterr().out


def test_cli_compare_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["compare-piager", str(tmp_path / "fehlt.sqlite3")]) == EXIT_FAILURE
    assert "nicht gefunden" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["compare-piager", "x.sqlite3", "--from", "gestern"])
    assert "keine Zeit" in capsys.readouterr().err
