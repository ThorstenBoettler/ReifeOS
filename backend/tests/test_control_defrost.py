# SPDX-License-Identifier: GPL-3.0-only
"""Defrosting, the compressor delay and the compressor check against Pi-Ager's original
code (tests/piager_reference.py), plus examples."""

import random
from dataclasses import dataclass, replace
from typing import Any

import pytest

from reifeos.config import CompressorFault, CoreSettings
from reifeos.control import (
    ClimateParameters,
    ClimateStrategy,
    CompressorCheckSettings,
    DefrostSettings,
    Dehumidification,
    LightMode,
    Mode,
    TimerParameters,
)
from reifeos.control.compressor_check import (
    CompressorCheckParameters,
    CompressorCheckState,
    CompressorFailure,
    compressor_check,
)
from reifeos.control.defrost import (
    DefrostEvent,
    DefrostParameters,
    DefrostState,
    defrost_check,
    defrost_timer,
)
from reifeos.control.timers import FanTimer, LightTimer
from reifeos.core import CabinetStatus, Core
from reifeos.db import Database, history
from reifeos.hardware import ClimateReading, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from test_control_climate import CABINET, PINS, Cabinet, load_reference, piager_config
from test_control_climate import random_parameters as random_climate
from test_control_timers import (
    START,
    climate_settings,
    piager_timer_config,
    random_timers,
    timer_settings,
)

PIAGER_EVENTS = {
    "Defrost_started": "defrost_started",
    "Defrost_stopped": "defrost_stopped",
    "cooler_turned_on_failure": "compressor_not_running",
    "cooler_turned_off_failure": "compressor_not_stopping",
}


def defrost_settings(d: DefrostParameters) -> DefrostSettings:
    return DefrostSettings(
        active=d.active,
        temperature_offset=d.temperature_offset,
        cycle_hours=d.cycle_hours,
        temperature_limit=d.temperature_limit,
        circulation=d.circulation,
    )


def check_settings(c: CompressorCheckParameters) -> CompressorCheckSettings:
    return CompressorCheckSettings(
        active=c.active, threshold_a=c.threshold_a, repeat_min=c.repeat_min
    )


@dataclass(frozen=True)
class Setup:
    climate: ClimateParameters
    timers: TimerParameters
    defrost: DefrostParameters
    check: CompressorCheckParameters


class Pair:
    """Pi-Ager's loop and the :class:`ClimateStrategy` side by side on the same inputs,
    with defrosting and the compressor check."""

    def __init__(self, setup: Setup, *, external: bool = False) -> None:
        self.reference: Any = load_reference()
        self.reference.second_sensor_name = "SHT3x" if external else "disabled"
        self.now = 0.0
        self.strategy = ClimateStrategy(
            None,
            clock=lambda: self.now,
            wall_clock=lambda: self.now,
            protect_compressor_at_start=False,
        )
        self.relays = dict.fromkeys(Relay, False)
        self.started = False
        self.configure(setup)

    def configure(self, setup: Setup) -> None:
        self.setup = setup
        ref = self.reference
        ref.config.update(piager_config(setup.climate))
        ref.config.update(piager_timer_config(setup.timers))
        ref.current_values["status_uv_manual"] = int(setup.timers.uv_enabled)
        d, c = setup.defrost, setup.check
        ref.defrost.update(
            active=int(d.active),
            temperature=d.temperature_offset,
            cycle_hours=d.cycle_hours,
            temp_limit=d.temperature_limit,
            circulate_air=int(d.circulation),
        )
        ref.current_check.update(
            current_check_active=int(c.active),
            current_threshold=c.threshold_a,
            repeat_event_cycle=c.repeat_min,
        )
        self.strategy.apply(
            climate_settings(setup.climate),
            timer_settings(setup.timers),
            defrost_settings(d),
            check_settings(c),
        )

    def step(
        self,
        now: float,
        climate: ClimateReading,
        current: float | None,
        external: ClimateReading | None = None,
    ) -> tuple[tuple[dict[Relay, bool], list[str]], tuple[dict[Relay, bool], list[str]]]:
        """One pass of both; returns (relays, events) of ReifeOS and of Pi-Ager."""
        ref = self.reference
        if not self.started:
            ref.start(now)
            self.started = True
        self.now = ref.current_time = now
        if external is None:
            ref.set_sensors(climate.temperature, climate.humidity)
        else:
            ref.set_sensors(
                climate.temperature, climate.humidity, external.temperature, external.humidity
            )
        ref.current_values["temperature_meat4"] = current
        ref.events.clear()
        ref.run_pass()
        on = ref.pi_ager_names.relay_on
        theirs = {relay: ref.pins[pin] == on for relay, pin in PINS.items()}
        theirs[Relay.UV] = ref.globals.requested_state_uv_light == on
        theirs[Relay.LIGHT] = ref.globals.requested_state_light == on
        their_events = [PIAGER_EVENTS[event] for event in ref.events]
        status = CabinetStatus(
            climate=climate,
            climate_external=external,
            relays=self.relays,
            compressor_current=current,
        )
        ours = dict(self.strategy.decide(status))
        our_events = [str(event.kind) for event in self.strategy.take_events()]
        self.relays = dict(ours)
        return (ours, our_events), (theirs, their_events)


