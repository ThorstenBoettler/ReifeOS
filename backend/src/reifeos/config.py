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

import ipaddress
import re
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

DEFAULT_CONFIG_PATH = Path("/etc/reifeos/reifeos.toml")
DEFAULT_DATA_DIR = Path("/var/lib/reifeos")
DATABASE_FILENAME = "reifeos.sqlite3"
CREDENTIALS_FILENAME = "credentials.json"
TIMELAPSE_DIRNAME = "timelapse"
DEMO_DIRNAME = "demo"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid."""


class HardwareBackend(StrEnum):
    """Which hardware implementation the service talks to."""

    SIMULATOR = "simulator"
    """Simulated cabinet, runs anywhere (PC, CI, Pi without wiring)."""

    RASPBERRY_PI = "raspberry_pi"
    """Real sensors and relays on the GPIO header (available from phase 2)."""


class ClimateSensorType(StrEnum):
    """Climate sensors on the I2C bus, the ones Pi-Ager supports without DHT and SHT75."""

    SHT3X = "sht3x"
    SHT85 = "sht85"
    SHT4X = "sht4x"
    AHT1X = "aht1x"
    AHT2X = "aht2x"
    AHT30 = "aht30"

    @property
    def label(self) -> str:
        """The name as printed on the sensor, e.g. ``SHT3x``."""
        return self.value.upper().replace("X", "x")


SENSOR_ADDRESSES: Final[Mapping[ClimateSensorType, tuple[int, ...]]] = MappingProxyType(
    {
        ClimateSensorType.SHT3X: (0x44, 0x45),
        ClimateSensorType.SHT85: (0x44,),
        ClimateSensorType.SHT4X: (0x44, 0x45, 0x46),
        ClimateSensorType.AHT1X: (0x38, 0x39),
        ClimateSensorType.AHT2X: (0x38,),
        ClimateSensorType.AHT30: (0x38,),
    }
)
"""The I2C addresses a sensor type can have, the usual one first.

As in Pi-Ager (``pi_ager_names.I2C_SENSOR_ADDRESS``), where the second address has its
own type name: "SHT3x-mod" is an SHT3x at 0x45, "AHT1x-mod" an AHT1x at 0x39 and
"SHT4x-B"/"SHT4x-C" an SHT4x at 0x45/0x46.
"""


class CompressorFault(StrEnum):
    """A fault of the simulated compressor, to try the check with the current sensor."""

    NONE = "none"
    NO_START = "no_start"
    """The compressor does not run although its relay is on: no current, no cooling."""
    NO_STOP = "no_stop"
    """The compressor keeps running although its relay is off (welded contacts)."""


def sensor_address(sensor_type: ClimateSensorType, address: int | None) -> int:
    """The I2C address of a sensor: the configured one or the usual one of its type."""
    return SENSOR_ADDRESSES[sensor_type][0] if address is None else address


MITHERMOMETER: Final = "mithermometer"
"""``external_sensor_type`` of a Xiaomi MiThermometer 2 (LYWSD03MMC) with the custom
firmware, received over Bluetooth (step 2.11). Pi-Ager's second sensor type 14."""

type ExternalSensorType = ClimateSensorType | Literal["mithermometer"]

_ATC_NAME = re.compile(r"ATC_([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})")
_ADDRESS = re.compile(r"[0-9A-F]{2}([:-][0-9A-F]{2}){5}")


def bluetooth_address(name_or_address: str) -> str:
    """The Bluetooth address of a MiThermometer, e.g. ``A4:C1:38:80:0B:F3``.

    Pi-Ager asks for the name the custom firmware sends, ``ATC_`` and the last six digits
    of the address, and puts Xiaomi's prefix A4:C1:38 in front (``ATC_xxxxxx.py``). An
    address works as well, with colons or dashes. Raises ``ValueError`` for anything else.
    """
    value = name_or_address.strip().upper()
    if match := _ATC_NAME.fullmatch(value):
        return ":".join(("A4", "C1", "38", *match.groups()))
    if _ADDRESS.fullmatch(value):
        return value.replace("-", ":")
    raise ValueError(
        f"mithermometer = {name_or_address!r}: erwartet wird der Name wie im "
        "Pi-Ager-Webinterface (z. B. ATC_800BF3) oder die Bluetooth-Adresse "
        "(z. B. A4:C1:38:80:0B:F3)."
    )


