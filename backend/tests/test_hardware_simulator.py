# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import json
import logging
import math
from dataclasses import replace
from pathlib import Path

import pytest

from reifeos.config import CompressorFault, HardwareSettings, Settings, SimulatorSettings
from reifeos.hardware import (
    DisplayOptions,
    DisplayValues,
    InputReading,
    Relay,
    SensorError,
    create_hardware,
)
from reifeos.hardware.factory import create_simulator
from reifeos.hardware.simulator import (
    CabinetParameters,
    SimulatedCabinet,
    build_simulated_hardware,
)
from reifeos.hardware.simulator_control import (
    CONTROL_FILENAME,
    SimulatorControl,
    SimulatorControlError,
    read_control,
    write_control,
)

HOUR = 3600.0


class ManualClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def cabinet(clock: ManualClock) -> SimulatedCabinet:
    return SimulatedCabinet(clock=clock)


def test_temperature_drifts_towards_room(cabinet: SimulatedCabinet) -> None:
    cabinet.state.temperature = 5.0
    cabinet.advance(12 * HOUR)
    assert cabinet.state.temperature == pytest.approx(20.0, abs=0.1)


def test_cooling_matches_the_exact_solution(cabinet: SimulatedCabinet) -> None:
    cabinet.relays[Relay.COOLING] = True
    cabinet.advance(HOUR)
    # dT/dt = (20 - T)/7200 + (-15 - T)/3600  ->  T_inf = -10/3, rate = 1/2400 per second
    expected = -10 / 3 + (20 + 10 / 3) * math.exp(-HOUR / 2400)
    assert cabinet.state.temperature == pytest.approx(expected, abs=1e-9)


def test_heater_raises_temperature(cabinet: SimulatedCabinet) -> None:
    cabinet.relays[Relay.HEATING] = True
    cabinet.advance(HOUR)
    assert 30 < cabinet.state.temperature < 40


def test_humidifier_and_dehumidifier(cabinet: SimulatedCabinet) -> None:
    start = cabinet.state.humidity
    cabinet.relays[Relay.HUMIDIFIER] = True
    cabinet.advance(HOUR)
    humidified = cabinet.state.humidity
    assert humidified > start + 20
    cabinet.advance(24 * HOUR)
    assert cabinet.state.humidity == 100.0  # clamped

    cabinet.relays[Relay.HUMIDIFIER] = False
    cabinet.relays[Relay.DEHUMIDIFIER] = True
    cabinet.advance(HOUR)
    assert cabinet.state.humidity < 100.0 - 10


def test_exhaust_fan_pulls_humidity_towards_room(cabinet: SimulatedCabinet) -> None:
    cabinet.state.humidity = 90.0
    cabinet.relays[Relay.EXHAUST_FAN] = True
    cabinet.advance(4 * HOUR)
    assert cabinet.state.humidity == pytest.approx(
        55.0 + 2.0 / 3600 / (1 / (4 * HOUR) + 1 / 1800), abs=1
    )


def test_meat_core_lags_behind_cabinet(cabinet: SimulatedCabinet) -> None:
    cabinet.relays[Relay.COOLING] = True
    cabinet.advance(HOUR / 2)
    assert cabinet.state.temperature < min(cabinet.state.meat) < 20.0
    cabinet.advance(24 * HOUR)
    assert cabinet.state.meat[0] == pytest.approx(cabinet.state.temperature, abs=0.1)


def test_meat_loses_weight_faster_in_dry_air(clock: ManualClock) -> None:
    def loss_after_a_day(humidity: float) -> float:
        cab = SimulatedCabinet(clock=clock, scale_count=1)
        cab.parameters = replace(cab.parameters, meat_moisture_rate=0.0)
        cab.state.humidity = humidity
        cab.parameters = replace(cab.parameters, ambient_humidity=humidity)
        cab.advance(24 * HOUR)
        return 1500.0 - cab.state.weights[0]

    dry, humid = loss_after_a_day(60.0), loss_after_a_day(90.0)
    assert 0 < humid < dry
    assert dry == pytest.approx(1500 * (1 - math.exp(-0.004 * 0.4 * 24)), rel=1e-6)