# --- random runs against Pi-Ager -------------------------------------------------------------


def random_defrost(rng: random.Random, setpoint: float) -> DefrostParameters:
    return DefrostParameters(
        active=rng.random() > 0.2,
        temperature_offset=rng.choice((1.0, 2.0, 2.5, 4.0)),
        cycle_hours=rng.choice((1, 1, 2, 6)),
        temperature_limit=setpoint + rng.choice((-1.0, 0.0, 1.0, 5.0, 20.0, 20.0)),
        circulation=rng.random() > 0.5,
    )


def random_check(rng: random.Random) -> CompressorCheckParameters:
    return CompressorCheckParameters(
        active=rng.random() > 0.2,
        threshold_a=rng.choice((0.5, 1.0, 1.5)),
        repeat_min=rng.choice((1, 5, 15)),
    )


def change_one_setting(rng: random.Random, setup: Setup) -> Setup:
    d, c = setup.defrost, setup.check
    match rng.randrange(8):
        case 0:
            return replace(setup, defrost=replace(d, active=not d.active))
        case 1:
            return replace(setup, defrost=replace(d, cycle_hours=rng.choice((1, 2, 3))))
        case 2:
            return replace(setup, defrost=replace(d, temperature_offset=rng.choice((1.0, 3.0))))
        case 3:
            return replace(setup, defrost=replace(d, circulation=not d.circulation))
        case 4:
            return replace(setup, check=replace(c, active=not c.active))
        case 5:
            return replace(setup, check=replace(c, threshold_a=rng.choice((0.5, 1.0, 1.5))))
        case 6:
            delay = rng.choice((0, 10, 60, 120))
            return replace(setup, climate=replace(setup.climate, compressor_delay_s=delay))
        case _:
            return replace(setup, timers=random_timers(rng))


class Physics:
    """Readings that follow the relays a little, so the compressor cycles and defrosts
    end, plus a current sensor and a compressor that fails now and then."""

    def __init__(self, rng: random.Random, p: ClimateParameters) -> None:
        self.rng = rng
        self.temperature = p.setpoint_temperature + rng.uniform(-2, 2)
        self.humidity = p.setpoint_humidity + rng.uniform(-10, 10)
        self.fault = CompressorFault.NONE

    def running(self, relays: dict[Relay, bool]) -> bool:
        if self.fault is CompressorFault.NONE:
            return relays[Relay.COOLING]
        return self.fault is CompressorFault.NO_STOP

    def next(self, relays: dict[Relay, bool]) -> tuple[ClimateReading, float | None]:
        rng = self.rng
        if rng.random() < 0.01:
            self.fault = rng.choice(list(CompressorFault))
        running = self.running(relays)
        self.temperature += rng.gauss(0.05, 0.15)
        self.temperature += 0.4 * relays[Relay.HEATING] - 0.4 * running
        self.humidity = min(100, max(0, self.humidity + rng.gauss(0, 1.5)))
        digits = rng.choice((1, 3))  # on a 0.1 grid readings hit a threshold exactly
        climate = ClimateReading(round(self.temperature, digits), round(self.humidity, digits))
        if rng.random() < 0.03:
            return climate, None
        current = rng.uniform(1.0, 2.0) if running else rng.uniform(0.0, 0.4)
        return climate, round(current, 2)


