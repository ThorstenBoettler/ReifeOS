# SPDX-License-Identifier: GPL-3.0-only
"""30 days of made-up history for the browser tests of the charts (step 4.4).

One measurement a minute, as the Pi stores them: the cabinet cools between 14.5 and
15.5 °C, defrosts every eight hours for 20 minutes, two scales lose weight, a meat probe
follows the air. A pause of two hours on day 12 shows as a gap. From day 3 to day 27 a
program ran, for its report (0.3.0); there is a timelapse of its first two days (0.5.0),
with the simulator's picture again and again, beside the database. Usage::

    uv run --project ../backend python e2e/seed-history.py DATABASE
"""

import math
import sqlite3
import sys
import time
from importlib import resources
from pathlib import Path

from reifeos.db import history, program_runs, timelapses
from reifeos.db.history import Measurement
from reifeos.db.migrate import migrate
from reifeos.db.programs import Phase, Program
from reifeos.db.timelapses import Picture

DAYS = 30
STEP_S = 60
PAUSE = (12 * 86_400, 12 * 86_400 + 7_200)
RUN_DAY = 3
PHASES = (
    Phase(17 * 24, 4, 15.0, 80.0, 600, 3600, 600, 28_800, "Reifen"),
    Phase(7 * 24, temperature=13.0, humidity=75.0, comment="Trocknen"),
)


def dried(now_g: float, share: float, days: float) -> float:
    """A piece that loses with the root of the time and weighs ``now_g`` in the end, as the
    simulator's pieces do when the service starts: the same ones still hang there."""
    start_g = now_g / (1 - share * math.sqrt(DAYS))
    return round(start_g * (1 - share * math.sqrt(days)), 1)


def main(path: str) -> None:
    conn = sqlite3.connect(path)
    migrate(conn)
    end = int(time.time()) // STEP_S * STEP_S
    start = end - DAYS * 86_400
    cooling = False
    with conn:
        for ts in range(start, end, STEP_S):
            age = ts - start
            if PAUSE[0] <= age < PAUSE[1]:
                continue
            defrosting = age % 28_800 < 1_200
            phase = age % 1_500 / 1_500  # a cooling cycle every 25 minutes
            temperature = (
                15.0 + 0.5 * math.sin(2 * math.pi * phase) + (0.8 if defrosting else 0)
            )
            switch = not defrosting and phase < 0.5
            if switch != cooling:
                conn.execute(
                    "INSERT INTO relay_changes (ts, relay, state, reason) VALUES (?, ?, ?, ?)",
                    (ts, "cooling", int(switch), "control"),
                )
                cooling = switch
            days = age / 86_400
            history.add_measurement(
                conn,
                Measurement(
                    ts=ts,
                    temperature=round(temperature, 2),
                    humidity=round(80 + 3 * math.sin(2 * math.pi * age / 5_400), 1),
                    temperature_ext=round(
                        19 + 2 * math.sin(2 * math.pi * age / 86_400), 2
                    ),
                    humidity_ext=55.0,
                    meat_1=round(temperature + 0.4, 2),
                    weight_1=dried(1_500, 0.05, days),
                    weight_2=dried(2_500, 0.04, days),
                    setpoint_temperature=15.0 if days < 20 else 13.0,
                    setpoint_humidity=80.0 if days < 20 else 75.0,
                    defrosting=1.0 if defrosting else 0.0,
                ),
            )
        run_id = seed_run(conn, start + RUN_DAY * 86_400)
        folder = Path(path).parent / "timelapse"
        seed_timelapse(conn, folder, run_id, start + RUN_DAY * 86_400)
    conn.close()


def seed_run(conn: sqlite3.Connection, begin: int) -> int:
    """A finished run of a program that was deleted since."""
    program = Program(1, "Salami vom Vormonat", "", PHASES, begin, begin)
    run_id = program_runs.start(conn, program, ts=begin)
    conn.execute("UPDATE program_runs SET program_id = NULL")
    ts = begin
    for number, phase in enumerate(PHASES, 1):
        kind = "program_started" if number == 1 else "program_phase"
        text = f"Reifeprogramm „{program.name}“: Phase {number} von {len(PHASES)}"
        data = {"run": run_id, "phase": number}
        history.add_event(conn, kind, "info", text, data, ts=ts)
        ts += (phase.duration_hours or 0) * 3600
    program_runs.save_progress(conn, run_id, len(PHASES), 0.0, ts)
    program_runs.end(conn, run_id, "finished", ts)
    text = f"Reifeprogramm „{program.name}“ ist fertig."
    history.add_event(conn, "program_finished", "info", text, {"run": run_id}, ts=ts)
    return run_id


def seed_timelapse(
    conn: sqlite3.Connection, folder: Path, run_id: int, begin: int
) -> None:
    """One picture an hour for two days; the third is gone from the card."""
    jpeg = (resources.files("reifeos.hardware") / "simulator_camera.jpg").read_bytes()
    timelapse_id = timelapses.start(conn, "Salami vom Vormonat", run_id, ts=begin)
    pictures = folder / str(timelapse_id)
    pictures.mkdir(parents=True)
    for number in range(1, 49):
        if number != 3:
            (pictures / f"{number:06d}.jpg").write_bytes(jpeg)
        taken_at = begin + (number - 1) * 3600
        timelapses.add_picture(conn, timelapse_id, Picture(number, taken_at, len(jpeg)))
    timelapses.end(conn, timelapse_id, begin + 48 * 3600)


if __name__ == "__main__":
    main(sys.argv[1])
