# SPDX-License-Identifier: GPL-3.0-only
"""The monitoring against Pi-Ager's original code (tests/piager_monitoring_reference.py)."""

import importlib.util
import itertools
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from reifeos.control.monitoring import (
    SAMPLE_INTERVAL_S,
    HumidifierCheckParameters,
    HumidifierCheckState,
    LimitParameters,
    LimitState,
    Monitor,
    MonitorEvent,
    MonitoringParameters,
    MovingAverage,
    check_humidifier,
    check_limits,
)
from reifeos.control.switch import SwitchAction, SwitchRule
from reifeos.core import CabinetStatus
from reifeos.hardware import ClimateReading, InputReading, Relay

REFERENCE = Path(__file__).parent / "piager_monitoring_reference.py"
SEEDS = range(300)

PIAGER_EVENTS = {
    "Int_Temp_Low_Limit": MonitorEvent.TEMPERATURE_LOW,
    "Int_Temp_High_Limit": MonitorEvent.TEMPERATURE_HIGH,
    "humidifier_failure": MonitorEvent.HUMIDIFIER_FAILURE,
    "ups_bat_low": MonitorEvent.UPS_BATTERY_LOW,
    "ups_bat_ok": MonitorEvent.UPS_BATTERY_OK,
    "powerfail": MonitorEvent.POWER_FAILED,
    "powergood": MonitorEvent.POWER_RESTORED,
    "switch_on": MonitorEvent.SWITCH_CLOSED,
    "switch_off": MonitorEvent.SWITCH_OPENED,
}


