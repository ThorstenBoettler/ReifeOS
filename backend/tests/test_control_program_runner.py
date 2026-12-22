# SPDX-License-Identifier: GPL-3.0-only
"""The service side of aging programs: picking up, applying, storing, reporting."""

import contextlib
import itertools
import shutil
import sqlite3
import statistics
from dataclasses import replace as replace_phase
from pathlib import Path

import pytest

from reifeos.config import CoreSettings
from reifeos.control import ClimateStrategy, Mode
from reifeos.control import settings as control_settings
from reifeos.control.program_runner import ProgramRunner
from reifeos.control.settings import ClimateSettings, FanTimerSettings, TimerSettings
from reifeos.core import Core
from reifeos.db import Database, history, program_runs, programs
from reifeos.db.history import Event
from reifeos.db.programs import Phase
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from reifeos.piager_import import import_piager


def replace_settings(settings: ClimateSettings | None, **values: float) -> ClimateSettings:
    assert settings is not None
    return settings.model_copy(update=values)


SAMPLE = Path(__file__).parent / "data" / "pi-ager-9caf293.sqlite3"
H = 3600.0

CLIMATE = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7.0, setpoint_humidity=75.0)
TIMERS = TimerSettings(
    circulation=FanTimerSettings(on_s=86_400, off_s=0),
    exhaust=FanTimerSettings(on_s=0, off_s=86_400),
)
PHASES = [
    Phase(2, mode=1, temperature=18.0, humidity=90.0, circulation_period_s=1800),
    Phase(3, temperature=14.0),
    Phase(1, humidity=80.0, exhaust_duration_s=600, exhaust_period_s=3000),
]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def setup(
    db: Database, phases: list[Phase] = PHASES, climate: ClimateSettings | None = CLIMATE
) -> tuple[ProgramRunner, Clock, int]:
    def write(conn: sqlite3.Connection) -> int:
        if climate is not None:
            control_settings.save_climate(conn, climate)
            control_settings.save_timers(conn, TIMERS)
        return programs.create(conn, "Salami", phases)

    program_id = await db.write(write)
    clock = Clock()
    strategy = ClimateStrategy(climate, TIMERS if climate else None, clock=clock)
    return ProgramRunner(db, strategy, clock=clock), clock, program_id


async def start(db: Database, program_id: int, phase: int = 1, hour: int = 1) -> int:
    def write(conn: sqlite3.Connection) -> int:
        program = programs.get(conn, program_id)
        assert program is not None
        return program_runs.start(conn, program, phase, hour)

    return await db.write(write)


async def events(db: Database) -> list[Event]:
    return list(reversed(await db.read(lambda c: history.events(c, limit=1000))))


async def stored(db: Database) -> control_settings.ControlSetup:
    return await db.read(control_settings.load)


