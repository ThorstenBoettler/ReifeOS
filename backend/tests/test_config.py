# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path

import pytest

from reifeos import config
from reifeos.config import ConfigError, HardwareBackend, load_settings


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
