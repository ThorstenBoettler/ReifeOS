# SPDX-License-Identifier: GPL-3.0-only
"""Service configuration.

Settings come from three places, later ones win:

1. defaults in this module,
2. a TOML file (``/etc/reifeos/reifeos.toml`` on the Pi, see ``deploy/reifeos.toml``),
3. environment variables with the prefix ``REIFEOS_``; nested keys are joined with
   ``__``, e.g. ``REIFEOS_HARDWARE__BACKEND=simulator``.

Relative paths in the TOML file are resolved against the directory of that file, so a
development config can point at ``../data`` and works from any working directory.
"""

from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

DEFAULT_CONFIG_PATH = Path("/etc/reifeos/reifeos.toml")
DEFAULT_DATA_DIR = Path("/var/lib/reifeos")
DATABASE_FILENAME = "reifeos.sqlite3"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid."""


class HardwareBackend(StrEnum):
    """Which hardware implementation the service talks to."""

    SIMULATOR = "simulator"
    """Simulated cabinet, runs anywhere (PC, CI, Pi without wiring)."""

    RASPBERRY_PI = "raspberry_pi"
    """Real sensors and relays on the GPIO header (available from phase 2)."""


class HardwareSettings(BaseModel):
    """Which hardware is used and which optional parts are installed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    backend: HardwareBackend = HardwareBackend.SIMULATOR
    relays_active_low: bool = True
    """The relay module switches on at 0 V (low), as with Pi-Ager's usual boards."""
    external_sensor: bool = False
    """Second climate sensor outside the cabinet."""
    meat_probes: int = Field(default=0, ge=0, le=4)
    """Number of core temperature probes."""
    scales: int = Field(default=0, ge=0, le=2)
    display: bool = False
    camera: bool = False


class SimulatorSettings(BaseModel):
    """Parameters of the simulated cabinet (only used with ``backend = "simulator"``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ambient_temperature: float = Field(default=20.0, ge=-20, le=45)
    ambient_humidity: float = Field(default=55.0, ge=0, le=100)
    speed: float = Field(default=1.0, gt=0, le=10_000)
    """Time-lapse factor: 60 lets one real minute pass as one simulated hour."""
    noise: bool = True
    """Add measurement noise like real sensors."""


class CoreSettings(BaseModel):
    """Timing and fault handling of the core service."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    measure_interval_s: float = Field(default=10.0, gt=0, le=600)
    """How often all sensors are read."""
    store_interval_s: float = Field(default=60.0, gt=0, le=3600)
    """How often a measurement is written to the database."""
    sensor_timeout_s: float = Field(default=5.0, gt=0, le=60)
    """A sensor read taking longer than this counts as a failure."""
    sensor_failure_threshold: int = Field(default=3, ge=1, le=100)
    """Consecutive failed reads until a sensor counts as failed. If it is the climate
    sensor of the cabinet, the cabinet goes into the safe state."""


class Settings(BaseSettings):
    """Effective configuration of the ReifeOS service."""

    model_config = SettingsConfigDict(
        env_prefix="REIFEOS_",
        env_nested_delimiter="__",
        extra="forbid",
        frozen=True,
    )

    data_dir: Path = Field(
        default=DEFAULT_DATA_DIR,
        description="Directory for the database and other persistent state.",
    )
    log_level: LogLevel = "INFO"
    hardware: HardwareSettings = HardwareSettings()
    simulator: SimulatorSettings = SimulatorSettings()
    core: CoreSettings = CoreSettings()

    @property
    def database_path(self) -> Path:
        return self.data_dir / DATABASE_FILENAME

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Priority from high to low. No .env files and no secrets dir: the service is
        # configured by its TOML file and, for tests and development, the environment.
        return (env_settings, init_settings)


def load_settings(config_path: Path | None = None) -> Settings:
    """Load the settings.

    ``config_path=None`` reads :data:`DEFAULT_CONFIG_PATH` if it exists and falls back to
    the defaults otherwise. An explicitly given path must exist.
    """
    path = config_path
    if path is None and DEFAULT_CONFIG_PATH.is_file():
        path = DEFAULT_CONFIG_PATH

    file_values: dict[str, Any] = {}
    if path is not None:
        if not path.is_file():
            raise ConfigError(f"Konfigurationsdatei nicht gefunden: {path}")
        try:
            file_values = TomlConfigSettingsSource(Settings, toml_file=path)()
        except (OSError, ValueError) as exc:  # tomllib.TOMLDecodeError is a ValueError
            raise ConfigError(f"Konfigurationsdatei {path} ist nicht lesbar: {exc}") from exc
        data_dir = file_values.get("data_dir")
        if isinstance(data_dir, str) and not Path(data_dir).is_absolute():
            file_values["data_dir"] = (path.parent / data_dir).resolve()

    try:
        return Settings(**file_values)
    except ValidationError as exc:
        source = path or "Umgebungsvariablen"
        raise ConfigError(f"Ungültige Konfiguration ({source}):\n{exc}") from exc