@pytest.mark.parametrize("seed", range(40))
def test_same_switching_and_events_as_pi_ager(seed: int) -> None:
    """Fertig-wenn of step 2.5, part one: with defrosting, the compressor delay and the
    compressor check the whole pass switches every relay and reports the same events as
    Pi-Ager's original code, also when settings change and the compressor fails."""
    rng = random.Random(seed)
    p = random_climate(
        rng, rng.choice(list(Mode)), rng.choice(list(Dehumidification)), rng.random() > 0.5
    )
    setup = Setup(
        p, random_timers(rng), random_defrost(rng, p.setpoint_temperature), random_check(rng)
    )
    pair = Pair(setup)
    physics = Physics(rng, p)
    now = float(START + rng.randrange(86_400))
    for i in range(1500):
        if rng.random() < 0.01:
            pair.configure(change_one_setting(rng, pair.setup))
        now += rng.choice((5, 10, 10, 10, 10, 10, 30, 60, 300, 3600))
        climate, current = physics.next(pair.relays)
        ours, theirs = pair.step(now, climate, current)
        assert ours == theirs, (i, now, pair.setup, pair.strategy.defrost_state)


@pytest.mark.parametrize("seed", range(20))
def test_same_switching_with_fractions_of_a_second(seed: int) -> None:
    """Pi-Ager's timers count whole seconds (``int(time.time())``), a real clock does not:
    with passes at any fraction of a second, every timer that starts anew (defrost
    cycle, fans, compressor delay, humidifier block) still runs exactly like Pi-Ager's
    (step 2.12 found the defrost cycle moving by about a minute in eight weeks)."""
    rng = random.Random(1000 + seed)
    p = random_climate(
        rng, rng.choice(list(Mode)), rng.choice(list(Dehumidification)), rng.random() > 0.5
    )
    defrost = replace(random_defrost(rng, p.setpoint_temperature), cycle_hours=1)
    setup = Setup(p, random_timers(rng), defrost, random_check(rng))
    pair = Pair(setup)
    physics = Physics(rng, p)
    now = START + rng.random() * 86_400
    for i in range(1500):
        now += rng.choice((5, 6, 6, 6, 7, 10, 30, 61, 300)) + rng.random()
        climate, current = physics.next(pair.relays)
        ours, theirs = pair.step(now, climate, current)
        assert ours == theirs, (i, now, pair.setup, pair.strategy.defrost_state)


def events_of_a_random_run(seed: int) -> list[str]:
    """The events of the run of ``seed`` above, ReifeOS alone (the same random numbers)."""
    rng = random.Random(seed)
    p = random_climate(
        rng, rng.choice(list(Mode)), rng.choice(list(Dehumidification)), rng.random() > 0.5
    )
    setup = Setup(
        p, random_timers(rng), random_defrost(rng, p.setpoint_temperature), random_check(rng)
    )
    now = float(START + rng.randrange(86_400))
    strategy = ClimateStrategy(
        None, clock=lambda: now, wall_clock=lambda: now, protect_compressor_at_start=False
    )

    def configure(setup: Setup) -> None:
        strategy.apply(
            climate_settings(setup.climate),
            timer_settings(setup.timers),
            defrost_settings(setup.defrost),
            check_settings(setup.check),
        )

    configure(setup)
    physics = Physics(rng, p)
    relays = dict.fromkeys(Relay, False)
    events = []
    for _ in range(1500):
        if rng.random() < 0.01:
            setup = change_one_setting(rng, setup)
            configure(setup)
        now += rng.choice((5, 10, 10, 10, 10, 10, 30, 60, 300, 3600))
        climate, current = physics.next(relays)
        status = CabinetStatus(climate=climate, relays=relays, compressor_current=current)
        relays = dict(strategy.decide(status))
        events += [str(event.kind) for event in strategy.take_events()]
    return events


