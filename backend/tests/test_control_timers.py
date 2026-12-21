# SPDX-License-Identifier: GPL-3.0-only
"""The timers against Pi-Ager's original code (tests/piager_reference.py), plus examples."""

import datetime
import random
from dataclasses import replace
from typing import Any

import pytest

from reifeos.control import (
    ClimateParameters,
    ClimateSettings,
    ClimateStrategy,
    Dehumidification,
    LightMode,
    Mode,
    TimerParameters,
    TimerSettings,
)
from reifeos.control.settings import (
    FanTimerSettings,
    HumidityOffsets,
    LightTimerSettings,
    TemperatureOffsets,
)
from reifeos.control.timers import FanTimer, LightTimer, TimerState, timer_step
from reifeos.core import CabinetStatus
from reifeos.hardware import ClimateReading, Relay
from test_control_climate import PINS, Walk, load_reference, piager_config, random_parameters

START = int(datetime.datetime(2026, 12, 21, 9, 47, 13).timestamp())


def piager_timer_config(t: TimerParameters) -> dict[str, float]:
    """The config table Pi-Ager would have for these timers."""
    config = {
        "circulation_air_duration": float(t.circulation.on_s),
        "circulation_air_period": float(t.circulation.off_s),
        "exhaust_air_duration": float(t.exhaust.on_s),
        "exhaust_air_period": float(t.exhaust.off_s),
        "uv_check": float(t.uv_circulation),
    }
    for name, timer in (("uv", t.uv), ("light", t.light)):
        config |= {
            f"{name}_modus": float(timer.mode),
            f"{name}_duration": float(timer.on_s),
            f"{name}_period": float(timer.off_s),
            f"switch_on_{name}_hour": float(timer.switch_on_hour),
            f"switch_on_{name}_minute": float(timer.switch_on_minute),
        }
    return config


def climate_settings(p: ClimateParameters) -> ClimateSettings:
    """Settings whose parameters() are ``p`` (tables with one row)."""
    sp = p.setpoint_temperature
    return ClimateSettings(
        mode=p.mode,
        setpoint_temperature=sp,
        setpoint_humidity=p.setpoint_humidity,
        cooling_hysteresis=p.cooling_hysteresis,
        heating_hysteresis=p.heating_hysteresis,
        humidifier_hysteresis=p.humidifier_hysteresis,
        dehumidifier_hysteresis=p.dehumidifier_hysteresis,
        saturation_point=p.saturation_point,
        dehumidification=p.dehumidification,
        humidity_check=p.humidity_check,
        humidity_check_hysteresis=p.humidity_check_hysteresis,
        compressor_delay_s=p.compressor_delay_s,
        temperature_offsets=(
            TemperatureOffsets(
                setpoint_temperature=sp,
                cooling_offset=p.cooling_hysteresis_offset,
                heating_offset=p.heating_hysteresis_offset,
            ),
        ),
        humidifier_offsets=(
            HumidityOffsets(
                setpoint_temperature=sp,
                delay_min=p.humidifier_delay_min,
                offset=p.humidifier_hysteresis_offset,
            ),
        ),
        dehumidifier_offsets=(
            HumidityOffsets(
                setpoint_temperature=sp,
                delay_min=p.dehumidifier_delay_min,
                offset=p.dehumidifier_hysteresis_offset,
            ),
        ),
    )


def timer_settings(t: TimerParameters) -> TimerSettings:
    def fan(timer: FanTimer) -> FanTimerSettings:
        return FanTimerSettings(on_s=timer.on_s, off_s=timer.off_s)

    def light(timer: LightTimer) -> LightTimerSettings:
        return LightTimerSettings(
            mode=timer.mode,
            on_s=timer.on_s,
            off_s=timer.off_s,
            switch_on_hour=timer.switch_on_hour,
            switch_on_minute=timer.switch_on_minute,
        )

    return TimerSettings(
        circulation=fan(t.circulation),
        exhaust=fan(t.exhaust),
        uv=light(t.uv),
        light=light(t.light),
        uv_enabled=t.uv_enabled,
        uv_circulation=t.uv_circulation,
    )


