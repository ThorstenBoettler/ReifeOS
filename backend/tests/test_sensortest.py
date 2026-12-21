# SPDX-License-Identifier: GPL-3.0-only
import io
from pathlib import Path

import pytest

from reifeos import sensortest
from reifeos.cli import EXIT_FAILURE, EXIT_OK, main
from reifeos.config import ClimateSensorType, Settings
from reifeos.hardware import ClimateReading, factory
from reifeos.hardware.climate import I2CClimateSensor
from reifeos.hardware.i2c import I2CBus


class Answering:
    """An SHT3x that answers with 25.0 °C / 50 % (or not at all when unplugged)."""

    def __init__(self, unplugged: bool = False) -> None:
        self.unplugged = unplugged
        self._last = b""

    def write(self, data: bytes) -> None:
        if self.unplugged:
            raise OSError(121, "Remote I/O error")
        self._last = data

    def read(self, length: int) -> bytes:
        if self._last == bytes((0xF3, 0x2D)):
            return bytes((0x00, 0x00, 0x81))
        return bytes((0x66, 0x66, 0x93, 0x80, 0x00, 0xA2))

    def close(self) -> None:
        pass


@pytest.fixture
def sensors(monkeypatch: pytest.MonkeyPatch) -> list[Answering]:
    """The configured sensors, but on fake devices; the second one is used if configured."""
    devices = [Answering(), Answering()]

    def create(settings: Settings) -> tuple[I2CClimateSensor, I2CClimateSensor | None]:
        hw = settings.hardware
        bus = I2CBus(hw.i2c_bus)

        def make(kind: ClimateSensorType, address: int | None, n: int) -> I2CClimateSensor:
            return I2CClimateSensor(kind, bus, address, transport=devices[n], sleep=lambda _: None)

        internal = make(hw.sensor_type, hw.sensor_address, 0)
        external = (
            make(hw.external_sensor_type, hw.external_sensor_address, 1)
            if hw.external_sensor
            else None
        )
        return internal, external

    monkeypatch.setattr(factory, "create_climate_sensors", create)
    return devices


def test_format_reading_uses_decimal_comma() -> None:
    assert sensortest.format_reading(ClimateReading(18.44, 72.06)) == " 18,4 °C   72,1 %"


def test_sensor_command_reads_once(
    sensors: list[Answering], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["sensor"]) == EXIT_OK
    assert capsys.readouterr().out == "Innen  SHT3x an 0x44 (I2C-Bus 3):  25,0 °C   50,0 %\n"


def test_sensor_command_with_external_sensor_and_failure(
    sensors: list[Answering], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "reifeos.toml"
    config.write_text(
        "[hardware]\nexternal_sensor = true\nexternal_sensor_address = 0x45\n", encoding="utf-8"
    )
    sensors[1].unplugged = True
    assert main(["--config", str(config), "sensor"]) == EXIT_FAILURE
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Innen  SHT3x an 0x44 (I2C-Bus 3):  25,0 °C   50,0 %"
    assert lines[1] == (
        "Außen  SHT3x an 0x45 (I2C-Bus 3): Fehler: SHT3x an 0x45 (I2C-Bus 3) antwortet nicht. "
        "Kabel und Adresse prüfen."
    )


def test_watch_repeats_until_ctrl_c(sensors: list[Answering]) -> None:
    out = io.StringIO()
    pauses: list[float] = []

    def sleep(seconds: float) -> None:
        pauses.append(seconds)
        if len(pauses) == 2:
            sensors[0].unplugged = True
        if len(pauses) == 3:
            raise KeyboardInterrupt

    assert not sensortest.run(Settings(), interval=0.5, out=out, sleep=sleep)
    text = out.getvalue()
    assert text.startswith("Lese alle 0.5 s, Ende mit Ctrl+C.\n")
    assert text.count("25,0 °C") == 2
    assert text.count("antwortet nicht") == 1
    assert pauses == [0.5, 0.5, 0.5]


def test_watch_option_parsing(sensors: list[Answering]) -> None:
    out = io.StringIO()
    assert sensortest.run(Settings(), interval=2.0, out=out, sleep=lambda _: None, rounds=2)
    assert out.getvalue().count("25,0 °C") == 2
    with pytest.raises(SystemExit):
        main(["sensor", "--watch", "0"])
