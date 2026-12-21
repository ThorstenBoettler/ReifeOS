# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path

import pytest
from pydantic import ValidationError

from reifeos import config
from reifeos.config import (
    ClimateSensorType,
    CompressorFault,
    ConfigError,
    HardwareBackend,
    HardwareSettings,
    load_settings,
    sensor_address,
)


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_without_config_file() -> None:
    settings = load_settings()
    assert settings.data_dir == Path("/var/lib/reifeos")
    assert settings.database_path == Path("/var/lib/reifeos/reifeos.sqlite3")
    assert settings.log_level == "INFO"
    assert settings.hardware.backend is HardwareBackend.SIMULATOR


def test_reads_default_path_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "reifeos.toml", 'log_level = "WARNING"\n')
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", path)
    assert load_settings().log_level == "WARNING"


def test_values_from_toml(tmp_path: Path) -> None:
    path = write(
        tmp_path / "reifeos.toml",
        'data_dir = "/srv/reifeos"\nlog_level = "DEBUG"\n[hardware]\nbackend = "raspberry_pi"\n',
    )
    settings = load_settings(path)
    assert settings.data_dir == Path("/srv/reifeos")
    assert settings.log_level == "DEBUG"
    assert settings.hardware.backend is HardwareBackend.RASPBERRY_PI


def test_relative_data_dir_is_relative_to_config_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "etc").mkdir()
    path = write(tmp_path / "etc" / "reifeos.toml", 'data_dir = "../data"\n')
    monkeypatch.chdir("/")
    assert load_settings(path).data_dir == tmp_path / "data"


def test_environment_overrides_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(
        tmp_path / "reifeos.toml", 'log_level = "DEBUG"\n[hardware]\nbackend = "raspberry_pi"\n'
    )
    monkeypatch.setenv("REIFEOS_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("REIFEOS_HARDWARE__BACKEND", "simulator")
    settings = load_settings(path)
    assert settings.log_level == "ERROR"
    assert settings.hardware.backend is HardwareBackend.SIMULATOR


def test_explicit_path_must_exist(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="nicht gefunden"):
        load_settings(tmp_path / "nope.toml")


def test_broken_toml_is_reported(tmp_path: Path) -> None:
    path = write(tmp_path / "reifeos.toml", "log_level = \n")
    with pytest.raises(ConfigError, match="nicht lesbar"):
        load_settings(path)


@pytest.mark.parametrize(
    "text",
    [
        'log_level = "LOUD"\n',
        '[hardware]\nbackend = "arduino"\n',
        "unknown_key = 1\n",
        "[hardware]\nunknown = 1\n",
    ],
)
def test_invalid_values_are_rejected(tmp_path: Path, text: str) -> None:
    path = write(tmp_path / "reifeos.toml", text)
    with pytest.raises(ConfigError, match="Ungültige Konfiguration"):
        load_settings(path)


def test_example_configs_are_valid() -> None:
    backend = Path(__file__).parent.parent
    assert load_settings(backend / "deploy" / "reifeos.toml").data_dir == Path("/var/lib/reifeos")
    assert load_settings(backend / "reifeos.dev.toml").data_dir == backend.parent / "data"


def test_climate_sensors_from_toml(tmp_path: Path) -> None:
    path = write(
        tmp_path / "reifeos.toml",
        '[hardware]\nbackend = "raspberry_pi"\ni2c_bus = 4\nsensor_type = "sht4x"\n'
        'sensor_address = 0x45\nexternal_sensor = true\nexternal_sensor_type = "aht2x"\n',
    )
    hw = load_settings(path).hardware
    assert (hw.i2c_bus, hw.sensor_type, hw.sensor_address) == (4, ClimateSensorType.SHT4X, 0x45)
    assert sensor_address(hw.external_sensor_type, hw.external_sensor_address) == 0x38


def test_default_climate_sensor_is_pi_agers_sht3x_on_bus_3() -> None:
    hw = HardwareSettings()
    assert (hw.i2c_bus, hw.sensor_type, hw.external_sensor) == (3, ClimateSensorType.SHT3X, False)
    assert sensor_address(hw.sensor_type, hw.sensor_address) == 0x44
    assert [t.label for t in ClimateSensorType] == [
        "SHT3x",
        "SHT85",
        "SHT4x",
        "AHT1x",
        "AHT2x",
        "AHT30",
    ]


@pytest.mark.parametrize(
    ("values", "message"),
    [
        (
            {"sensor_type": "aht2x", "sensor_address": 0x45},
            "passt nicht zu AHT2x, möglich ist 0x38",
        ),
        ({"external_sensor_type": "sht85", "external_sensor_address": 0x45}, "SHT85"),
        (
            {"backend": "raspberry_pi", "external_sensor": True},
            "beide die I2C-Adresse 0x44",
        ),
        (
            {"backend": "raspberry_pi", "meat_probes": 2, "display": True},
            r"Fleischfühler \(meat_probes, kommt in Schritt 2\.8\); Display",
        ),
        ({"backend": "raspberry_pi", "scales": 1}, r"Waagen \(scales, Schritt 2\.9\)"),
        ({"backend": "raspberry_pi", "camera": True}, r"Webcam \(camera, Schritt 3\.6\)"),
        (
            {"backend": "raspberry_pi", "current_sensor": True},
            r"Stromsensor \(current_sensor, Schritt 2\.8\)",
        ),
    ],
)
def test_invalid_hardware_is_rejected(values: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        HardwareSettings.model_validate(values)


def test_simulator_does_not_care_about_addresses_or_missing_drivers() -> None:
    hw = HardwareSettings(external_sensor=True, meat_probes=4, scales=2, display=True)
    assert hw.backend is HardwareBackend.SIMULATOR
    second = HardwareSettings(
        backend=HardwareBackend.RASPBERRY_PI,
        external_sensor=True,
        external_sensor_address=0x45,
    )
    assert second.external_sensor_address == 0x45


def test_simulated_compressor_fault_from_toml(tmp_path: Path) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text(
        '[hardware]\ncurrent_sensor = true\n[simulator]\ncompressor_fault = "no_stop"\n',
        encoding="utf-8",
    )
    settings = load_settings(path)
    assert settings.hardware.current_sensor is True
    assert settings.simulator.compressor_fault is CompressorFault.NO_STOP
    path.write_text('[simulator]\ncompressor_fault = "kaputt"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="compressor_fault"):
        load_settings(path)