def random_fan(rng: random.Random) -> FanTimer:
    return FanTimer(
        on_s=rng.choice((0, 60, 120, 300, 600, 1800)),
        off_s=rng.choice((0, 60, 180, 600, 3600)),
    )


def random_light(rng: random.Random) -> LightTimer:
    return LightTimer(
        mode=rng.choice(list(LightMode)),
        on_s=rng.choice((0, 60, 600, 3600, 5 * 3600)),
        off_s=rng.choice((0, 60, 600, 7200)),
        switch_on_hour=rng.randrange(24),
        switch_on_minute=rng.choice((0, 15, 30, 59)),
    )


def random_timers(rng: random.Random) -> TimerParameters:
    return TimerParameters(
        circulation=random_fan(rng),
        exhaust=random_fan(rng),
        uv=random_light(rng),
        light=random_light(rng),
        uv_enabled=rng.random() > 0.3,
        uv_circulation=rng.random() > 0.5,
    )


class Pair:
    """Pi-Ager's loop and the :class:`ClimateStrategy` side by side on the same inputs."""

    def __init__(self, p: ClimateParameters, t: TimerParameters, *, external: bool) -> None:
        self.reference: Any = load_reference()
        self.reference.second_sensor_name = "SHT3x" if external else "disabled"
        self.reference.config.update(piager_config(p))
        self.now = 0
        self.strategy = ClimateStrategy(
            climate_settings(p),
            clock=lambda: self.now,
            wall_clock=lambda: self.now,
            protect_compressor_at_start=False,
        )
        self.relays = dict.fromkeys(Relay, False)
        self.started = False
        self.set_timers(t)

    def set_timers(self, t: TimerParameters) -> None:
        self.timers = t
        self.reference.config.update(piager_timer_config(t))
        self.reference.current_values["status_uv_manual"] = int(t.uv_enabled)
        self.strategy.apply(self.strategy.settings, timer_settings(t))

    def step(
        self, now: int, climate: ClimateReading, external: ClimateReading | None
    ) -> tuple[dict[Relay, bool], dict[Relay, bool]]:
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
        ref.run_pass()
        on = ref.pi_ager_names.relay_on
        theirs = {relay: ref.pins[pin] == on for relay, pin in PINS.items()}
        theirs[Relay.UV] = ref.globals.requested_state_uv_light == on
        theirs[Relay.LIGHT] = ref.globals.requested_state_light == on
        status = CabinetStatus(climate=climate, climate_external=external, relays=self.relays)
        ours = dict(self.strategy.decide(status))
        self.relays = dict(ours)
        return ours, theirs


def change_one_timer(rng: random.Random, t: TimerParameters) -> TimerParameters:
    match rng.randrange(6):
        case 0:
            return replace(t, circulation=random_fan(rng))
        case 1:
            return replace(t, exhaust=random_fan(rng))
        case 2:
            return replace(t, uv=random_light(rng))
        case 3:
            return replace(t, light=random_light(rng))
        case 4:
            return replace(t, uv_enabled=not t.uv_enabled)
        case _:
            return replace(t, uv_circulation=not t.uv_circulation)


@pytest.mark.parametrize("seed", range(60))
def test_same_switching_as_pi_ager(seed: int) -> None:
    """Fertig-wenn of step 2.4, the timer tests: with the timers running the whole pass
    switches every relay as Pi-Ager's original code does, also when settings change."""
    rng = random.Random(seed)
    p = random_parameters(
        rng, rng.choice(list(Mode)), rng.choice(list(Dehumidification)), rng.random() > 0.5
    )
    t = random_timers(rng)
    external_sensor = rng.random() > 0.5
    pair = Pair(p, t, external=external_sensor)
    walk = Walk(rng, p)
    now = START + rng.randrange(86_400)
    switches = dict.fromkeys(Relay, 0)
    last = dict.fromkeys(Relay, False)
    for i in range(600):
        if rng.random() < 0.02:
            t = change_one_timer(rng, t)
            pair.set_timers(t)
        now += rng.choice((5, 10, 10, 10, 10, 30, 60, 300, 3600))
        climate, external = walk.next()
        ours, theirs = pair.step(now, climate, external if external_sensor else None)
        assert ours == theirs, (i, now, t, pair.strategy.timer_state)
        for relay in Relay:
            switches[relay] += ours[relay] != last[relay]
        last = ours
    assert sum(switches.values()) > 0