def test_the_random_runs_cover_defrosting_and_both_failures() -> None:
    """The runs above defrost and report both compressor failures many times."""
    seen = {str(kind): 0 for kind in [*DefrostEvent, *CompressorFailure]}
    for seed in range(40):
        for event in events_of_a_random_run(seed):
            seen[event] += 1
    assert min(seen.values()) > 20, seen


# --- whole runs in the simulated cabinet ---------------------------------------------------------

# Thorsten's cabinet: cooling at 7 °C, circulation fan always on, UV light paused, light off
THORSTEN = Setup(
    replace(CABINET, mode=Mode.COOLING),
    TimerParameters(
        circulation=FanTimer(on_s=86_400, off_s=0),
        exhaust=FanTimer(on_s=0, off_s=86_400),
        uv=LightTimer(mode=LightMode.INTERVAL, on_s=86_400, off_s=0),
        light=LightTimer(mode=LightMode.OFF, on_s=0, off_s=86_400),
        uv_enabled=False,
    ),
    DefrostParameters(
        active=True, temperature_offset=4.0, cycle_hours=6, temperature_limit=8.0, circulation=True
    ),
    CompressorCheckParameters(active=True, threshold_a=1.0, repeat_min=15),
)


class Run:
    """The pair above controlling the simulated cabinet, one pass every 10 s."""

    def __init__(self, setup: Setup) -> None:
        self.time = 0.0
        self.cabinet = SimulatedCabinet(
            meat_probe_count=0, scale_count=0, clock=lambda: self.time, started_at=START
        )
        self.hardware = build_simulated_hardware(self.cabinet, display=False, camera=False)
        self.pair = Pair(setup)
        self.passes: list[tuple[float, float, dict[Relay, bool], list[str]]] = []
        self.defrosting: list[float] = []

    async def run(self, seconds: float) -> None:
        end = self.time + seconds
        while self.time < end:
            self.time += 10
            climate = await self.hardware.climate.read()
            assert self.hardware.current_sensor is not None
            current = await self.hardware.current_sensor.read()
            ours, theirs = self.pair.step(START + self.time, climate, current)
            assert ours == theirs, (self.time, climate, current)
            relays, events = ours
            for relay, on in relays.items():
                await self.hardware.relays.set(relay, on)
            self.passes.append((self.time, climate.temperature, relays, events))
            if self.pair.strategy.defrosting:
                self.defrosting.append(self.time)

    def events(self) -> list[tuple[float, str]]:
        return [(t, event) for t, _, _, events in self.passes for event in events]