async def test_speed_factor_runs_time_faster(clock: ManualClock) -> None:
    cabinet = SimulatedCabinet(clock=clock, speed=60)
    hardware = build_simulated_hardware(cabinet)
    clock.now += 60
    await hardware.climate.read()
    assert cabinet.elapsed_s == pytest.approx(HOUR)


async def test_relay_change_integrates_the_old_state_first(
    cabinet: SimulatedCabinet, clock: ManualClock
) -> None:
    relays = build_simulated_hardware(cabinet).relays
    await relays.set(Relay.COOLING, True)
    clock.now += HOUR
    await relays.set(Relay.COOLING, False)
    assert cabinet.state.temperature < 5  # one hour of cooling happened
    assert relays.states()[Relay.COOLING] is False
    await relays.set(Relay.LIGHT, True)
    await relays.all_off()
    assert not any(relays.states().values())


async def test_sensor_failure_and_repair(cabinet: SimulatedCabinet) -> None:
    hardware = build_simulated_hardware(cabinet)
    cabinet.fail("climate")
    with pytest.raises(SensorError):
        await hardware.climate.read()
    assert hardware.climate_external is not None
    await hardware.climate_external.read()  # other sensors keep working
    cabinet.repair("climate")
    reading = await hardware.climate.read()
    assert (reading.temperature, reading.humidity) == (20.0, 55.0)


async def test_noise_is_reproducible_with_a_seed(clock: ManualClock) -> None:
    def readings_with(seed: int) -> SimulatedCabinet:
        return SimulatedCabinet(clock=clock, noise=True, seed=seed)

    a = build_simulated_hardware(readings_with(7)).climate
    b = build_simulated_hardware(readings_with(7)).climate
    first = [await a.read() for _ in range(5)]
    assert first == [await b.read() for _ in range(5)]
    assert len({r.temperature for r in first}) > 1
    assert all(abs(r.temperature - 20.0) < 0.5 for r in first)


async def test_meat_probes_scales_display_and_camera(cabinet: SimulatedCabinet) -> None:
    hardware = build_simulated_hardware(cabinet)
    assert hardware.meat_probes is not None
    assert hardware.meat_probes.channels == 4
    assert await hardware.meat_probes.read() == (20.0, 20.0, 20.0, 20.0)

    scale = hardware.scales[0]
    assert await scale.read() == 1500.0
    await scale.tare()
    assert await scale.read() == 0.0
    cabinet.fail("scale_2")
    with pytest.raises(SensorError):
        await hardware.scales[1].read()

    assert hardware.display is not None
    values = DisplayValues(temperature=14.0, running=False)

    class Cabinet:
        def display_values(self) -> DisplayValues:
            return values

        async def set_light(self, on: bool) -> None: ...

        async def set_running(self, running: bool) -> None: ...

        async def program_running(self) -> bool:
            return False

        async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
            return False

        async def display_options(self) -> DisplayOptions:
            return DisplayOptions()

        async def save_display_options(self, options: DisplayOptions) -> None: ...

    task = asyncio.create_task(hardware.display.run(Cabinet()))
    await asyncio.sleep(0)
    assert hardware.display.last == values  # type: ignore[attr-defined]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    cabinet.fail("display")
    with pytest.raises(SensorError):
        await hardware.display.run(Cabinet())

    assert hardware.camera is not None
    image = await hardware.camera.snapshot()
    assert image[:2] == b"\xff\xd8"  # JPEG