class HardwareSettings(BaseModel):
    """Which hardware is used and which optional parts are installed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    backend: HardwareBackend = HardwareBackend.SIMULATOR
    demo: bool = False
    """The demo mode (0.22.0): the simulated cabinet instead of ``backend``, with data of its
    own (:attr:`Settings.state_dir`). Switched on the page "Hardware"."""
    relays_active_low: bool = True
    """The relay module switches on at 0 V (low), as with Pi-Ager's usual boards."""
    i2c_bus: int = Field(default=3, ge=0, le=99)
    """I2C bus of the climate sensors. Pi-Ager uses bus 3 (i2c-gpio on GPIO 17 and 27)."""
    sensor_type: ClimateSensorType = ClimateSensorType.SHT3X
    """Climate sensor in the cabinet."""
    sensor_address: int | None = None
    """Its I2C address; ``None`` is the usual address of the type."""
    external_sensor: bool = False
    """Second climate sensor outside the cabinet."""
    external_sensor_type: ExternalSensorType = ClimateSensorType.SHT3X
    """One of the I2C sensors, or ``"mithermometer"`` for the Bluetooth thermometer."""
    external_sensor_address: int | None = None
    mithermometer: str | None = None
    """The MiThermometer, by the name Pi-Ager's web interface shows (``ATC_800BF3``) or by
    its Bluetooth address. Needed with ``external_sensor_type = "mithermometer"``."""
    meat_probes: int = Field(default=0, ge=0, le=4)
    """Number of core temperature probes, on channels 1 to N of the MCP3204. Their types
    are calibrations (``reifeos probes set``, or taken over by the Pi-Ager import)."""
    spi_bus: int = Field(default=1, ge=0, le=9)
    """SPI bus of the MCP3204, chip select 0. Pi-Ager uses bus 1 (CS on GPIO 16)."""
    scales: int = Field(default=0, ge=0, le=2)
    """Number of scales, each a load cell with an HX711 on Pi-Ager's GPIOs (scale 1: data 5,
    clock 6; scale 2: data 10, clock 9). Calibrated with ``reifeos scale calibrate``."""
    display: bool = False
    """Nextion touch display with Pi-Ager's firmware, on the UART."""
    display_port: str = "/dev/serial0"
    """Serial port of the display. Pi-Ager: ``/dev/serial0`` (GPIO 14 and 15, with
    ``dtoverlay=miniuart-bt``)."""
    display_baudrate: Literal[2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400] = 9600
    """Tried first; if the display does not answer, all other speeds follow."""
    camera: bool = False
    """USB webcam for still pictures (``GET /api/camera``)."""
    camera_device: str | None = None
    """``None``: the first camera that delivers JPEG pictures; else e.g. ``/dev/video0`` or,
    stable across replugging, ``/dev/v4l/by-id/usb-…-video-index0``."""
    camera_width: int = Field(default=640, ge=160, le=4096)
    """Size of the picture (Pi-Ager: 640 x 480); the webcam takes the nearest it can."""
    camera_height: int = Field(default=480, ge=120, le=4096)
    current_sensor: bool = False
    """Current transducer on the compressor's supply line, on channel 4 of the MCP3204
    (Pi-Ager: LEM HO 6-P as meat probe 4); with it the control notices when the cooling
    fails."""

    @property
    def active_backend(self) -> HardwareBackend:
        """What the service really talks to: in the demo mode always the simulator."""
        return HardwareBackend.SIMULATOR if self.demo else self.backend

    @property
    def simulated(self) -> bool:
        return self.active_backend is HardwareBackend.SIMULATOR

    @property
    def mithermometer_address(self) -> str | None:
        """The Bluetooth address of :attr:`mithermometer`, if set."""
        return None if self.mithermometer is None else bluetooth_address(self.mithermometer)

    @property
    def uses_mithermometer(self) -> bool:
        """The external sensor is the MiThermometer."""
        return self.external_sensor and self.external_sensor_type == MITHERMOMETER

    @model_validator(mode="after")
    def _check_parts(self) -> Self:
        _check_address("sensor_address", self.sensor_type, self.sensor_address)
        if self.mithermometer is not None:
            bluetooth_address(self.mithermometer)
        external_type = self.external_sensor_type
        if isinstance(external_type, ClimateSensorType):
            _check_address("external_sensor_address", external_type, self.external_sensor_address)
        else:
            if self.external_sensor_address is not None:
                raise ValueError(
                    "Das MiThermometer hat keine I2C-Adresse: external_sensor_address "
                    "bitte weglassen."
                )
            if self.external_sensor and self.mithermometer is None:
                raise ValueError(
                    'Mit external_sensor_type = "mithermometer" fehlt mithermometer, der '
                    'Name wie im Pi-Ager-Webinterface, z. B. mithermometer = "ATC_800BF3".'
                )
        if self.backend is not HardwareBackend.RASPBERRY_PI:
            return self
        internal = sensor_address(self.sensor_type, self.sensor_address)
        if (
            self.external_sensor
            and isinstance(external_type, ClimateSensorType)
            and internal == sensor_address(external_type, self.external_sensor_address)
        ):
            raise ValueError(
                f"Innen- und Außensensor haben beide die I2C-Adresse {internal:#04x}. "
                "Einer braucht eine andere Adresse (sensor_address bzw. "
                "external_sensor_address), wie bei Pi-Ager z. B. SHT3x-mod mit 0x45."
            )
        if self.current_sensor and self.meat_probes == 4:
            raise ValueError(
                "Mit current_sensor = true ist Kanal 4 des MCP3204 der Stromsensor, wie bei "
                "Pi-Ager. Dann gehen höchstens 3 Fleischfühler (meat_probes = 3)."
            )
        return self