@pytest.mark.parametrize("circulation", [True, False])
async def test_a_complete_defrost_cycle_as_pi_ager(circulation: bool) -> None:
    """Fertig-wenn of step 2.5, part two: a whole defrost cycle in the simulated cabinet,
    pass by pass as Pi-Ager's original code switches it.

    After six hours the compressor stops and the heater warms the cabinet to 11 °C
    (7 °C plus 4 K); the circulation fan runs only if the defrost settings say so, its
    timer has no say. Then the compressor cools down again.
    """
    setup = replace(THORSTEN, defrost=replace(THORSTEN.defrost, circulation=circulation))
    run = Run(setup)
    await run.run(7 * 3600)

    events = run.events()
    assert [event for _, event in events] == ["defrost_started", "defrost_stopped"]
    (started, _), (stopped, _) = events
    assert 6 * 3600 <= started <= 6 * 3600 + 20  # the cycle runs out, the next pass starts
    assert 5 * 60 < stopped - started < 60 * 60  # about 0.3 K per minute
    for t, temperature, relays, _ in run.passes:
        if started <= t < stopped:
            assert not relays[Relay.COOLING] and relays[Relay.HEATING]
            assert relays[Relay.CIRCULATION_FAN] is circulation
            assert temperature < 11.0
        else:
            assert not relays[Relay.HEATING] and relays[Relay.CIRCULATION_FAN]
    assert run.defrosting == [t for t, _, _, _ in run.passes if started <= t < stopped]
    end_temperature, end_relays = next((tp, r) for t, tp, r, _ in run.passes if t == stopped)
    assert end_temperature >= 11.0
    assert end_relays[Relay.COOLING], "defrosting does not start the compressor delay"
    before = [relays[Relay.COOLING] for t, _, relays, _ in run.passes if t < started]
    assert any(before) and not all(before)  # it cycled before


async def test_a_cooling_failure_as_pi_ager() -> None:
    """Fertig-wenn of step 2.5, part three: the compressor stops working, the alarm comes
    after three passes with the relay on and repeats every 15 minutes, as in Pi-Ager."""
    run = Run(replace(THORSTEN, defrost=replace(THORSTEN.defrost, active=False)))
    await run.run(3600)
    assert run.events() == []
    run.cabinet.compressor_fault = CompressorFault.NO_START
    await run.run(3600)
    run.cabinet.compressor_fault = CompressorFault.NONE
    await run.run(1800)

    alarms = [t for t, event in run.events() if event == "compressor_not_running"]
    assert [event for _, event in run.events()] == ["compressor_not_running"] * len(alarms)
    cooling = {t: relays[Relay.COOLING] for t, _, relays, _ in run.passes}
    # the first pass that measured the failed compressor with the relay on for three passes
    first = next(t for t in cooling if t > 3600 and all(cooling[t - k] for k in (0, 10, 20)))
    expected = [first + k * 900 for k in range(8) if first + k * 900 <= 2 * 3600]
    assert alarms == expected
    assert len(alarms) == 4  # repaired after an hour: no more alarms


async def test_a_compressor_that_does_not_stop_as_pi_ager() -> None:
    run = Run(replace(THORSTEN, defrost=replace(THORSTEN.defrost, active=False)))
    await run.run(1800)
    run.cabinet.compressor_fault = CompressorFault.NO_STOP
    await run.run(3600)
    kinds = {event for _, event in run.events()}
    assert kinds == {"compressor_not_stopping"}


async def test_the_core_logs_defrosting_and_compressor_alarms(db: Database) -> None:
    now = [0.0]
    cabinet = SimulatedCabinet(meat_probe_count=0, scale_count=0, clock=lambda: now[0])
    hardware = build_simulated_hardware(cabinet, display=False, camera=False)
    strategy = ClimateStrategy(
        climate_settings(replace(CABINET, mode=Mode.COOLING, setpoint_temperature=4.0)),
        defrost=defrost_settings(replace(THORSTEN.defrost, cycle_hours=1)),
        compressor_check=check_settings(THORSTEN.check),
        clock=hardware.clock,
    )
    core = Core(CoreSettings(), hardware, db, strategy=strategy)

    async def run(passes: int) -> None:
        for _ in range(passes):
            now[0] += 10
            await core.measure_once()
            await core.control_once()

    await run(400)  # cooled down from 20 °C, defrosted after an hour
    cabinet.compressor_fault = CompressorFault.NO_START
    await run(100)
    events = await db.read(lambda c: history.events(c, limit=1000))
    kinds = [e.kind for e in events]
    assert "compressor_not_running" in kinds and "defrost_started" in kinds
    alarm = next(e for e in events if e.kind == "compressor_not_running")
    assert alarm.severity == "alarm" and alarm.data["current"] == 0.0
    assert "läuft nicht" in alarm.message
    started = next(e for e in events if e.kind == "defrost_started")
    assert started.severity == "info" and started.data["until"] == 8.0