async def test_simple_thermostat_holds_setpoint_against_simulator(clock: ManualClock) -> None:
    """The simulator is good enough to test control logic: a two-point controller
    with 1 K hysteresis keeps 12 °C over a simulated day."""
    cabinet = SimulatedCabinet(clock=clock, noise=True, seed=1, speed=1)
    hardware = build_simulated_hardware(cabinet)
    temperatures = []
    for minute in range(24 * 60):
        clock.now += 60
        reading = await hardware.climate.read()
        if reading.temperature > 13:
            await hardware.relays.set(Relay.COOLING, True)
        elif reading.temperature < 11:
            await hardware.relays.set(Relay.COOLING, False)
        if minute >= 3 * 60:  # after pulling down from room temperature
            temperatures.append(reading.temperature)
    assert min(temperatures) > 10 and max(temperatures) < 14
    assert sum(temperatures) / len(temperatures) == pytest.approx(12, abs=0.7)


def test_factory_builds_configured_simulator() -> None:
    minimal = create_hardware(Settings())
    assert minimal.climate_external is None
    assert minimal.meat_probes is None
    assert minimal.scales == ()
    assert minimal.display is None and minimal.camera is None

    full = Settings(
        hardware=HardwareSettings(
            external_sensor=True, meat_probes=2, scales=1, display=True, camera=True
        ),
        simulator=SimulatorSettings(ambient_temperature=25.0, speed=10, noise=False),
    )
    hardware, cabinet = create_simulator(full)
    assert hardware.meat_probes is not None and hardware.meat_probes.channels == 2
    assert len(hardware.scales) == 1
    assert cabinet.parameters == CabinetParameters(ambient_temperature=25.0)
    assert (cabinet.speed, cabinet.noise) == (10, False)


def test_clock_runs_in_simulated_time() -> None:
    now = [100.0]
    cabinet = SimulatedCabinet(speed=60, clock=lambda: now[0])
    hardware = build_simulated_hardware(cabinet)
    assert hardware.clock() == 0.0
    now[0] += 10  # ten real seconds are ten simulated minutes
    assert hardware.clock() == 600.0
    cabinet.advance(30)
    assert hardware.clock() == 630.0


def test_wall_clock_runs_in_simulated_time() -> None:
    now = [100.0]
    cabinet = SimulatedCabinet(speed=60, clock=lambda: now[0], started_at=1_766_000_000.0)
    hardware = build_simulated_hardware(cabinet)
    assert hardware.wall_clock() == 1_766_000_000.0
    now[0] += 60  # one real minute is one simulated hour
    assert hardware.wall_clock() == 1_766_003_600.0


async def test_current_sensor_and_compressor_faults(clock: ManualClock) -> None:
    cabinet = SimulatedCabinet(clock=clock)
    hardware = build_simulated_hardware(cabinet)
    sensor = hardware.current_sensor
    assert sensor is not None
    assert await sensor.read() == 0.0
    await hardware.relays.set(Relay.COOLING, True)
    assert await sensor.read() == 1.4
    clock.now += HOUR
    cabinet.update()
    assert cabinet.state.temperature < 10  # it cools

    cabinet.compressor_fault = CompressorFault.NO_START
    cabinet.update()
    cold = cabinet.state.temperature
    clock.now += HOUR
    assert await sensor.read() == 0.0
    assert cabinet.state.temperature > cold + 2  # relay on, but no cooling

    cabinet.compressor_fault = CompressorFault.NO_STOP
    await hardware.relays.set(Relay.COOLING, False)
    assert await sensor.read() == 1.4
    cabinet.fail("current_sensor")
    with pytest.raises(SensorError):
        await sensor.read()
    assert build_simulated_hardware(cabinet, current_sensor=False).current_sensor is None


async def test_current_sensor_noise_stays_positive(clock: ManualClock) -> None:
    cabinet = SimulatedCabinet(clock=clock, noise=True, seed=3)
    sensor = build_simulated_hardware(cabinet).current_sensor
    assert sensor is not None
    readings = [await sensor.read() for _ in range(50)]
    assert all(0 <= r < 0.1 for r in readings) and len(set(readings)) > 1


