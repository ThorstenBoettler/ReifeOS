# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path

import pytest
from pydantic import ValidationError

from reifeos import config
from reifeos.config import (
    ApiSettings,
    ClimateSensorType,
    CompressorFault,
    ConfigError,
    HardwareBackend,
    HardwareSettings,
    Settings,
    SimulatorSettings,
    UpdateSettings,
    bluetooth_address,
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
        "[api]\nport = 70000\n",
        '[api]\nhost = ""\n',
        "[api]\nsession_days = 0\n",
    ],
)
def test_invalid_values_are_rejected(tmp_path: Path, text: str) -> None:
    path = write(tmp_path / "reifeos.toml", text)
    with pytest.raises(ConfigError, match="Ungültige Konfiguration"):
        load_settings(path)


def test_example_configs_are_valid() -> None:
    backend = Path(__file__).parent.parent
    deployed = load_settings(backend / "deploy" / "reifeos.toml")
    assert deployed.data_dir == Path("/var/lib/reifeos")
    assert deployed.api == ApiSettings()
    assert deployed.update == UpdateSettings()
    development = load_settings(backend / "reifeos.dev.toml")
    assert development.data_dir == backend.parent / "data"
    assert development.api.host == "127.0.0.1"


def test_api_defaults_and_values_from_toml(tmp_path: Path) -> None:
    assert Settings().api == ApiSettings(enabled=True, host="0.0.0.0", port=8080, session_days=30)
    path = write(
        tmp_path / "reifeos.toml",
        '[api]\nenabled = false\nhost = "::"\nport = 8443\nsession_days = 7\n',
    )
    assert load_settings(path).api == ApiSettings(
        enabled=False, host="::", port=8443, session_days=7
    )


def test_climate_sensors_from_toml(tmp_path: Path) -> None:
    path = write(
        tmp_path / "reifeos.toml",
        '[hardware]\nbackend = "raspberry_pi"\ni2c_bus = 4\nsensor_type = "sht4x"\n'
        'sensor_address = 0x45\nexternal_sensor = true\nexternal_sensor_type = "aht2x"\n',
    )
    hw = load_settings(path).hardware
    assert (hw.i2c_bus, hw.sensor_type, hw.sensor_address) == (4, ClimateSensorType.SHT4X, 0x45)
    assert hw.external_sensor_type is ClimateSensorType.AHT2X
    assert sensor_address(hw.external_sensor_type, hw.external_sensor_address) == 0x38
    assert not hw.uses_mithermometer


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
        ({"backend": "raspberry_pi", "display_baudrate": 1200}, "display_baudrate"),
        ({"camera_width": 100}, "camera_width"),
        (
            {"backend": "raspberry_pi", "current_sensor": True, "meat_probes": 4},
            r"höchstens 3 Fleischfühler",
        ),
        (
            {"external_sensor": True, "external_sensor_type": "mithermometer"},
            r'fehlt mithermometer, .* mithermometer = "ATC_800BF3"',
        ),
        (
            {
                "external_sensor_type": "mithermometer",
                "mithermometer": "ATC_800BF3",
                "external_sensor_address": 0x45,
            },
            "keine I2C-Adresse",
        ),
        ({"mithermometer": "LYWSD03MMC"}, r"'LYWSD03MMC': erwartet wird der Name"),
        ({"external_sensor_type": "dht22"}, "external_sensor_type"),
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


@pytest.mark.parametrize(
    ("value", "address"),
    [
        ("ATC_800BF3", "A4:C1:38:80:0B:F3"),  # as Pi-Ager: "a4:c1:38:" + name[4:6] ...
        (" atc_800bf3 ", "A4:C1:38:80:0B:F3"),
        ("a4:c1:38:80:0b:f3", "A4:C1:38:80:0B:F3"),
        ("A4-C1-38-12-34-56", "A4:C1:38:12:34:56"),
    ],
)
def test_bluetooth_address_from_name_or_address(value: str, address: str) -> None:
    assert bluetooth_address(value) == address


@pytest.mark.parametrize("value", ["ATC_800BF", "ATC_800BFG", "MHO_800BF3", "A4:C1:38:80:0B"])
def test_bluetooth_address_rejects_other_text(value: str) -> None:
    with pytest.raises(ValueError, match="erwartet wird"):
        bluetooth_address(value)


def test_mithermometer_from_toml(tmp_path: Path) -> None:
    path = write(
        tmp_path / "reifeos.toml",
        '[hardware]\nbackend = "raspberry_pi"\nexternal_sensor = true\n'
        'external_sensor_type = "mithermometer"\nmithermometer = "ATC_800BF3"\n',
    )
    hw = load_settings(path).hardware
    assert hw.external_sensor_type == config.MITHERMOMETER
    assert hw.uses_mithermometer
    assert hw.mithermometer_address == "A4:C1:38:80:0B:F3"
    # without the external sensor switched on, the name may stay for later
    off = HardwareSettings(external_sensor_type="mithermometer", mithermometer="ATC_800BF3")
    assert not off.uses_mithermometer
    assert HardwareSettings().mithermometer_address is None


def test_real_mithermometer_needs_the_thermometer_as_external_sensor() -> None:
    with pytest.raises(ValidationError, match=r"real_mithermometer = true braucht"):
        Settings(simulator=SimulatorSettings(real_mithermometer=True))
    hardware = HardwareSettings(
        external_sensor=True, external_sensor_type="mithermometer", mithermometer="ATC_800BF3"
    )
    settings = Settings(hardware=hardware, simulator=SimulatorSettings(real_mithermometer=True))
    assert settings.simulator.real_mithermometer


def test_update_repository_must_be_on_github(tmp_path: Path) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text('[update]\nrepository = "https://evil.example/x"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="besitzer/name"):
        load_settings(path)
