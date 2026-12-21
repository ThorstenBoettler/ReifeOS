# SPDX-License-Identifier: GPL-3.0-only
"""Aging programs against Pi-Ager's aging table thread (tests/piager_agingtable_reference.py),
plus examples."""

import importlib.util
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from reifeos.control.climate import Mode
from reifeos.control.program import (
    PhaseChange,
    ProgramTimer,
    changed_values,
    check_phases,
    phase_settings,
    phase_values,
)
from reifeos.control.settings import (
    ClimateSettings,
    FanTimerSettings,
    LightTimerSettings,
    SettingsError,
    TimerSettings,
)
from reifeos.control.timers import LightMode
from reifeos.db.programs import Phase

REFERENCE = Path(__file__).parent / "piager_agingtable_reference.py"

type Written = tuple[int, float, float, float, float, float, float, float]
"""time, mode, temperature, humidity, circulation off, on, exhaust off, on (Pi-Ager's
order of ``write_settings``)."""
type State = tuple[int, int, int]
"""status_agingtable, agingtable_period, agingtable_period_hour"""


def load_reference() -> Any:
    """A fresh copy of Pi-Ager's thread; it keeps its state in module globals."""
    spec = importlib.util.spec_from_file_location("piager_agingtable_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def piager_row(phase: Phase) -> dict[str, Any]:
    return {
        "modus": phase.mode,
        "setpoint_temperature": phase.temperature,
        "setpoint_humidity": phase.humidity,
        "circulation_air_duration": phase.circulation_duration_s,
        "circulation_air_period": phase.circulation_period_s,
        "exhaust_air_duration": phase.exhaust_duration_s,
        "exhaust_air_period": phase.exhaust_period_s,
        "hours": phase.duration_hours,
        "comment": phase.comment,
    }


def piager_config(climate: ClimateSettings, timers: TimerSettings) -> dict[str, float]:
    return {
        "modus": float(climate.mode),
        "setpoint_temperature": climate.setpoint_temperature,
        "setpoint_humidity": climate.setpoint_humidity,
        "circulation_air_duration": float(timers.circulation.on_s),
        "circulation_air_period": float(timers.circulation.off_s),
        "exhaust_air_duration": float(timers.exhaust.on_s),
        "exhaust_air_period": float(timers.exhaust.off_s),
    }


@dataclass
class Scenario:
    """One aging table, how it is started and what happens while it runs.

    Times are seconds of the reference's clock; an hour lasts ``hour_s`` seconds.
    """

    phases: list[Phase]
    climate: ClimateSettings
    timers: TimerSettings
    hour_s: int
    start: tuple[int, int] = (1, 1)
    switch_on: int = 1
    """Second at which the user starts the aging table."""
    switch_off: int | None = None
    """Second at which the user stops it."""
    failure: int | None = None
    """Second at which the power fails (the thread ends without a trace)."""
    downtime: int = 0
    end: int = 100


@dataclass
class Trace:
    written: list[Written] = field(default_factory=list)
    states: dict[int, State] = field(default_factory=dict)
    """State in the database when the second begins (= after the one before)."""
    restart: int | None = None
    """First second of the thread that starts after the power failure."""


FAN_TIMES = [0, 30, 600, 3600, 86_400]


def random_phase(rng: random.Random) -> Phase:
    def maybe[T](value: T) -> T | None:
        return value if rng.random() < 0.6 else None

    return Phase(
        duration_hours=rng.randint(1, 4),
        # no mode 0: Pi-Ager's thread stops with an error there (see the test below)
        mode=maybe(rng.randint(1, 4)),
        temperature=maybe(float(rng.randint(-5, 30))),
        humidity=maybe(float(rng.randint(40, 95))),
        circulation_duration_s=maybe(rng.choice(FAN_TIMES)),
        circulation_period_s=maybe(rng.choice(FAN_TIMES)),
        exhaust_duration_s=maybe(rng.choice(FAN_TIMES)),
        exhaust_period_s=maybe(rng.choice(FAN_TIMES)),
    )


def random_scenario(rng: random.Random) -> Scenario:
    phases = [random_phase(rng) for _ in range(rng.randint(1, 5))]
    climate = ClimateSettings(
        mode=Mode(rng.randint(1, 4)),
        setpoint_temperature=round(rng.uniform(-5, 30), 1),
        setpoint_humidity=round(rng.uniform(40, 95), 1),
    )
    timers = TimerSettings(
        circulation=FanTimerSettings(on_s=rng.choice(FAN_TIMES), off_s=rng.choice(FAN_TIMES)),
        exhaust=FanTimerSettings(on_s=rng.choice(FAN_TIMES), off_s=rng.choice(FAN_TIMES)),
    )
    hour_s = rng.choice([2, 3, 5])
    scenario = Scenario(phases, climate, timers, hour_s, switch_on=rng.randint(1, 3))
    if rng.random() < 0.5:
        scenario.start = (rng.randint(1, len(phases) + 1), rng.randint(1, 5))
    duration = sum(p.duration_hours or 0 for p in phases) * hour_s
    scenario.end = scenario.switch_on + 2 + duration + rng.randint(0, 10)
    what = rng.random()
    if what < 0.3:
        scenario.switch_off = rng.randint(scenario.switch_on + 2, scenario.end)
    elif what < 0.7:
        scenario.failure = rng.randint(scenario.switch_on + 2, scenario.end)
        scenario.downtime = rng.randint(0, 3 * hour_s)
        scenario.end += scenario.downtime + 2
    return scenario


def piager_trace(s: Scenario) -> Trace:
    """Run Pi-Ager's thread through the scenario."""
    ref = load_reference()
    ref.setup([piager_row(p) for p in s.phases], piager_config(s.climate, s.timers), s.hour_s)
    ref.tables["config"]["agingtable_startperiod"] = s.start[0]
    ref.tables["config"]["agingtable_starthour"] = s.start[1]
    trace = Trace()
    thread = ref.cl_aging_thread()

    def tick() -> None:
        t = ref.current_time
        values = ref.tables["current_values"]
        trace.states[t] = (
            int(values["status_agingtable"]),
            int(values["agingtable_period"]),
            int(values["agingtable_period_hour"]),
        )
        if t == s.switch_on:
            values["status_agingtable"] = 1
        if t == s.switch_off:
            values["status_agingtable"] = 0
        if t == s.failure or t >= s.end:
            thread.stop_received = True

    ref.on_tick = tick
    thread.doAgingtableLoop()
    if s.failure is not None and ref.current_time < s.end:
        ref.current_time += s.downtime
        trace.restart = ref.current_time + 1
        thread = ref.cl_aging_thread()
        thread.doAgingtableLoop()
    trace.written = [written(row) for row in ref.written]
    return trace


def written(row: tuple[Any, ...]) -> Written:
    t, mode, temperature, humidity, circulation_off, circulation_on, exhaust_off, exhaust_on = row
    return (
        t,
        float(mode),
        float(temperature),
        float(humidity),
        float(circulation_off),
        float(circulation_on),
        float(exhaust_off),
        float(exhaust_on),
    )


def reifeos_trace(s: Scenario, piager: Trace) -> Trace:
    """The same scenario with ReifeOS' timer and phases, on the seconds Pi-Ager woke up.

    Around them is a model of how Pi-Ager's thread polls: it sees a start in one second
    and applies the first phase in the next, and after a power failure it continues with
    the phase and the hours done that it stored. The service polls in its own way
    (tests/test_control_program_runner.py).
    """
    trace = Trace()
    hours = [p.duration_hours or 0 for p in s.phases]
    climate, timers = s.climate, s.timers
    status, period, hour = 0, 0, 1  # what Pi-Ager keeps in current_values
    stored_elapsed = 0.0
    """Time done in the phase as ReifeOS stores it (whenever the hour changes)."""
    start = s.start  # Pi-Ager resets the start period and hour to 1 once it read them
    alive, step = True, "wait"
    begin: tuple[int, float] = (0, 0.0)
    timer: ProgramTimer | None = None

    def apply(index: int, t: int) -> None:
        nonlocal climate, timers
        new_climate, new_timers = phase_settings(s.phases[index], climate, timers)
        assert new_timers is not None
        climate, timers = new_climate, new_timers
        trace.written.append(
            (
                t,
                float(climate.mode),
                climate.setpoint_temperature,
                climate.setpoint_humidity,
                float(timers.circulation.off_s),
                float(timers.circulation.on_s),
                float(timers.exhaust.off_s),
                float(timers.exhaust.on_s),
            )
        )

    def store(t: int) -> None:
        nonlocal period, hour, stored_elapsed
        assert timer is not None
        period, hour = timer.phase, timer.hour(t)
        stored_elapsed = timer.restart_elapsed_s(t)

    for t in sorted(piager.states):
        trace.states[t] = (status, period, hour)
        if t == s.switch_on:
            status = 1
        if t == s.switch_off:
            status = 0
        if t == piager.restart:
            alive, step = True, "wait"
        if t == s.failure or t >= s.end:
            alive = False
        if not alive:
            continue
        if step == "wait":
            if status == 1:
                if start != (1, 1):
                    fresh = ProgramTimer.start(hours, 0.0, *start, hour_s=s.hour_s)
                    begin = (fresh.phase, fresh.elapsed_s(0.0))
                else:
                    begin = (period, stored_elapsed)
                start = (1, 1)
                period, hour = begin[0], int(begin[1] // s.hour_s) + 1
                step = "start"
        elif status == 0:
            status, period, hour, step, timer = 0, 0, 1, "wait", None
            stored_elapsed = 0.0
        elif step == "start":
            timer = ProgramTimer(hours, *begin, now=t, hour_s=s.hour_s)
            apply(timer.phase, t)
            store(t)
            step = "run"
        else:
            assert timer is not None
            for change in timer.advance(t):
                if change.phase is None:
                    status, period, hour, step, timer = 0, 0, 1, "wait", None
                    stored_elapsed = 0.0
                    break
                apply(change.phase, t)
            if timer is not None:
                store(t)
    return trace


@pytest.mark.parametrize("seed", range(400))
def test_same_phases_and_values_as_pi_ager(seed: int) -> None:
    s = random_scenario(random.Random(seed))
    expected = piager_trace(s)
    actual = reifeos_trace(s, expected)
    assert actual.written == expected.written, s
    assert actual.states == expected.states, s


def test_the_random_scenarios_cover_every_case() -> None:
    starts = clamped = resumed = stopped = finished = 0
    for seed in range(400):
        s = random_scenario(random.Random(seed))
        trace = piager_trace(s)
        starts += bool(trace.written)
        first = s.phases[min(s.start[0], len(s.phases)) - 1]
        clamped += s.start[0] > len(s.phases) or s.start[1] > (first.duration_hours or 0)
        restart = trace.restart
        resumed += restart is not None and any(t >= restart for t, *_ in trace.written)
        stopped += s.switch_off is not None
        finished += s.switch_off is None and trace.states[max(trace.states)] == (0, 0, 1)
    assert starts == 400
    assert clamped > 100
    assert resumed > 60
    assert stopped > 80
    assert finished > 200


def test_pi_ager_stops_at_a_phase_in_mode_0_reifeos_runs_it() -> None:
    climate = ClimateSettings(mode=Mode.AUTOMATIC, setpoint_temperature=12.0)
    timers = TimerSettings()
    phases = [Phase(2, mode=0, temperature=8.0), Phase(1, temperature=6.0)]
    s = Scenario(phases, climate, timers, hour_s=5, end=30)
    with pytest.raises(UnboundLocalError, match="delay_humidify_logstring"):
        piager_trace(s)
    # ReifeOS: both phases
    timer = ProgramTimer.start([2, 1], now=0.0, hour_s=5)
    first, _ = phase_settings(phases[0], climate, timers)
    assert (first.mode, first.setpoint_temperature) == (Mode.COOLING, 8.0)
    assert timer.advance(10.0) == [PhaseChange(1)]
    assert timer.advance(15.0) == [PhaseChange(None)]


# --- examples -------------------------------------------------------------------------


def test_start_beyond_the_end_means_the_last_phase_and_hour() -> None:
    timer = ProgramTimer.start([24, 48], now=1000.0, phase=7, hour=99)
    assert timer.phase == 1
    assert timer.hour(1000.0) == 48
    assert timer.elapsed_s(1000.0) == 47 * 3600
    assert timer.remaining_s(1000.0) == 3600
    with pytest.raises(ValueError, match="from 1"):
        ProgramTimer.start([24], now=0.0, phase=0)
    with pytest.raises(ValueError, match="duration"):
        ProgramTimer([24, 0], 0, 0.0, now=0.0)


def test_phases_follow_each_other_without_drift() -> None:
    timer = ProgramTimer.start([1, 2, 1], now=0.0)
    assert timer.advance(3599.0) == []
    assert timer.hour(3599.0) == 1
    # checked late: the phase still starts at its time
    assert timer.advance(3700.0) == [PhaseChange(1)]
    assert timer.elapsed_s(3700.0) == 100.0
    assert timer.hour(3600.0 + 3600.0) == 2
    # a long gap: every phase that was due, then the end
    assert timer.advance(5 * 3600.0) == [PhaseChange(2), PhaseChange(None)]
    assert timer.finished
    assert timer.advance(6 * 3600.0) == []


def test_after_a_power_failure_the_started_hour_begins_again() -> None:
    timer = ProgramTimer.start([3], now=0.0)
    assert timer.restart_elapsed_s(2.5 * 3600) == 2 * 3600
    resumed = ProgramTimer([3], 0, timer.restart_elapsed_s(2.5 * 3600), now=50_000.0)
    assert resumed.hour(50_000.0) == 3
    # more than the phase lasts: its last hour, as Pi-Ager limits the stored hour
    late = ProgramTimer([3], 0, 4 * 3600, now=0.0)
    assert late.elapsed_s(0.0) == 2 * 3600


CLIMATE = ClimateSettings(
    mode=Mode.COOLING, setpoint_temperature=7.0, setpoint_humidity=75.0, cooling_hysteresis=2.0
)
TIMERS = TimerSettings(
    circulation=FanTimerSettings(on_s=86_400, off_s=0),
    exhaust=FanTimerSettings(on_s=0, off_s=86_400),
    uv=LightTimerSettings(mode=LightMode.INTERVAL, on_s=600, off_s=3600),
)


def test_a_phase_sets_seven_values_and_keeps_the_rest() -> None:
    phase = Phase(24, mode=4, temperature=18.0, circulation_period_s=1800, exhaust_duration_s=600)
    climate, timers = phase_settings(phase, CLIMATE, TIMERS)
    assert climate == CLIMATE.model_copy(
        update={"mode": Mode.AUTOMATIC_DEHUMIDIFYING, "setpoint_temperature": 18.0}
    )
    assert timers == TIMERS.model_copy(
        update={
            "circulation": FanTimerSettings(on_s=86_400, off_s=1800),
            "exhaust": FanTimerSettings(on_s=600, off_s=86_400),
        }
    )
    before, after = phase_values(CLIMATE, TIMERS), phase_values(climate, timers)
    assert changed_values(before, after) == {
        "mode": {"from": 0, "to": 4},
        "setpoint_temperature": {"from": 7.0, "to": 18.0},
        "circulation.off_s": {"from": 0, "to": 1800},
        "exhaust.on_s": {"from": 0, "to": 600},
    }
    # an empty phase changes nothing
    assert phase_settings(Phase(24), CLIMATE, TIMERS) == (CLIMATE, TIMERS)


def test_without_timers_a_phase_with_fan_times_creates_them_with_the_lights_off() -> None:
    assert phase_settings(Phase(24, temperature=12.0), CLIMATE, None)[1] is None
    _, timers = phase_settings(Phase(24, circulation_duration_s=600), CLIMATE, None)
    assert timers is not None
    assert timers.circulation == FanTimerSettings(on_s=600, off_s=0)
    assert timers.exhaust == FanTimerSettings()
    assert timers.uv.mode == timers.light.mode == LightMode.OFF


def test_values_out_of_range_are_refused() -> None:
    with pytest.raises(SettingsError, match="setpoint_humidity"):
        phase_settings(Phase(24, humidity=99.0), CLIMATE, TIMERS)
    with pytest.raises(SettingsError, match="mode"):
        phase_settings(Phase(24, mode=7), CLIMATE, TIMERS)
    phases = [Phase(24, humidity=99.0), Phase(24, temperature=12.0), Phase(1, mode=9)]
    with pytest.raises(SettingsError, match="Phase 1: setpoint_humidity"):
        check_phases(phases, 0, CLIMATE, TIMERS)
    with pytest.raises(SettingsError, match="Phase 3: mode"):
        check_phases(phases, 1, CLIMATE, TIMERS)
    check_phases(phases[:2], 1, CLIMATE, TIMERS)