def test_factory_builds_the_current_sensor_with_the_configured_fault() -> None:
    assert create_hardware(Settings()).current_sensor is None
    settings = Settings(
        hardware=HardwareSettings(current_sensor=True),
        simulator=SimulatorSettings(compressor_fault=CompressorFault.NO_START),
    )
    hardware, cabinet = create_simulator(settings)
    assert hardware.current_sensor is not None
    assert cabinet.compressor_fault is CompressorFault.NO_START


def test_control_file_round_trip(tmp_path: Path) -> None:
    path = tmp_path / CONTROL_FILENAME
    assert read_control(path) == SimulatorControl()
    control = SimulatorControl(
        switch_closed=True, power_failed=True, compressor_fault=CompressorFault.NO_STOP
    )
    write_control(path, control)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "switch_closed": True,
        "power_failed": True,
        "compressor_fault": "no_stop",
    }
    assert read_control(path) == control
    assert not list(tmp_path.glob(".*.tmp"))
    write_control(path, SimulatorControl())  # everything normal again: no file
    assert not path.exists()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "kein gültiges JSON"),
        ("[]", "JSON-Objekt"),
        ('{"door": true}', "unbekannte Schlüssel door"),
        ('{"battery_low": 1}', "battery_low muss true oder false sein"),
        ('{"compressor_fault": "smoke"}', "compressor_fault muss none, no_start, no_stop"),
    ],
)
def test_invalid_control_files_are_explained(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / CONTROL_FILENAME
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SimulatorControlError, match=message):
        read_control(path)


async def test_the_control_file_changes_inputs_and_faults(
    clock: ManualClock, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="reifeos")
    path = tmp_path / CONTROL_FILENAME
    cabinet = SimulatedCabinet(
        clock=clock, compressor_fault=CompressorFault.NO_START, control_file=path
    )
    hardware = build_simulated_hardware(cabinet)
    assert hardware.inputs is not None and hardware.buzzer is not None
    assert await hardware.inputs.read() == InputReading()

    await hardware.relays.set(Relay.HUMIDIFIER, True)
    write_control(path, SimulatorControl(battery_low=True, humidifier_broken=True))
    clock.now += HOUR  # an hour with a working humidifier, taken over before the change
    assert await hardware.inputs.read() == InputReading(battery_low=True)
    humid = cabinet.state.humidity
    assert humid > 80
    clock.now += HOUR
    cabinet.update()
    assert cabinet.state.humidity < humid  # the relay is on, but nothing comes out
    assert cabinet.compressor_fault == "no_start"  # as configured

    write_control(path, SimulatorControl(switch_closed=True, compressor_fault=CompressorFault.NONE))
    assert await hardware.inputs.read() == InputReading(switch_closed=True)
    assert not cabinet.humidifier_fault
    assert cabinet.compressor_fault == "none"
    assert "Simulator: switch closed, UPS battery ok, power ok" in caplog.text

    path.unlink()  # back to normal, the compressor as configured
    assert await hardware.inputs.read() == InputReading()
    assert cabinet.compressor_fault == "no_start"

    caplog.clear()
    path.write_text("{", encoding="utf-8")
    for _ in range(3):
        assert await hardware.inputs.read() == InputReading()  # the last valid state
    assert caplog.text.count("Simulator control file ignored") == 1

    cabinet.fail("inputs")
    with pytest.raises(SensorError):
        await hardware.inputs.read()


async def test_the_simulated_buzzer_counts_beeps(cabinet: SimulatedCabinet) -> None:
    buzzer = build_simulated_hardware(cabinet).buzzer
    assert buzzer is not None
    for on in (True, True, False, True, False, False):
        await buzzer.set(on)
    assert cabinet.beeps == 2 and not cabinet.buzzer_on
    hardware = build_simulated_hardware(cabinet, inputs=False, buzzer=False)
    assert hardware.inputs is None and hardware.buzzer is None