async def test_a_program_runs_through_its_phases(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    await runner.step()
    assert runner.current is None  # nothing started

    run_id = await start(db, program_id)
    await runner.step()
    settings = runner.strategy.settings
    assert settings is not None and runner.strategy.timers is not None
    assert (settings.mode, settings.setpoint_temperature, settings.setpoint_humidity) == (
        Mode.COOLING_HUMIDIFYING,
        18.0,
        90.0,
    )
    assert runner.strategy.timers.circulation == FanTimerSettings(on_s=86_400, off_s=1800)
    assert (await stored(db)).climate == settings  # written like Pi-Ager writes its config
    (started,) = await events(db)
    assert started.kind == "program_started"
    assert started.message == (
        "Reifeprogramm „Salami“ gestartet: Phase 1 von 3 (2 h). Neue Werte: Kühlen mit "
        "Befeuchtung (vorher Kühlen), 18,0 °C (vorher 7,0 °C), 90 % (vorher 75 %), Umluft "
        "24 h an, 30 min Pause (vorher immer an)"
    )
    assert started.data == {
        "run": run_id,
        "program": "Salami",
        "phases": 3,
        "phase": 1,
        "hours": 2,
        "hour": 1,
        "changes": {
            "mode": {"from": 0, "to": 1},
            "setpoint_temperature": {"from": 7.0, "to": 18.0},
            "setpoint_humidity": {"from": 75.0, "to": 90.0},
            "circulation.off_s": {"from": 0, "to": 1800},
        },
    }

    clock.now += 1.5 * H
    await runner.step()
    run = await db.read(program_runs.running)
    assert run is not None and (run.phase, run.phase_elapsed_s) == (1, H)  # hour 2

    clock.now += 0.5 * H + 30  # phase 2 is due, checked 30 s late
    await runner.step()
    assert runner.strategy.settings is not None
    assert runner.strategy.settings.setpoint_temperature == 14.0
    phase = (await events(db))[-1]
    assert phase.kind == "program_phase"
    assert phase.message == (
        "Reifeprogramm „Salami“: Phase 2 von 3 (3 h). Neue Werte: 14,0 °C (vorher 18,0 °C)"
    )

    clock.now += 4 * H  # phases 3 and the end
    await runner.step()
    kinds = [e.kind for e in await events(db)]
    assert kinds == ["program_started", "program_phase", "program_phase", "program_finished"]
    finished = (await events(db))[-1]
    assert finished.message == (
        "Reifeprogramm „Salami“ ist fertig. Es bleibt bei Kühlen mit Befeuchtung, 14,0 °C, "
        "80 %, Umluft 24 h an, 30 min Pause, Abluft 10 min an, 50 min Pause."
    )
    assert runner.current is None
    last = await db.read(program_runs.latest)
    assert last is not None and (last.end_reason, last.phase) == ("finished", 3)
    # the values of the last phase stay
    assert (await stored(db)).climate == runner.strategy.settings
    assert runner.strategy.settings.setpoint_humidity == 80.0


async def test_start_in_the_middle_and_continue_after_a_restart(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    run_id = await start(db, program_id, phase=2, hour=2)
    await runner.step()
    assert runner.timer is not None and runner.timer.phase == 1
    started = (await events(db))[-1]
    assert "Phase 2 von 3 ab Stunde 2 (3 h)" in started.message
    # phase 2 does not set the humidity: it stays as it is now, not as in phase 1
    assert runner.strategy.settings is not None
    assert runner.strategy.settings.setpoint_humidity == 75.0

    clock.now += 0.75 * H
    await runner.save()  # the service stops: exactly where it is
    run = await db.read(program_runs.running)
    assert run is not None and (run.phase, run.phase_elapsed_s) == (2, 1.75 * H)

    restarted = ProgramRunner(db, runner.strategy, clock=clock)
    clock.now += 10 * H  # the service was off: does not count
    await restarted.step()
    resumed = (await events(db))[-1]
    assert resumed.kind == "program_resumed"
    assert resumed.message == "Reifeprogramm „Salami“ läuft weiter: Phase 2 von 3, Stunde 2 von 3"
    assert resumed.data["run"] == run_id
    clock.now += 1.25 * H - 1
    await restarted.step()
    assert restarted.timer is not None and restarted.timer.phase == 1
    clock.now += 1
    await restarted.step()
    assert restarted.timer is not None and restarted.timer.phase == 2


async def test_after_a_power_failure_the_started_hour_begins_again(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    await start(db, program_id)
    await runner.step()
    clock.now += 1.9 * H
    await runner.step()  # no save(): the power fails
    restarted = ProgramRunner(db, runner.strategy, clock=clock)
    await restarted.step()
    assert restarted.timer is not None
    assert restarted.timer.elapsed_s(clock.now) == H


async def test_a_stop_leaves_the_values_of_the_phase(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    await start(db, program_id)
    await runner.step()
    clock.now += 2.5 * H
    await runner.step()
    stopped = await db.write(program_runs.stop)
    assert stopped is not None
    await runner.step()
    assert runner.current is None
    last = (await events(db))[-1]
    assert last.kind == "program_stopped"
    assert last.message == (
        "Reifeprogramm „Salami“ angehalten in Phase 2 von 3, Stunde 1. Die Werte der Phase bleiben."
    )
    assert runner.strategy.settings is not None
    assert runner.strategy.settings.setpoint_temperature == 14.0
    clock.now += 10 * H
    await runner.step()
    assert [e.kind for e in await events(db)][-1] == "program_stopped"
    # the service does not overwrite a stop with its progress
    assert not await db.write(lambda c: program_runs.save_progress(c, stopped.id, 3, 0.0))


async def test_a_stop_just_before_a_phase_change_wins(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, clock, program_id = await setup(db)
    await start(db, program_id)
    await runner.step()
    seen = await db.read(program_runs.running)
    # the user stops the program right after the runner looked, when phase 2 is due
    await db.write(program_runs.stop)
    monkeypatch.setattr(program_runs, "running", lambda conn: seen)
    clock.now += 2.5 * H
    await runner.step()
    assert runner.current is None
    assert [e.kind for e in await events(db)] == ["program_started", "program_stopped"]
    assert runner.strategy.settings is not None
    assert runner.strategy.settings.setpoint_temperature == 18.0
    climate = (await stored(db)).climate
    assert climate is not None and climate.setpoint_temperature == 18.0


async def test_a_new_program_replaces_the_stopped_one_at_once(db: Database) -> None:
    runner, _, program_id = await setup(db)
    await start(db, program_id)
    await runner.step()
    await db.write(program_runs.stop)
    second = await start(db, program_id, phase=3)
    await runner.step()
    kinds = [e.kind for e in await events(db)]
    assert kinds == ["program_started", "program_stopped", "program_started"]
    assert runner.current is not None and runner.current.id == second


async def test_settings_changed_but_not_taken_over_stay_stored(db: Database) -> None:
    runner, _, program_id = await setup(db)
    changed = CLIMATE.model_copy(update={"cooling_hysteresis": 3.0, "setpoint_humidity": 70.0})
    await db.write(lambda c: control_settings.save_climate(c, changed))
    await start(db, program_id)
    await runner.step()
    climate = (await stored(db)).climate
    assert climate is not None and runner.strategy.settings is not None
    assert climate.cooling_hysteresis == 3.0  # not lost
    assert runner.strategy.settings.cooling_hysteresis == CLIMATE.cooling_hysteresis
    assert climate.setpoint_humidity == runner.strategy.settings.setpoint_humidity == 90.0


async def test_without_climate_settings_the_program_cannot_run(db: Database) -> None:
    runner, _, program_id = await setup(db, climate=None)
    await start(db, program_id)
    await runner.step()
    last = (await events(db))[-1]
    assert (last.kind, last.severity) == ("program_failed", "warning")
    assert last.message.endswith("kann nicht laufen: es gibt keine Regelungseinstellungen")
    run = await db.read(program_runs.latest)
    assert run is not None and run.end_reason == "failed"
    assert runner.current is None


async def test_values_that_do_not_fit_keep_the_old_ones(db: Database) -> None:
    phases = [Phase(1, temperature=12.0), Phase(1, humidity=99.0, temperature=10.0)]
    runner, clock, program_id = await setup(db, phases)
    await start(db, program_id)
    await runner.step()
    clock.now += H
    await runner.step()
    last = (await events(db))[-1]
    assert last.kind == "program_phase"
    assert "lassen sich nicht übernehmen, es bleibt bei den alten: setpoint_humidity" in (
        last.message
    )
    assert runner.strategy.settings is not None
    assert runner.strategy.settings.setpoint_temperature == 12.0
    run = await db.read(program_runs.running)
    assert run is not None and run.phase == 2


async def test_an_imported_program_runs_through_in_time_lapse(db: Database, tmp_path: Path) -> None:
    """Fertig-wenn of step 2.6: an aging program from the Pi-Ager import runs in the
    simulated cabinet, one pass per simulated minute, with the right phase changes.

    "dryaging2" from Pi-Ager's sample database: 12 h at 2 °C, 8 h at 4 °C (humidity 30,
    70, 60 %), 12 h at 7 °C and 45 %, 8 h at 33 %. Empty values keep the last ones.
    """
    copy = tmp_path / "pi-ager.sqlite3"
    shutil.copyfile(SAMPLE, copy)
    await db.write(lambda conn: import_piager(conn, copy, history=False))
    program = next(p for p in await db.read(programs.list_all) if p.name == "dryaging2")
    setup_ = await stored(db)

    now = [0.0]
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, clock=lambda: now[0])
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    strategy = ClimateStrategy(setup_.climate, setup_.timers, setup_.defrost, clock=hardware.clock)
    core = Core(CoreSettings(), hardware, db, strategy=strategy)
    runner = ProgramRunner(db, strategy, clock=hardware.clock)
    await db.write(lambda conn: program_runs.start(conn, program))

    seen: list[tuple[float, float, float, float]] = []  # time, setpoints, temperature
    while now[0] <= 57 * H:
        await runner.step()
        await core.measure_once()
        await core.control_once()
        assert strategy.settings is not None and core.status.climate is not None
        seen.append(
            (
                now[0],
                strategy.settings.setpoint_temperature,
                strategy.settings.setpoint_humidity,
                core.status.climate.temperature,
            )
        )
        now[0] += 60

    log = [e for e in await events(db) if e.kind.startswith("program_")]
    assert [e.kind for e in log] == ["program_started"] + ["program_phase"] * 5 + [
        "program_finished"
    ]
    pairs = itertools.pairwise(seen)
    changes = [t for (_, *before), (t, *after) in pairs if before[:2] != after[:2]]
    setpoints = [(t, temp, hum) for t, temp, hum, _ in seen if t in {0.0, *changes}]
    assert setpoints[0] == (0.0, 2.0, 85.0)
    assert [t / H for t in changes] == [12.0, 20.0, 28.0, 36.0, 48.0]
    assert [s[1:] for s in setpoints] == [
        (2.0, 85.0),
        (4.0, 30.0),
        (4.0, 70.0),
        (4.0, 60.0),
        (7.0, 45.0),
        (7.0, 33.0),
    ]
    # the cabinet follows: in the second half of each phase it is near the setpoint on
    # average (the exhaust fan's timer brings in warm air now and then)
    for start_h, end_h, setpoint in [(0, 12, 2.0), (12, 36, 4.0), (36, 56, 7.0)]:
        middle = (start_h + end_h) / 2 * H
        temperatures = [tp for t, _, _, tp in seen if middle <= t < end_h * H]
        assert abs(statistics.mean(temperatures) - setpoint) < 1.5, (end_h, temperatures)
    # after the end the values of the last phase stay
    finished = await db.read(program_runs.latest)
    assert finished is not None and finished.end_reason == "finished"
    climate = (await stored(db)).climate
    assert climate is not None
    assert (climate.setpoint_temperature, climate.setpoint_humidity) == (7.0, 33.0)


@pytest.mark.parametrize("hour", [1, 3])
async def test_start_needs_phases_and_one_run_at_a_time(db: Database, hour: int) -> None:
    _, _, program_id = await setup(db)
    await start(db, program_id, hour=hour)
    with pytest.raises(program_runs.RunActiveError):
        await start(db, program_id)
    empty = await db.write(lambda c: programs.create(c, "leer", []))
    program = await db.read(lambda c: programs.get(c, empty))
    assert program is not None
    with pytest.raises(ValueError, match="no phases"):
        await db.write(lambda c: program_runs.start(c, program))


async def test_a_phase_without_duration_cannot_run(db: Database) -> None:
    runner, _, program_id = await setup(db, [Phase(2), Phase(None)])
    await start(db, program_id)
    await runner.step()
    last = (await events(db))[-1]
    assert last.kind == "program_failed" and "die Phasen sind ungültig" in last.message


async def test_wake_picks_a_program_up_at_once(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a start through the API the runner does not wait for its interval."""
    import asyncio

    runner, _, program_id = await setup(db)
    runner.interval_s = 3600.0
    looked, picked = asyncio.Event(), asyncio.Event()
    step = runner.step

    async def watched() -> None:
        await step()
        looked.set()
        if runner.current is not None:
            picked.set()

    monkeypatch.setattr(runner, "step", watched)
    task = asyncio.create_task(runner.run())
    try:
        await asyncio.wait_for(looked.wait(), 2)  # found nothing, now it waits an hour
        await start(db, program_id)
        runner.wake()
        await asyncio.wait_for(picked.wait(), 2)
        assert runner.current is not None
        assert runner.position() == (runner.current.id, 1, 0.0)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def replace(db: Database, run_id: int, program_id: int, phases: list[Phase]) -> None:
    def write(conn: sqlite3.Connection) -> None:
        program = programs.get(conn, program_id)
        assert program is not None
        programs.update(conn, program_id, program.name, phases)
        program_runs.replace_phases(conn, run_id, phases)

    await db.write(write)


async def test_a_changed_running_phase_applies_at_once(db: Database) -> None:
    """Step 4.5: the editor changes the program that runs."""
    runner, clock, program_id = await setup(db)
    run_id = await start(db, program_id)
    await runner.step()
    clock.now += 0.5 * H
    changed = [replace_phase(PHASES[0], temperature=16.0), *PHASES[1:]]
    await replace(db, run_id, program_id, changed)
    await runner.step()
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 16.0
    assert (await stored(db)).climate == settings
    assert runner.position() == (run_id, 1, 0.5 * H)  # the same phase, the same time
    *_, event = await events(db)
    assert event.kind == "program_changed"
    assert event.message == (
        "Reifeprogramm „Salami“ geändert, Phase 1 von 3 gilt sofort. Neue Werte: 16,0 °C "
        "(vorher 18,0 °C)"
    )
    assert event.data["changes"] == {"setpoint_temperature": {"from": 18.0, "to": 16.0}}

    # the next phase comes with its own time
    clock.now += 1.5 * H
    await runner.step()
    assert runner.position() == (run_id, 2, 0.0)
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 14.0


async def test_a_change_of_a_later_phase_waits_for_it(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    run_id = await start(db, program_id)
    await runner.step()
    # by hand, as in "Sollwerte ändern": the program must not take it back
    runner.strategy.apply(
        replace_settings(runner.strategy.settings, setpoint_temperature=17.0),
        runner.strategy.timers,
        None,
        None,
    )
    before = len(await events(db))
    await replace(
        db, run_id, program_id, [PHASES[0], replace_phase(PHASES[1], temperature=12.0), PHASES[2]]
    )
    await runner.step()
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 17.0
    assert len(await events(db)) == before
    clock.now += 2 * H
    await runner.step()
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_temperature == 12.0


async def test_a_shorter_running_phase_ends_at_once(db: Database) -> None:
    runner, clock, program_id = await setup(db)
    run_id = await start(db, program_id, phase=2)
    await runner.step()
    clock.now += 2.5 * H
    await replace(
        db, run_id, program_id, [PHASES[0], replace_phase(PHASES[1], duration_hours=2), PHASES[2]]
    )
    await runner.step()
    assert runner.position() == (run_id, 3, 0.5 * H)
    settings = runner.strategy.settings
    assert settings is not None and settings.setpoint_humidity == 80.0


async def test_values_already_set_are_not_applied_again(db: Database) -> None:
    """Saved with the settings ("Auch in Phase X speichern"): no second change."""
    runner, _clock, program_id = await setup(db)
    run_id = await start(db, program_id)
    await runner.step()
    runner.strategy.apply(
        replace_settings(runner.strategy.settings, setpoint_temperature=16.0),
        runner.strategy.timers,
        None,
        None,
    )
    before = len(await events(db))
    await replace(db, run_id, program_id, [replace_phase(PHASES[0], temperature=16.0), *PHASES[1:]])
    await runner.step()
    assert len(await events(db)) == before
    run = await db.read(program_runs.running)
    assert run is not None and run.phases[0].temperature == 16.0
    assert runner.current is not None and runner.current.phases[0].temperature == 16.0
