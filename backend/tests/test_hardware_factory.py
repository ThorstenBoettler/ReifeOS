# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from reifeos.config import (
    ClimateSensorType,
    HardwareBackend,
    HardwareSettings,
    Settings,
    SimulatorSettings,
)
from reifeos.display import NextionDisplay
from reifeos.hardware import HardwareUnavailableError, Relay, create_hardware, gpio
from reifeos.hardware.climate import I2CClimateSensor
from reifeos.hardware.factory import (
    MITHERMOMETER_JOB,
    MirroredBuzzer,
    MirroredRelays,
    create_simulator,
)
from reifeos.hardware.gpio import GpioBuzzer, GpioInputs, GpioRelayBoard
from reifeos.hardware.interfaces import InputReading
from reifeos.hardware.mithermometer import MiThermometer
from reifeos.hardware.simulator import SimCamera, SimClimateSensor
from reifeos.hardware.webcam import V4l2Camera


class Lines:
    def __init__(self) -> None:
        self.values: dict[int, bool] = {}

    def set_values(self, values: Mapping[int, bool]) -> None:
        self.values.update(values)

    def get_values(self, pins: Sequence[int]) -> list[bool]:
        return [self.values.get(pin, True) for pin in pins]

    def release(self) -> None:
        pass


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Replaces the GPIO request; records the polarity it was asked for."""
    calls: list[bool] = []

    def fake_open(*, active_low: bool = True, chip: object = None) -> GpioRelayBoard:
        calls.append(active_low)
        return GpioRelayBoard(Lines())

    monkeypatch.setattr(gpio, "open_gpio_relays", fake_open)
    monkeypatch.setattr(gpio, "open_gpio_inputs", lambda chip=None: GpioInputs(Lines()))
    monkeypatch.setattr(gpio, "open_gpio_buzzer", lambda chip=None: GpioBuzzer(Lines()))
    return calls


def pi(**values: object) -> Settings:
    return Settings(hardware=HardwareSettings.model_validate({"backend": "raspberry_pi", **values}))


def test_pi_hardware_with_sensor_from_config(opened: list[bool]) -> None:
    hardware = create_hardware(pi(relays_active_low=False))
    assert isinstance(hardware.relays, GpioRelayBoard)
    assert opened == [False]
    assert isinstance(hardware.climate, I2CClimateSensor)
    assert hardware.climate.name == "SHT3x an 0x44 (I2C-Bus 3)"
    assert hardware.climate_external is None
    assert hardware.meat_probes is None and hardware.scales == ()
    assert hardware.display is None and hardware.camera is None
    assert isinstance(hardware.inputs, GpioInputs) and isinstance(hardware.buzzer, GpioBuzzer)
    assert hardware.jobs == {}


def test_pi_hardware_with_mithermometer(opened: list[bool]) -> None:
    hardware = create_hardware(
        pi(external_sensor=True, external_sensor_type="mithermometer", mithermometer="ATC_800BF3")
    )
    external = hardware.climate_external
    assert isinstance(external, MiThermometer)
    assert external.address == "A4:C1:38:80:0B:F3"
    assert isinstance(hardware.climate, I2CClimateSensor)
    # the scan runs as a job of the service; nothing is scanned before
    assert hardware.jobs == {MITHERMOMETER_JOB: external.run}


def test_pi_hardware_with_external_sensor_on_the_same_bus(opened: list[bool]) -> None:
    hardware = create_hardware(
        pi(
            i2c_bus=1,
            sensor_type="sht85",
            external_sensor=True,
            external_sensor_type="sht3x",
            external_sensor_address=0x45,
        )
    )
    climate, external = hardware.climate, hardware.climate_external
    assert isinstance(climate, I2CClimateSensor) and isinstance(external, I2CClimateSensor)
    assert climate.sensor_type is ClimateSensorType.SHT85
    assert external.name == "SHT3x an 0x45 (I2C-Bus 1)"
    assert climate.bus is external.bus  # one lock for both


def test_missing_sensor_does_not_stop_the_hardware_from_being_built(
    opened: list[bool],
) -> None:
    # nothing is opened on the I2C bus yet: a missing sensor is a failed read later
    settings = pi(i2c_bus=99)
    assert settings.hardware.backend is HardwareBackend.RASPBERRY_PI
    create_hardware(settings)


def test_pi_hardware_needs_gpio(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_gpio(*, active_low: bool = True, chip: object = None) -> GpioRelayBoard:
        raise HardwareUnavailableError("Kein GPIO-Controller")

    monkeypatch.setattr(gpio, "open_gpio_relays", no_gpio)
    with pytest.raises(HardwareUnavailableError, match="GPIO"):
        create_hardware(pi())


async def test_simulator_can_switch_the_real_relays_too(opened: list[bool]) -> None:
    hardware = create_hardware(Settings())
    assert not isinstance(hardware.relays, MirroredRelays) and opened == []

    settings = Settings(
        hardware=HardwareSettings(relays_active_low=False),
        simulator=SimulatorSettings(gpio_relays=True),
    )
    hardware, cabinet = create_simulator(settings)
    assert opened == [False]
    relays = hardware.relays
    assert isinstance(relays, MirroredRelays) and isinstance(relays.mirror, GpioRelayBoard)
    await relays.set(Relay.EXHAUST_FAN, True)
    assert cabinet.relays[Relay.EXHAUST_FAN] and relays.mirror.states()[Relay.EXHAUST_FAN]
    assert relays.states()[Relay.EXHAUST_FAN]
    await relays.all_off()
    assert not cabinet.relays[Relay.EXHAUST_FAN]
    assert not any(relays.mirror.states().values())
    # the buzzer beeps along
    buzzer = hardware.buzzer
    assert isinstance(buzzer, MirroredBuzzer) and isinstance(buzzer.mirror, GpioBuzzer)
    await buzzer.set(True)
    assert cabinet.buzzer_on and cabinet.beeps == 1
    await buzzer.set(False)
    assert not cabinet.buzzer_on


async def test_simulated_inputs_follow_the_control_file(tmp_path: Path) -> None:
    hardware, _ = create_simulator(Settings(data_dir=tmp_path))
    assert hardware.inputs is not None
    assert await hardware.inputs.read() == InputReading()
    (tmp_path / "simulator.json").write_text('{"switch_closed": true, "power_failed": true}')
    assert await hardware.inputs.read() == InputReading(switch_closed=True, power_failed=True)


def test_pi_hardware_with_probes_and_current_sensor(opened: list[bool]) -> None:
    from reifeos.hardware.mcp3204 import (
        PROBE_TYPES,
        Mcp3204CurrentSensor,
        Mcp3204MeatProbes,
        probe_calibration,
    )

    stored = {"meat_probe_1": probe_calibration(3, PROBE_TYPES[3])}
    hardware = create_hardware(pi(meat_probes=2, current_sensor=True, spi_bus=0), stored)
    assert isinstance(hardware.meat_probes, Mcp3204MeatProbes)
    assert hardware.meat_probes.types == (PROBE_TYPES[3], None)
    assert isinstance(hardware.current_sensor, Mcp3204CurrentSensor)
    spi = hardware.current_sensor._adc.spi
    assert str(getattr(spi, "path", "")) == "/dev/spidev0.0"

    hardware = create_hardware(pi(meat_probes=1))  # no types known: the probe reads nothing
    assert isinstance(hardware.meat_probes, Mcp3204MeatProbes)
    assert hardware.meat_probes.types == (None,) and hardware.current_sensor is None
    hardware = create_hardware(pi(current_sensor=True))
    assert hardware.meat_probes is None
    assert isinstance(hardware.current_sensor, Mcp3204CurrentSensor)
    assert hardware.current_sensor.probe == PROBE_TYPES[18]


def test_pi_hardware_with_scales(
    opened: list[bool], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from reifeos.hardware.hx711 import Hx711Scale, ScaleCalibration

    requested: list[int] = []

    def open_scale_lines(scale: int, *, chip: str | None = None) -> object:
        requested.append(scale)
        return object()

    monkeypatch.setattr(gpio, "open_scale_lines", open_scale_lines)
    stored = {"scale_1": {"referenceunit": 205.0, "offset": 373.5, "samples": 20.0}}
    hardware = create_hardware(pi(scales=2), stored)
    first, second = hardware.scales
    assert isinstance(first, Hx711Scale) and isinstance(second, Hx711Scale)
    assert first.calibration == ScaleCalibration(205.0, 373.5)
    assert first.name == "Waage 1 (HX711, Daten GPIO 5, Takt GPIO 6)"
    assert second.calibration == ScaleCalibration()
    assert second.name == "Waage 2 (HX711, Daten GPIO 10, Takt GPIO 9)"
    assert requested == [1, 2]
    assert "Waage 2 ist nicht kalibriert: reifeos scale calibrate 2 GRAMM" in caplog.text
    assert "Waage 1" not in caplog.text


def test_pi_hardware_with_display(opened: list[bool]) -> None:
    hardware = create_hardware(
        pi(display=True, display_port="/dev/ttyAMA0", display_baudrate=115200)
    )
    assert isinstance(hardware.display, NextionDisplay)
    assert (hardware.display.port, hardware.display.baudrate) == ("/dev/ttyAMA0", 115200)
    assert hardware.display.version


def test_pi_hardware_with_webcam(opened: list[bool]) -> None:
    hardware = create_hardware(pi(camera=True))
    assert isinstance(hardware.camera, V4l2Camera)
    assert (hardware.camera.device, hardware.camera.width, hardware.camera.height) == (
        None,
        640,
        480,
    )
    camera = create_hardware(
        pi(camera=True, camera_device="/dev/video2", camera_width=1280, camera_height=720)
    ).camera
    assert isinstance(camera, V4l2Camera)
    assert (camera.device, camera.width, camera.height) == ("/dev/video2", 1280, 720)


def test_simulator_with_the_real_webcam(tmp_path: Path) -> None:
    simulated, _ = create_simulator(Settings(data_dir=tmp_path))
    assert simulated.camera is None
    simulated, _ = create_simulator(
        Settings(data_dir=tmp_path, hardware=HardwareSettings(camera=True))
    )
    assert isinstance(simulated.camera, SimCamera)
    settings = Settings(
        data_dir=tmp_path,
        hardware=HardwareSettings(camera_device="/dev/video0"),
        simulator=SimulatorSettings(real_camera=True),
    )
    hardware, _ = create_simulator(settings)
    assert isinstance(hardware.camera, V4l2Camera)
    assert hardware.camera.device == "/dev/video0"
    assert isinstance(hardware.climate, SimClimateSensor)  # the rest stays simulated


def test_simulator_on_the_real_display(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        hardware=HardwareSettings(display_port="/dev/ttyAMA0"),
        simulator=SimulatorSettings(real_display=True),
    )
    hardware, _ = create_simulator(settings)
    assert isinstance(hardware.display, NextionDisplay)
    assert hardware.display.port == "/dev/ttyAMA0"


def test_simulator_with_the_real_mithermometer(tmp_path: Path) -> None:
    hardware_settings = HardwareSettings(
        external_sensor=True, external_sensor_type="mithermometer", mithermometer="ATC_800BF3"
    )
    simulated, _ = create_simulator(Settings(data_dir=tmp_path, hardware=hardware_settings))
    assert isinstance(simulated.climate_external, SimClimateSensor)
    assert simulated.jobs == {}
    settings = Settings(
        data_dir=tmp_path,
        hardware=hardware_settings,
        simulator=SimulatorSettings(real_mithermometer=True),
    )
    hardware, _ = create_simulator(settings)
    external = hardware.climate_external
    assert isinstance(external, MiThermometer)
    assert hardware.jobs == {MITHERMOMETER_JOB: external.run}
    assert isinstance(hardware.climate, SimClimateSensor)  # the rest stays simulated