def load_reference() -> Any:
    """A fresh copy of Pi-Ager's code; it keeps its state in module globals."""
    spec = importlib.util.spec_from_file_location("piager_monitoring_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- single functions --------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_limits_as_pi_ager(seed: int) -> None:
    rnd = random.Random(seed)
    ref = load_reference()
    low = rnd.choice([-2.0, 0.0, 1.5, 4.0])
    p = LimitParameters(low=low, high=low + rnd.uniform(3, 30), hysteresis=rnd.choice([0, 1, 3]))
    ref.config.update(
        internal_temperature_low_limit=p.low,
        internal_temperature_high_limit=p.high,
        internal_temperature_hysteresis=p.hysteresis,
    )
    state = LimitState()
    temperature = rnd.uniform(p.low - 3, p.high + 3)
    for _ in range(200):
        temperature += rnd.gauss(0, 1.5)
        value = round(temperature, rnd.choice([0, 1, 2]))
        before = len(ref.events)
        ref.check_internal_temperature_limits(value)
        expected = [PIAGER_EVENTS[event] for event, _ in ref.events[before:]]
        assert check_limits(p, state, value) == expected
        assert (state.low_reached, state.high_reached) == (
            ref.internal_temperature_low_limit_reached,
            ref.internal_temperature_high_limit_reached,
        )


@pytest.mark.parametrize("seed", range(50))
def test_means_as_pi_ager(seed: int) -> None:
    rnd = random.Random(seed)
    ref = load_reference()
    length = rnd.randint(1, 60)
    piager = ref.average_data()
    piager.change_maxlen(length)
    ours = MovingAverage(length)
    assert ours.value() is piager.eval_average() is None
    for _ in range(150):
        value = rnd.uniform(-5, 95)
        piager.insert_value(value)
        ours.add(value)
        assert ours.value() == pytest.approx(piager.eval_average(), abs=1e-9)


@pytest.mark.parametrize("seed", SEEDS)
def test_humidifier_check_as_pi_ager(seed: int) -> None:
    rnd = random.Random(seed)
    ref = load_reference()
    active, delay_min, tolerance = rnd.random() < 0.8, rnd.choice([0, 1, 5, 10]), rnd.randint(0, 15)
    p = HumidifierCheckParameters(active=active, delay_s=delay_min * 60, tolerance=tolerance)
    state = HumidifierCheckState()
    setpoint, mode, humidity = rnd.choice([70.0, 80.0, 85.0]), rnd.randint(0, 4), 75.0
    for _ in range(600):
        ref.current_time += 5
        humidity = min(100, max(30, humidity + rnd.gauss(0, 1.5)))
        if rnd.random() < 0.01:
            mode = rnd.randint(0, 4)
        before = len(ref.events)
        ref.check_monitoring_humidifier(
            humidity, setpoint, delay_min, False, mode, tolerance, int(active)
        )
        expected = len(ref.events) > before
        assert check_humidifier(p, state, humidity, setpoint, mode, ref.current_time) is expected
        assert state.timer_running is ref.humidifier_monitoring_delay_timer_running


@pytest.mark.parametrize(
    ("light", "uv", "closed", "light_on", "uv_on"),
    list(itertools.product(range(3), range(3), [False, True], [False, True], [False, True])),
)
def test_switch_as_pi_ager(light: int, uv: int, closed: bool, light_on: bool, uv_on: bool) -> None:
    ref = load_reference()
    ref.inputs["switch"] = not closed  # the switch closes to ground
    # Pi-Ager's relays are on at 0 V (pin level False)
    light_level, uv_level = ref.switch_pass(light, uv, not light_on, not uv_on)
    actions = [SwitchAction.NONE, SwitchAction.OPEN, SwitchAction.CLOSED]
    rule = SwitchRule(light=actions[light], uv=actions[uv])
    desired = {Relay.LIGHT: light_on, Relay.UV: uv_on, Relay.COOLING: True}
    outputs = rule.outputs(desired, InputReading(switch_closed=closed))
    assert (outputs[Relay.LIGHT], outputs[Relay.UV]) == (not light_level, not uv_level)
    assert outputs[Relay.COOLING]  # the switch acts on light and UV light only


def test_the_switch_does_nothing_before_it_was_read() -> None:
    rule = SwitchRule(light=SwitchAction.OPEN, uv=SwitchAction.OPEN)
    desired = {Relay.LIGHT: False, Relay.UV: True}
    assert rule.outputs(desired, None) == desired


# --- the whole monitor, pass for pass like Pi-Ager's main loop ------------------------------


@dataclass
class Setpoint:
    mode: int = 1
    setpoint: float = 80.0

    def humidity_setpoint(self) -> tuple[int, float] | None:
        return self.mode, self.setpoint


@dataclass
class Scenario:
    low: float
    high: float
    hysteresis: float
    temperature_min: int
    humidity_min: int
    humidifier: bool
    delay_min: int
    tolerance: int
    shutdown: bool
    passes: list[tuple[float, float, int, bool, bool, bool]] = field(default_factory=list)
    """Per pass of 5 s: temperature, humidity, mode, battery low, power failed, closed."""


def random_scenario(rnd: random.Random) -> Scenario:
    low = rnd.choice([0.0, 2.0, 5.0])
    scenario = Scenario(
        low=low,
        high=low + rnd.choice([6.0, 10.0, 30.0]),
        hysteresis=rnd.choice([0.5, 1.0, 3.0]),
        temperature_min=rnd.randint(1, 45),
        humidity_min=rnd.randint(1, 45),
        humidifier=rnd.random() < 0.7,
        delay_min=rnd.choice([1, 2, 10]),
        tolerance=rnd.choice([2, 5, 10]),
        shutdown=rnd.random() < 0.5,
    )
    temperature, humidity, mode = rnd.uniform(low - 2, scenario.high + 2), 75.0, 1
    battery = power = closed = False
    for _ in range(rnd.randint(300, 900)):
        temperature += rnd.gauss(0, 0.4)
        humidity = min(100.0, max(30.0, humidity + rnd.gauss(0, 0.8)))
        if rnd.random() < 0.005:
            mode = rnd.randint(0, 4)
        battery = battery != (rnd.random() < 0.05)
        power = power != (rnd.random() < 0.02)
        closed = closed != (rnd.random() < 0.03)
        scenario.passes.append(
            (round(temperature, 2), round(humidity, 1), mode, battery, power, closed)
        )
    return scenario


def piager_events(scenario: Scenario) -> list[tuple[int, str, bool]]:
    """Pi-Ager's main loop, the monitoring part (pi_ager_loop.py lines 2097-2128)."""
    ref = load_reference()
    ref.config.update(
        internal_temperature_low_limit=scenario.low,
        internal_temperature_high_limit=scenario.high,
        internal_temperature_hysteresis=scenario.hysteresis,
        shutdown_on_batlow=int(scenario.shutdown),
    )
    ref.average_data_temp.change_maxlen(scenario.temperature_min)
    ref.average_data_hum.change_maxlen(scenario.humidity_min)
    save_loop, hum_avg = 12, None
    result = []
    for loop, (temperature, humidity, mode, battery, power, closed) in enumerate(scenario.passes):
        before = len(ref.events)
        shutdowns = len(ref.commands)
        if loop % save_loop == 0:
            ref.average_data_temp.insert_value(temperature)
            ref.average_data_hum.insert_value(humidity)
            temp_avg = ref.average_data_temp.eval_average()
            hum_avg = ref.average_data_hum.eval_average()
            temperature_avg = int((temp_avg * 100) + 0.5) / 100.0
            ref.check_internal_temperature_limits(temperature_avg)
        ref.inputs.update(ups_bat_low=not battery, power_monitor=not power, switch=not closed)
        ref.generate_ups_bat_events()
        ref.generate_power_monitor_events()
        ref.generate_switch_event()
        ref.check_monitoring_humidifier(
            hum_avg,
            80.0,
            scenario.delay_min,
            False,
            mode,
            scenario.tolerance,
            int(scenario.humidifier),
        )
        shutdown = len(ref.commands) > shutdowns
        for event, _ in ref.events[before:]:
            result.append((loop, event, shutdown and event == "ups_bat_low"))
        ref.current_time += 5
    return result


def reifeos_events(scenario: Scenario) -> list[tuple[int, str, bool]]:
    now = 0.0
    climate = Setpoint()
    parameters = MonitoringParameters(
        limits=LimitParameters(scenario.low, scenario.high, scenario.hysteresis),
        temperature_average_min=scenario.temperature_min,
        humidity_average_min=scenario.humidity_min,
        humidifier=HumidifierCheckParameters(
            scenario.humidifier, scenario.delay_min * 60, scenario.tolerance
        ),
        shutdown_on_battery_low=scenario.shutdown,
    )
    monitor = Monitor(parameters, climate, clock=lambda: now)
    result = []
    for loop, (temperature, humidity, mode, battery, power, closed) in enumerate(scenario.passes):
        climate.mode = mode
        status = CabinetStatus(
            climate=ClimateReading(temperature, humidity),
            inputs=InputReading(switch_closed=closed, battery_low=battery, power_failed=power),
        )
        for event in monitor.check(status):
            shutdown = bool(event.data and event.data.get("shutdown"))
            result.append((loop, str(event.kind), shutdown))
        now += 5
    return result


@pytest.mark.parametrize("seed", range(120))
def test_same_events_as_pi_ager(seed: int) -> None:
    scenario = random_scenario(random.Random(seed))
    expected = [
        (loop, str(PIAGER_EVENTS[event]), shutdown)
        for loop, event, shutdown in piager_events(scenario)
    ]
    assert reifeos_events(scenario) == expected


def test_the_scenarios_cover_every_event() -> None:
    seen: dict[str, int] = {}
    for seed in range(120):
        for _, event, shutdown in piager_events(random_scenario(random.Random(seed))):
            seen[event] = seen.get(event, 0) + 1
            if shutdown:
                seen["shutdown"] = seen.get("shutdown", 0) + 1
    assert set(seen) == {*PIAGER_EVENTS, "shutdown"}
    assert min(seen.values()) >= 20, seen


def test_a_minute_between_samples() -> None:
    assert SAMPLE_INTERVAL_S == 12 * 5  # Pi-Ager: every 12 passes of 5 s


# --- messages ------------------------------------------------------------------------------


def test_messages() -> None:
    now = 0.0
    parameters = MonitoringParameters(
        limits=LimitParameters(low=2.0, high=10.0, hysteresis=1.0),
        humidifier=HumidifierCheckParameters(active=True, delay_s=600, tolerance=5),
        shutdown_on_battery_low=True,
    )
    monitor = Monitor(parameters, Setpoint(mode=1, setpoint=80.0), clock=lambda: now)

    def check(temperature: float, humidity: float, **inputs: bool) -> list[tuple[str, str]]:
        status = CabinetStatus(
            climate=ClimateReading(temperature, humidity), inputs=InputReading(**inputs)
        )
        return [(str(e.kind), e.message) for e in monitor.check(status)]

    assert check(10.5, 70.0) == [
        (
            "temperature_high",
            "Die Temperatur im Schrank hat die Obergrenze von 10,0 °C erreicht: 10,50 °C im "
            "Mittel der letzten 40 min.",
        )
    ]
    assert check(10.5, 70.0, switch_closed=True, power_failed=True) == [
        ("power_failed", "Die Stromversorgung ist ausgefallen."),
        ("switch_closed", "Der Schalter ist geschlossen."),
    ]
    assert check(10.5, 70.0) == [
        ("power_restored", "Die Stromversorgung ist wieder da."),
        ("switch_opened", "Der Schalter ist offen."),
    ]
    events = [check(10.5, 70.0, battery_low=True) for _ in range(3)]
    assert events[:2] == [[], []]
    assert events[2] == [
        ("ups_battery_low", "Die USV meldet einen schwachen Akku. Der Raspberry Pi fährt herunter.")
    ]
    now += 601
    assert check(10.5, 70.0, battery_low=True) == [
        (
            "humidifier_failure",
            "Die Feuchte bleibt seit 10 min mehr als 5,0 % unter dem Sollwert von 80,0 % "
            "(70,0 % im Mittel): vielleicht arbeitet der Befeuchter nicht.",
        )
    ]
    events = [check(10.5, 80.0) for _ in range(3)]
    assert events[2] == [("ups_battery_ok", "Der Akku der USV ist wieder in Ordnung.")]


def test_inputs_are_watched_when_the_climate_sensor_fails() -> None:
    monitor = Monitor(MonitoringParameters(), Setpoint(), clock=lambda: 0.0)
    status = CabinetStatus(climate=None, inputs=InputReading(power_failed=True))
    assert [e.kind for e in monitor.check(status)] == [MonitorEvent.POWER_FAILED]
    assert monitor.temperature.value() is None  # no reading, no sample


def test_while_stopped_only_the_means_and_the_inputs_go_on() -> None:
    now = 0.0
    parameters = MonitoringParameters(
        limits=LimitParameters(low=2.0, high=10.0, hysteresis=1.0),
        humidifier=HumidifierCheckParameters(active=True, delay_s=600, tolerance=5),
    )
    monitor = Monitor(parameters, Setpoint(mode=1, setpoint=80.0), clock=lambda: now)

    def check(running: bool, **inputs: bool) -> list[MonitorEvent]:
        status = CabinetStatus(
            climate=ClimateReading(12.0, 60.0), inputs=InputReading(**inputs), running=running
        )
        return [MonitorEvent(e.kind) for e in monitor.check(status)]

    assert check(False, power_failed=True) == [MonitorEvent.POWER_FAILED]
    assert monitor.temperature.value() == 12.0  # the means go on
    now += 601
    assert check(False) == [MonitorEvent.POWER_RESTORED]  # no limit, no humidifier check
    assert monitor.humidifier == HumidifierCheckState()
    now += SAMPLE_INTERVAL_S
    assert check(True) == [MonitorEvent.TEMPERATURE_HIGH]  # started again
    now += 300
    assert check(True) == []  # the humidifier's ten minutes begin with the start
    now += 301
    assert check(True) == [MonitorEvent.HUMIDIFIER_FAILURE]


def test_changed_settings_keep_the_means() -> None:
    """Step 3.2: the API changes the monitoring while the service runs."""
    average = MovingAverage(4)
    for value in (1.0, 2.0, 3.0, 4.0):
        average.add(value)
    average.resize(2)
    assert average.value() == 3.5  # the newest two
    average.resize(5)
    average.add(6.0)
    assert average.value() == 13 / 3

    monitor = Monitor(MonitoringParameters(), Setpoint(), clock=lambda: 0.0)
    monitor.temperature.add(12.0)
    monitor.reconfigure(
        MonitoringParameters(limits=LimitParameters(high=20.0), temperature_average_min=3)
    )
    assert monitor.parameters.limits.high == 20.0
    assert monitor.temperature._values.maxlen == 3
    assert monitor.temperature.value() == 12.0