# --- examples -----------------------------------------------------------------------------------


def test_compressor_stays_off_for_the_delay() -> None:
    cabinet = Cabinet(CABINET)  # 60 s delay
    assert cabinet.run(8.0, 80)[Relay.COOLING]
    assert not cabinet.run(7.0, 80)[Relay.COOLING]
    assert not cabinet.run(9.0, 80)[Relay.COOLING]  # 10 s after switching off
    assert not cabinet.run(9.0, 80, seconds=40)[Relay.COOLING]
    assert cabinet.run(9.0, 80)[Relay.COOLING]  # 60 s
    cabinet = Cabinet(replace(CABINET, compressor_delay_s=0))
    cabinet.run(8.0, 80)
    cabinet.run(7.0, 80)
    assert cabinet.run(9.0, 80)[Relay.COOLING]


def test_compressor_waits_after_the_start_and_after_the_safe_state() -> None:
    now = [0.0]
    strategy = ClimateStrategy(climate_settings(CABINET), clock=lambda: now[0])
    warm = ClimateReading(10.0, 75.0)
    relays = dict.fromkeys(Relay, False)

    def decide(seconds: float) -> bool:
        nonlocal relays
        now[0] += seconds
        relays = dict(strategy.decide(CabinetStatus(climate=warm, relays=relays)))
        return relays[Relay.COOLING]

    assert not decide(10)  # it may have run until just before the start
    assert not decide(50)
    assert decide(10)
    relays = dict.fromkeys(Relay, False)  # the safe state switched everything off
    assert not decide(10)
    assert not decide(50)
    assert decide(10)


def test_defrost_check_stops_and_starts_anew() -> None:
    p = DefrostParameters()  # every 6 h until setpoint + 4 K, only below 8 °C
    state = DefrostState.start(p, 0)
    assert defrost_check(p, state, 5.0, 4.0) is None
    defrost_timer(p, state, 6 * 3600 - 1)
    assert not state.cycle_elapsed
    defrost_timer(p, state, 6 * 3600)
    assert defrost_check(p, state, 5.0, 4.0) is DefrostEvent.STARTED and state.defrosting
    assert defrost_check(p, state, 5.0, 8.99) is None and state.defrosting
    # a setpoint at the limit ends it at once and the cycle starts over
    assert defrost_check(p, state, 8.0, 8.99) is DefrostEvent.STOPPED
    assert not state.cycle_elapsed
    # a new cycle length restarts the cycle
    defrost_timer(replace(p, cycle_hours=1), state, 7 * 3600)
    defrost_timer(replace(p, cycle_hours=1), state, 8 * 3600 - 1)
    assert not state.cycle_elapsed
    defrost_timer(replace(p, cycle_hours=1), state, 8 * 3600)
    assert defrost_check(p, state, 5.0, 9.0) is None  # already warm enough: done at once
    assert not state.cycle_elapsed


def test_compressor_check_needs_three_passes_with_a_reading() -> None:
    p = CompressorCheckParameters(repeat_min=1)
    state = CompressorCheckState()
    assert compressor_check(p, state, True, 0.0, 0) is None
    assert compressor_check(p, state, True, None, 10) is None  # no reading: start over
    assert compressor_check(p, state, True, 0.0, 20) is None
    assert compressor_check(p, state, True, 0.0, 30) is None
    assert compressor_check(p, state, True, 0.0, 40) is CompressorFailure.NOT_RUNNING
    assert compressor_check(p, state, True, 0.0, 50) is None
    assert compressor_check(p, state, True, 0.0, 100) is CompressorFailure.NOT_RUNNING
    assert compressor_check(p, state, True, 1.2, 110) is None  # runs again
    assert compressor_check(p, state, True, 0.0, 120) is CompressorFailure.NOT_RUNNING
    off = replace(p, active=False)
    assert compressor_check(off, state, True, 0.0, 130) is None
    assert not state.relay_history