def _check_address(field: str, sensor_type: ClimateSensorType, address: int | None) -> None:
    allowed = SENSOR_ADDRESSES[sensor_type]
    if address is not None and address not in allowed:
        choices = " oder ".join(f"{a:#04x}" for a in allowed)
        raise ValueError(
            f"{field} = {address:#04x} passt nicht zu {sensor_type.label}, möglich ist {choices}."
        )


class SimulatorSettings(BaseModel):
    """Parameters of the simulated cabinet (with ``backend = "simulator"`` or ``demo``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ambient_temperature: float = Field(default=20.0, ge=-20, le=45)
    ambient_humidity: float = Field(default=55.0, ge=0, le=100)
    speed: float = Field(default=1.0, gt=0, le=10_000)
    """Time-lapse factor: 60 lets one real minute pass as one simulated hour."""
    noise: bool = True
    """Add measurement noise like real sensors."""
    gpio_relays: bool = False
    """Switch the real relays on the GPIO header as well, to watch the control at work on
    a Pi without sensors (the simulated cabinet still decides what is measured). Not in the
    demo mode, which leaves the real cabinet alone."""
    compressor_fault: CompressorFault = CompressorFault.NONE
    """Let the simulated compressor fail, for the check with the current sensor."""
    real_display: bool = False
    """Show the simulated cabinet on the real Nextion display (``display_port``), to try
    pages and buttons on a Pi without sensors."""
    real_mithermometer: bool = False
    """Take the external sensor's values from the real MiThermometer (``[hardware]
    mithermometer``) instead of simulating them, to try it with the service on a Pi
    without other sensors."""
    real_camera: bool = False
    """Take the pictures from the real USB webcam (``[hardware] camera_device``) instead of
    the simulator's picture, to try it with the service on a Pi without sensors."""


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
    input_interval_s: float = Field(default=0.4, gt=0, le=60)
    """How often switch, UPS and power monitor are read (Pi-Ager's switch thread: 0.4 s)."""


