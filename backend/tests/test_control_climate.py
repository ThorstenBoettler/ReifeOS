# SPDX-License-Identifier: GPL-3.0-only
"""The climate control against Pi-Ager's original code (tests/piager_reference.py)."""

import importlib.util
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from reifeos.control import ClimateParameters, ClimateSettings, ClimateState, control_step
from reifeos.control.climate import (
    Dehumidification,
    Mode,
    absolute_humidity,
    humidifier_off_at,
    humidifier_on_at,
    interpolate,
)
from reifeos.control.settings import HumidityOffsets, TemperatureOffsets
from reifeos.hardware import ClimateReading, Relay

REFERENCE = Path(__file__).parent / "piager_reference.py"

# Pi-Ager's GPIO pins (pi_ager_gpio_config.py), as in the reference
PINS = {
    Relay.HEATING: 3,
    Relay.COOLING: 4,
    Relay.HUMIDIFIER: 18,
    Relay.DEHUMIDIFIER: 7,
    Relay.CIRCULATION_FAN: 24,
    Relay.EXHAUST_FAN: 23,
}


def load_reference() -> Any:
    """A fresh copy of Pi-Ager's code; it keeps its state in module globals."""
    spec = importlib.util.spec_from_file_location("piager_reference", REFERENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def piager_config(p: ClimateParameters) -> dict[str, float]:
    """The config table Pi-Ager would have for these parameters."""
    return {
        "modus": float(p.mode),
        "setpoint_temperature": p.setpoint_temperature,
        "setpoint_humidity": p.setpoint_humidity,
        "cooling_hysteresis": p.cooling_hysteresis,
        "heating_hysteresis": p.heating_hysteresis,
        "cooling_hysteresis_offset": p.cooling_hysteresis_offset,
        "heating_hysteresis_offset": p.heating_hysteresis_offset,
        "humidifier_hysteresis": p.humidifier_hysteresis,
        "humidifier_hysteresis_offset": p.humidifier_hysteresis_offset,
        "dehumidifier_hysteresis": p.dehumidifier_hysteresis,
        "dehumidifier_hysteresis_offset": p.dehumidifier_hysteresis_offset,
        "saturation_point": p.saturation_point,
        "dehumidifier_modus": float(p.dehumidification),
        "delay_humidify": float(p.humidifier_delay_min),
        "dehumidifier_turn_off_delay": float(p.dehumidifier_delay_min),
        "dewpoint_check": float(p.humidity_check),
        "humidity_check_hysteresis": p.humidity_check_hysteresis,
        "delay_cooler": float(p.compressor_delay_s),
    } | TIMERS_OFF


TIMERS_OFF = {
    # Pi-Ager's timer settings with every timer off (tested in test_control_timers.py)
    "circulation_air_period": 0.0,
    "circulation_air_duration": 0.0,
    "exhaust_air_period": 0.0,
    "exhaust_air_duration": 0.0,
    "uv_modus": 0.0,
    "uv_period": 0.0,
    "uv_duration": 0.0,
    "switch_on_uv_hour": 0.0,
    "switch_on_uv_minute": 0.0,
    "uv_check": 0.0,
    "light_modus": 0.0,
    "light_period": 0.0,
    "light_duration": 0.0,
    "switch_on_light_hour": 0.0,
    "switch_on_light_minute": 0.0,
}


class Pair:
    """Pi-Ager's loop and :func:`control_step` side by side on the same inputs."""

    def __init__(self, p: ClimateParameters, *, external_sensor: bool) -> None:
        self.reference = load_reference()
        self.reference.second_sensor_name = "SHT3x" if external_sensor else "disabled"
        self.state = ClimateState()
        self.relays = dict.fromkeys(Relay, False)
        self.started = False
        self.set_parameters(p)

    def set_parameters(self, p: ClimateParameters) -> None:
        self.parameters = p
        self.reference.config.update(piager_config(p))

    def step(
        self, now: int, climate: ClimateReading, external: ClimateReading | None
    ) -> tuple[dict[Relay, bool], dict[Relay, bool]]:
        ref = self.reference
        if not self.started:
            ref.start(now)
            self.started = True
        ref.current_time = now
        if external is None:
            ref.set_sensors(climate.temperature, climate.humidity)
        else:
            ref.set_sensors(
                climate.temperature, climate.humidity, external.temperature, external.humidity
            )
        ref.run_pass()
        on = ref.pi_ager_names.relay_on
        theirs = {relay: ref.pins[pin] == on for relay, pin in PINS.items()}
        ours = control_step(self.parameters, self.state, climate, external, self.relays, now)
        self.relays.update(ours)
        return ours, theirs


def random_parameters(
    rng: random.Random, mode: Mode, dehumidification: Dehumidification, humidity_check: bool
) -> ClimateParameters:
    def step(low: float, high: float, grid: float) -> float:
        return round(rng.uniform(low, high) / grid) * grid

    return ClimateParameters(
        mode=mode,
        setpoint_temperature=step(-5, 25, 0.1),
        setpoint_humidity=rng.randint(50, 90),  # Pi-Ager reads it with int()
        cooling_hysteresis=step(0, 4, 0.1),
        heating_hysteresis=step(0, 8, 0.1),
        cooling_hysteresis_offset=step(-2, 2, 0.1),
        heating_hysteresis_offset=step(-2, 2, 0.1),
        humidifier_hysteresis=step(0, 10, 0.5),
        humidifier_hysteresis_offset=step(-5, 5, 0.5),
        dehumidifier_hysteresis=step(0, 10, 0.5),
        dehumidifier_hysteresis_offset=step(-5, 5, 0.5),
        saturation_point=rng.randint(80, 100),
        dehumidification=dehumidification,
        humidifier_delay_min=rng.randint(0, 3),
        dehumidifier_delay_min=rng.randint(0, 3),
        humidity_check=humidity_check,
        humidity_check_hysteresis=step(0, 1, 0.1),
        compressor_delay_s=rng.choice((0, 0, 10, 60, 120)),
    )


class Walk:
    """Readings that wander around the setpoints and keep crossing the thresholds."""

    def __init__(self, rng: random.Random, p: ClimateParameters) -> None:
        self.rng = rng
        self.temperature = p.setpoint_temperature + rng.uniform(-4, 4)
        self.humidity = p.setpoint_humidity + rng.uniform(-10, 10)
        self.external_temperature = p.setpoint_temperature + rng.uniform(-10, 10)
        self.external_humidity = rng.uniform(30, 95)

    def next(self) -> tuple[ClimateReading, ClimateReading]:
        rng = self.rng
        self.temperature += rng.gauss(0, 0.3)
        self.humidity = min(100, max(0, self.humidity + rng.gauss(0, 1.5)))
        self.external_temperature += rng.gauss(0, 0.3)
        self.external_humidity = min(100, max(0, self.external_humidity + rng.gauss(0, 1.5)))
        # sometimes on a 0.1 grid, so readings hit a threshold exactly
        digits = rng.choice((1, 3))
        return (
            ClimateReading(round(self.temperature, digits), round(self.humidity, digits)),
            ClimateReading(round(self.external_temperature, 2), round(self.external_humidity, 1)),
        )


COMBINATIONS = [
    (mode, dehumidification, humidity_check, external_sensor)
    for mode in Mode
    for dehumidification in Dehumidification
    for humidity_check in (False, True)
    for external_sensor in (False, True)
]


@pytest.mark.parametrize(
    ("mode", "dehumidification", "humidity_check", "external_sensor"), COMBINATIONS
)
def test_same_decisions_as_pi_ager(
    mode: Mode, dehumidification: Dehumidification, humidity_check: bool, external_sensor: bool
) -> None:
    """Fertig-wenn of step 2.3, first half: for every operating mode the same inputs give
    the same switching decisions as Pi-Ager's original code."""
    seed = hash((mode, dehumidification, humidity_check, external_sensor)) & 0xFFFF
    rng = random.Random(seed)
    for _run in range(3):
        p = random_parameters(rng, mode, dehumidification, humidity_check)
        pair = Pair(p, external_sensor=external_sensor)
        walk = Walk(rng, p)
        now = 1_700_000_000
        for i in range(400):
            now += rng.choice((5, 10, 10, 10, 60, 120))
            climate, external = walk.next()
            reading = external if external_sensor and rng.random() > 0.05 else None
            ours, theirs = pair.step(now, climate, reading)
            assert ours == theirs, (i, p, climate, reading, pair.state)


def test_same_decisions_when_the_settings_change() -> None:
    """Changing mode and setpoints while running keeps both in step (memory and timers)."""
    rng = random.Random(23)
    p = random_parameters(rng, Mode.AUTOMATIC_DEHUMIDIFYING, Dehumidification.EXHAUST, True)
    pair = Pair(p, external_sensor=True)
    walk = Walk(rng, p)
    now = 1_700_000_000
    for i in range(3000):
        if i % 150 == 0:
            p = random_parameters(
                rng, rng.choice(list(Mode)), rng.choice(list(Dehumidification)), rng.random() > 0.5
            )
            pair.set_parameters(p)
        now += rng.choice((10, 10, 60))
        climate, external = walk.next()
        ours, theirs = pair.step(now, climate, external)
        assert ours == theirs, (i, p, climate, external, pair.state)


def test_absolute_humidity_as_pi_ager() -> None:
    sensor = load_reference()._Sensor()
    rng = random.Random(5)
    for _ in range(2000):
        temperature, humidity = rng.uniform(-20, 40), rng.choice((0.0, rng.uniform(0, 100)))
        assert (
            absolute_humidity(temperature, humidity)
            == sensor.get_dewpoint(temperature, humidity)[1]
        )


def random_table(rng: random.Random, low: float, high: float) -> list[tuple[float, float, float]]:
    temperatures = sorted(rng.sample(range(-10, 30), 6))
    return [
        (float(t), round(rng.uniform(low, high), 1), round(rng.uniform(-8, 8), 1))
        for t in temperatures
    ]


def test_offsets_interpolated_as_pi_ager() -> None:
    """ClimateSettings.parameters evaluates the tables like pi_ager_helper.py."""
    rng = random.Random(11)
    for _ in range(500):
        humidifier = random_table(rng, 0, 10)
        temperature = random_table(rng, -3, 3)
        setpoint = round(rng.uniform(-11, 40), 1)
        reference = load_reference()
        reference.tables["humidifier_params"] = [(i, *row) for i, row in enumerate(humidifier, 1)]
        reference.tables["temperature_control_params"] = [
            (i, *row) for i, row in enumerate(temperature, 1)
        ]
        reference.eval_humidifier_delay_offset(setpoint)
        reference.eval_cooler_heater_offsets(setpoint)
        settings = ClimateSettings(
            setpoint_temperature=setpoint,
            temperature_offsets=tuple(
                TemperatureOffsets(setpoint_temperature=t, cooling_offset=c, heating_offset=h)
                for t, c, h in temperature
            ),
            humidifier_offsets=tuple(
                HumidityOffsets(setpoint_temperature=t, delay_min=d, offset=o)
                for t, d, o in humidifier
            ),
        )
        p = settings.parameters()
        config = reference.config
        assert p.humidifier_delay_min == int(config["delay_humidify"])  # the loop's int()
        assert p.humidifier_hysteresis_offset == config["humidifier_hysteresis_offset"]
        assert p.cooling_hysteresis_offset == config["cooling_hysteresis_offset"]
        assert p.heating_hysteresis_offset == config["heating_hysteresis_offset"]


def test_interpolation_extends_the_ends_and_takes_a_single_row() -> None:
    table = [(2.0, 0.0, 9.0), (6.0, 0.0, 6.0), (10.0, 0.0, 2.0)]
    assert interpolate(table, 4.0) == (0.0, 7.5)
    assert interpolate(table, 0.0) == (0.0, 10.5)  # Pi-Ager does not clamp
    assert interpolate(table, 12.0) == (0.0, 0.0)
    assert interpolate([(7.0, 5.0, 1.0)], 30.0) == (5.0, 1.0)
    with pytest.raises(ValueError, match="empty"):
        interpolate([], 7.0)


# --- behaviour in examples (Thorsten's cabinet: 7 °C, 75 %) ---------------------------------

CABINET = ClimateParameters(
    mode=Mode.COOLING_HUMIDIFYING,
    setpoint_temperature=7.0,
    setpoint_humidity=75,
    cooling_hysteresis=1.0,
    heating_hysteresis=3.5,
    cooling_hysteresis_offset=0.5,
    heating_hysteresis_offset=-0.5,
    humidifier_hysteresis=3.0,
    humidifier_hysteresis_offset=0.0,
    dehumidifier_hysteresis=5.0,
    dehumidifier_hysteresis_offset=1.0,
    saturation_point=93,
    dehumidification=Dehumidification.EXHAUST,
    humidifier_delay_min=5,
    humidity_check=False,
    compressor_delay_s=60,
)


class Cabinet:
    def __init__(self, p: ClimateParameters) -> None:
        self.p = p
        self.state = ClimateState()
        self.relays = dict.fromkeys(Relay, False)
        self.now = 0.0

    def run(
        self,
        temperature: float,
        humidity: float,
        seconds: float = 10,
        external: ClimateReading | None = None,
    ) -> dict[Relay, bool]:
        self.now += seconds
        decision = control_step(
            self.p,
            self.state,
            ClimateReading(temperature, humidity),
            external,
            self.relays,
            self.now,
        )
        self.relays.update(decision)
        return decision


def test_compressor_switches_at_setpoint_plus_offset_and_hysteresis() -> None:
    cabinet = Cabinet(CABINET)
    assert not cabinet.run(7.99, 80)[Relay.COOLING]
    assert cabinet.run(8.0, 80)[Relay.COOLING]  # 7 + 1/2 + 0.5
    assert cabinet.run(7.01, 80)[Relay.COOLING]
    decision = cabinet.run(7.0, 80)  # 7 - 1/2 + 0.5
    assert not decision[Relay.COOLING]
    assert not decision[Relay.HEATING]


def test_humidifier_waits_for_the_compressor() -> None:
    cabinet = Cabinet(CABINET)
    assert humidifier_on_at(CABINET) == 73.5
    assert humidifier_off_at(CABINET) == 76.5
    decision = cabinet.run(9.0, 70)
    assert decision[Relay.COOLING] and not decision[Relay.HUMIDIFIER]
    assert cabinet.run(6.9, 70)[Relay.HUMIDIFIER] is False  # compressor off: blocked 5 min
    assert cabinet.run(6.9, 70, seconds=280)[Relay.HUMIDIFIER] is False
    decision = cabinet.run(6.9, 70, seconds=30)
    assert decision[Relay.HUMIDIFIER] and decision[Relay.CIRCULATION_FAN]
    assert cabinet.run(7.0, 76.5)[Relay.HUMIDIFIER] is False


def test_mode_4_dehumidifies_with_exhaust_and_dehumidifier() -> None:
    p = replace(
        CABINET,
        mode=Mode.AUTOMATIC_DEHUMIDIFYING,
        dehumidification=Dehumidification.EXHAUST_AND_DEHUMIDIFIER,
        dehumidifier_delay_min=2,
        humidifier_hysteresis_offset=-2.0,  # humidifier on at 71.5 %
    )
    cabinet = Cabinet(p)
    decision = cabinet.run(7.0, 78.5)  # 75 + 5/2 + 1
    assert decision[Relay.EXHAUST_FAN] and decision[Relay.DEHUMIDIFIER]
    decision = cabinet.run(7.0, 73.5)  # 75 - 5/2 + 1: exhaust off, dehumidifier runs on
    assert not decision[Relay.EXHAUST_FAN] and decision[Relay.DEHUMIDIFIER]
    assert cabinet.run(7.0, 73.5, seconds=100)[Relay.DEHUMIDIFIER]
    assert not cabinet.run(7.0, 73.5, seconds=30)[Relay.DEHUMIDIFIER]


def test_exhaust_fan_stays_off_when_the_outside_air_is_more_humid() -> None:
    p = replace(CABINET, mode=Mode.AUTOMATIC_DEHUMIDIFYING, humidity_check=True)
    cabinet = Cabinet(p)
    humid = ClimateReading(20.0, 70.0)  # about 12 g/m³, inside about 6 g/m³
    assert not cabinet.run(7.0, 80, external=humid)[Relay.EXHAUST_FAN]
    assert cabinet.state.humidity_check
    dry = ClimateReading(-2.0, 50.0)
    assert cabinet.run(7.0, 80, external=dry)[Relay.EXHAUST_FAN]