def test_the_random_runs_cover_every_timer() -> None:
    """The random timers above switch each of the four relays on and off many times."""
    switches = dict.fromkeys((Relay.CIRCULATION_FAN, Relay.EXHAUST_FAN, Relay.UV, Relay.LIGHT), 0)
    for seed in range(60):
        rng = random.Random(seed)
        t = random_timers(rng)
        state = TimerState.start(t, START)
        now, last = START, dict.fromkeys(switches, False)
        for _ in range(600):
            now += rng.choice((10, 60, 300, 3600))
            decision = timer_step(t, state, now, now)
            for relay in switches:
                switches[relay] += decision[relay] != last[relay]
            last = decision
    assert min(switches.values()) > 100, switches


# --- examples -------------------------------------------------------------------------------


class Timers:
    """The timers alone, with a pass every ``step`` seconds."""

    def __init__(self, t: TimerParameters, start: float = START, step: float = 10) -> None:
        self.t = t
        self.now = start
        self.step_s = step
        self.state = TimerState.start(t, start)

    def run(self, seconds: float) -> list[dict[Relay, bool]]:
        """Passes for ``seconds``, the first one now."""
        decisions = []
        end = self.now + seconds
        while self.now < end:
            decisions.append(timer_step(self.t, self.state, self.now, self.now))
            self.now += self.step_s
        return decisions


def on_times(decisions: list[dict[Relay, bool]], relay: Relay, step: float = 10) -> list[float]:
    """Seconds since the first pass at which ``relay`` switches, alternately on and off."""
    times, last = [], False
    for i, decision in enumerate(decisions):
        if decision[relay] != last:
            times.append(i * step)
            last = decision[relay]
    return times


def test_fan_runs_one_pass_shorter_and_pauses_one_pass_longer() -> None:
    t = TimerParameters(exhaust=FanTimer(on_s=60, off_s=120))
    decisions = Timers(t).run(600)
    # on at 0, off at 60; the pass at 180 ends the pause and restarts the timer, but is
    # still off: from then on 50 s on and 130 s off, every 180 s
    assert on_times(decisions, Relay.EXHAUST_FAN) == [0, 60, 190, 240, 370, 420, 550]


@pytest.mark.parametrize(
    ("timer", "always"),
    [(FanTimer(0, 0), False), (FanTimer(0, 60), False), (FanTimer(60, 0), True)],
)
def test_fan_zero_means_always_off_or_on(timer: FanTimer, always: bool) -> None:
    decisions = Timers(TimerParameters(circulation=timer)).run(300)
    assert {d[Relay.CIRCULATION_FAN] for d in decisions} == {always}


def test_new_fan_settings_restart_with_a_run() -> None:
    t = TimerParameters(circulation=FanTimer(on_s=60, off_s=600))
    timers = Timers(t)
    timers.run(100)
    assert not timer_step(t, timers.state, timers.now, timers.now)[Relay.CIRCULATION_FAN]
    timers.t = replace(t, circulation=FanTimer(on_s=30, off_s=600))
    decisions = timers.run(60)
    assert [d[Relay.CIRCULATION_FAN] for d in decisions] == [True] * 3 + [False] * 3


def test_interval_light_starts_on_and_stays_one_pass_longer() -> None:
    t = TimerParameters(light=LightTimer(mode=LightMode.INTERVAL, on_s=60, off_s=120))
    decisions = Timers(t).run(500)
    # on from 0 to 60 inclusive, off at 70 until 70 + 120
    assert on_times(decisions, Relay.LIGHT) == [0, 70, 190, 260, 380, 450]


def test_interval_light_zero_means_off_or_always_on() -> None:
    def light(on_s: int, off_s: int) -> set[bool]:
        timer = LightTimer(mode=LightMode.INTERVAL, on_s=on_s, off_s=off_s)
        return {d[Relay.LIGHT] for d in Timers(TimerParameters(light=timer)).run(300)}

    assert light(0, 0) == {False}
    assert light(0, 60) == {False}
    assert light(60, 0) == {True}
    off = LightTimer(mode=LightMode.OFF, on_s=60, off_s=0)
    assert {d[Relay.LIGHT] for d in Timers(TimerParameters(light=off)).run(300)} == {False}