class ApiSettings(BaseModel):
    """The web API of the service (step 3.1), with its documentation under ``/api/docs``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    host: str = Field(default="0.0.0.0", min_length=1)
    """Address to listen on: ``0.0.0.0`` reaches the API from the whole network, ``127.0.0.1``
    only from the Pi itself, ``::`` also over IPv6."""
    port: int = Field(default=8080, ge=0, le=65535)
    """TCP port; 0 lets the system pick a free one (for tests)."""
    session_days: int = Field(default=30, ge=1, le=365)
    """A login lasts this many days after the last request from that browser."""
    web_dir: Path | None = None
    """The built web interface (step 4.1); ``None``: the one in the package
    (``reifeos/web``, from ``npm run build`` in ``frontend/``)."""
    trusted_proxies: tuple[str, ...] = ()
    """Reverse proxies in front of the service (for HTTPS, such as Nginx Proxy Manager), as
    addresses or networks (``192.168.1.5``, ``10.0.0.0/24``). Their ``X-Forwarded-For`` and
    ``X-Forwarded-Proto`` count: the login lock sees the real browser, the cookie is
    ``Secure`` over HTTPS. The Pi itself (``127.0.0.1``, ``::1``) is always trusted."""

    @field_validator("trusted_proxies")
    @classmethod
    def _check_proxies(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for entry in value:
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise ValueError(
                    f"trusted_proxies: {entry!r} ist keine IP-Adresse und kein Netz."
                ) from None
        return value


class NetworkSettings(BaseModel):
    """What the Pi does without network (step 5.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    auto_hotspot: bool = True
    """Without network: at the first start (no password yet) the open hotspot
    „ReifeOS-Einrichtung“ after 90 s, later the hotspot set up in ReifeOS after 10 minutes.
    An empty hotspot gives the known WLANs another try every 5 minutes."""


DEFAULT_REPOSITORY: Final = "ThorstenBoettler/ReifeOS"
_REPOSITORY: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")


class UpdateSettings(BaseModel):
    """New versions without a new SD card (step 5.2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    repository: str = DEFAULT_REPOSITORY
    """The public GitHub repository whose releases are the new versions."""
    check: bool = True
    """Look once a day whether there is a newer version; installing it is up to a person."""

    @field_validator("repository")
    @classmethod
    def _repository(cls, value: str) -> str:
        if not _REPOSITORY.match(value) or ".." in value:
            raise ValueError("erwartet besitzer/name eines GitHub-Repositorys")
        return value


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
    api: ApiSettings = ApiSettings()
    network: NetworkSettings = NetworkSettings()
    update: UpdateSettings = UpdateSettings()

    @property
    def state_dir(self) -> Path:
        """Where the data of this run are: ``data_dir``, in the demo mode a folder in it, so
        nothing simulated gets into the real history (:mod:`reifeos.demo`)."""
        return self.data_dir / DEMO_DIRNAME if self.hardware.demo else self.data_dir

    @property
    def database_path(self) -> Path:
        return self.state_dir / DATABASE_FILENAME

    @property
    def credentials_path(self) -> Path:
        """Access data of the messages and MQTT, only for the service (step 3.4)."""
        return self.state_dir / CREDENTIALS_FILENAME

    @property
    def timelapse_dir(self) -> Path:
        """The pictures of the timelapses (0.5.0)."""
        return self.state_dir / TIMELAPSE_DIRNAME

    @model_validator(mode="after")
    def _check_real_parts(self) -> Self:
        if self.simulator.real_mithermometer and not self.hardware.uses_mithermometer:
            raise ValueError(
                "real_mithermometer = true braucht unter [hardware] external_sensor = true, "
                'external_sensor_type = "mithermometer" und mithermometer = "ATC_…".'
            )
        return self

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