def at(hour: int, minute: int, day: int = 21) -> float:
    return datetime.datetime(2026, 12, day, hour, minute).timestamp()


def test_daily_light_switches_at_the_time_of_day() -> None:
    timer = LightTimer(mode=LightMode.DAILY, on_s=3600, switch_on_hour=12, switch_on_minute=30)
    timers = Timers(TimerParameters(light=timer), start=at(8, 0), step=60)
    decisions = timers.run(2 * 86_400)
    switched = [at(8, 0) + s for s in on_times(decisions, Relay.LIGHT, step=60)]
    assert switched == [at(12, 30), at(13, 31), at(12, 30, 22), at(13, 31, 22)]


def test_daily_light_started_during_its_time_is_on_at_once() -> None:
    timer = LightTimer(mode=LightMode.DAILY, on_s=3600, switch_on_hour=12, switch_on_minute=30)
    timers = Timers(TimerParameters(light=timer), start=at(13, 0), step=60)
    decisions = timers.run(3600)
    assert on_times(decisions, Relay.LIGHT, step=60) == [0, 31 * 60]


def test_daily_light_over_midnight_is_missed_after_a_restart_like_pi_ager() -> None:
    """Started at 0:30 with 23:00 for 2 h: Pi-Ager computes today's 23:00 and waits."""
    timer = LightTimer(mode=LightMode.DAILY, on_s=7200, switch_on_hour=23, switch_on_minute=0)
    timers = Timers(TimerParameters(light=timer), start=at(0, 30, 22), step=60)
    decisions = timers.run(86_400)
    switched = [at(0, 30, 22) + s for s in on_times(decisions, Relay.LIGHT, step=60)]
    assert switched == [at(23, 0, 22)]


def test_uv_light_paused_or_with_circulation() -> None:
    uv = LightTimer(mode=LightMode.INTERVAL, on_s=60, off_s=0)  # always on
    paused = Timers(TimerParameters(uv=uv, uv_enabled=False, uv_circulation=True)).run(60)
    assert not any(d[Relay.UV] or d[Relay.CIRCULATION_FAN] for d in paused)
    running = Timers(TimerParameters(uv=uv, uv_circulation=True)).run(60)
    assert all(d[Relay.UV] and d[Relay.CIRCULATION_FAN] for d in running)
    alone = Timers(TimerParameters(uv=uv)).run(60)
    assert all(d[Relay.UV] and not d[Relay.CIRCULATION_FAN] for d in alone)


def test_strategy_adds_the_timers_to_the_climate_control() -> None:
    now = [0.0]
    timers = TimerSettings(
        circulation=FanTimerSettings(on_s=0, off_s=0),
        exhaust=FanTimerSettings(on_s=60, off_s=0),
        uv=LightTimerSettings(mode=LightMode.OFF),
        light=LightTimerSettings(mode=LightMode.INTERVAL, on_s=60, off_s=0),
    )
    strategy = ClimateStrategy(
        ClimateSettings(mode=Mode.COOLING, setpoint_temperature=10),
        timers,
        clock=lambda: now[0],
        wall_clock=lambda: START + now[0],
        protect_compressor_at_start=False,
    )
    cold = strategy.decide(CabinetStatus(climate=ClimateReading(5.0, 70.0)))
    assert cold[Relay.EXHAUST_FAN] and cold[Relay.LIGHT]
    assert not cold[Relay.COOLING] and not cold[Relay.CIRCULATION_FAN]
    warm = strategy.decide(CabinetStatus(climate=ClimateReading(15.0, 70.0)))
    assert warm[Relay.COOLING] and warm[Relay.CIRCULATION_FAN]
    strategy.apply(strategy.settings)  # without timers
    off = strategy.decide(CabinetStatus(climate=ClimateReading(5.0, 70.0)))
    assert not off[Relay.EXHAUST_FAN] and not off[Relay.LIGHT] and not off[Relay.UV]
