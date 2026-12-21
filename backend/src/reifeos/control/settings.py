# SPDX-License-Identifier: GPL-3.0-only
"""Settings of the climate control and where they come from.

ReifeOS stores them in the settings table under the key ``climate``
(:class:`ClimateSettings` as JSON). Unlike Pi-Ager, the offsets and delays that depend
on the setpoint temperature are not stored as values but as the three parameter tables
Pi-Ager 4.1.3 has; :meth:`ClimateSettings.parameters` evaluates them for the current
setpoint. So a new setpoint, from the settings or later from an aging program, always
brings the matching offsets with it.

The humidity offset of a climate sensor is a calibration: ``calibrations`` entry
``climate`` or ``climate_external`` with ``{"humidity_offset": ...}``. The core adds it
to every reading, as Pi-Ager's sensor classes do.

The timers of fans, light and UV light (step 2.4) are stored under ``timers``
(:class:`TimerSettings`), in seconds like in Pi-Ager.

All of them come from the Pi-Ager import (:func:`settings_from_piager`,
:func:`timers_from_piager`). A database that was imported before a step only has the
``piager.*`` keys; :func:`load` then maps them on the fly.
"""

import itertools
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from reifeos.control.climate import ClimateParameters, Dehumidification, Mode, interpolate
from reifeos.control.timers import FanTimer, LightMode, LightTimer, TimerParameters
from reifeos.db import calibrations, settings
from reifeos.db._common import JsonValue

CLIMATE_KEY = "climate"
TIMERS_KEY = "timers"
CLIMATE_SENSORS = ("climate", "climate_external")
"""Calibration entries of the two climate sensors (named like the core's sensors)."""

# Pi-Ager's sensor numbers (pi_ager_names.SUPPORTED_*_SENSOR_TYPES) are the column names
# of its humidity_offset table
PIAGER_MAIN_SENSORS = {
    1: "DHT11",
    2: "DHT22",
    3: "SHT75",
    4: "SHT85",
    5: "SHT3x",
    6: "SHT3x-mod",
    7: "AHT1x",
    8: "AHT1x-mod",
    9: "AHT2x",
    10: "AHT30",
    11: "SHT4x-A",
    12: "SHT4x-B",
    13: "SHT4x-C",
}
PIAGER_SECOND_SENSORS = {
    number: name for number, name in PIAGER_MAIN_SENSORS.items() if number >= 4
} | {14: "MiThermometer"}

Offset = Annotated[float, Field(ge=-30, le=30)]
Delay = Annotated[float, Field(ge=0, le=60)]
Hysteresis = Annotated[float, Field(ge=0, le=50)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TemperatureOffsets(_Model):
    """A row of Pi-Ager's ``temperature_control_params``."""

    setpoint_temperature: float
    cooling_offset: Offset
    heating_offset: Offset


class HumidityOffsets(_Model):
    """A row of Pi-Ager's ``humidifier_params`` or ``dehumidifier_params``."""

    setpoint_temperature: float
    delay_min: Delay
    offset: Offset


def _temperatures(*rows: tuple[float, float, float]) -> tuple[TemperatureOffsets, ...]:
    return tuple(
        TemperatureOffsets(setpoint_temperature=t, cooling_offset=c, heating_offset=h)
        for t, c, h in rows
    )


def _humidities(*rows: tuple[float, float, float]) -> tuple[HumidityOffsets, ...]:
    return tuple(HumidityOffsets(setpoint_temperature=t, delay_min=d, offset=o) for t, d, o in rows)


# defaults of a new Pi-Ager 4.1.3 (var/www/config/pi-ager.sqlite3.sql)
DEFAULT_TEMPERATURE_OFFSETS = _temperatures(*((t, 0.5, -0.5) for t in (2, 6, 10, 14, 18, 22)))
DEFAULT_HUMIDIFIER_OFFSETS = _humidities(
    (2, 0, 9), (6, 0, 6), (10, 0, 2), (14, 3, -2), (18, 4, -2), (22, 5, -2)
)
DEFAULT_DEHUMIDIFIER_OFFSETS = _humidities(*((t, 0, 0) for t in (2, 6, 10, 14, 18, 22)))


class ClimateSettings(_Model):
    """What the user sets for the climate control. Defaults as in a new Pi-Ager 4.1.3."""

    mode: Mode = Mode.AUTOMATIC_DEHUMIDIFYING
    setpoint_temperature: float = Field(default=20.0, ge=-11, le=70)
    setpoint_humidity: float = Field(default=80.0, ge=0, le=95)
    cooling_hysteresis: Hysteresis = 1.6
    heating_hysteresis: Hysteresis = 5.0
    humidifier_hysteresis: Hysteresis = 3.0
    dehumidifier_hysteresis: Hysteresis = 2.0
    saturation_point: float = Field(default=93.0, ge=80, le=100)
    dehumidification: Dehumidification = Dehumidification.EXHAUST_AND_DEHUMIDIFIER
    humidity_check: bool = True
    humidity_check_hysteresis: float = Field(default=0.2, ge=0, le=10)
    temperature_offsets: tuple[TemperatureOffsets, ...] = DEFAULT_TEMPERATURE_OFFSETS
    """Compressor and heater offsets by setpoint temperature."""
    humidifier_offsets: tuple[HumidityOffsets, ...] = DEFAULT_HUMIDIFIER_OFFSETS
    """Humidifier block after the compressor and humidifier offset by setpoint."""
    dehumidifier_offsets: tuple[HumidityOffsets, ...] = DEFAULT_DEHUMIDIFIER_OFFSETS
    """Dehumidifier run-on time and dehumidifier offset by setpoint."""

    @model_validator(mode="after")
    def _check_tables(self) -> Self:
        tables: dict[str, tuple[TemperatureOffsets, ...] | tuple[HumidityOffsets, ...]] = {
            "temperature_offsets": self.temperature_offsets,
            "humidifier_offsets": self.humidifier_offsets,
            "dehumidifier_offsets": self.dehumidifier_offsets,
        }
        for name, rows in tables.items():
            if not rows:
                raise ValueError(f"{name}: mindestens eine Zeile nötig")
            temperatures = [row.setpoint_temperature for row in rows]
            if any(b <= a for a, b in itertools.pairwise(temperatures)):
                raise ValueError(f"{name}: Solltemperaturen müssen aufsteigend sein")
        return self

    def parameters(self) -> ClimateParameters:
        """The parameters of the control, with the offsets for the current setpoint."""
        sp = self.setpoint_temperature
        cooling_offset, heating_offset = interpolate(
            [
                (r.setpoint_temperature, r.cooling_offset, r.heating_offset)
                for r in self.temperature_offsets
            ],
            sp,
        )
        humidifier_delay, humidifier_offset = interpolate(
            [(r.setpoint_temperature, r.delay_min, r.offset) for r in self.humidifier_offsets], sp
        )
        dehumidifier_delay, dehumidifier_offset = interpolate(
            [(r.setpoint_temperature, r.delay_min, r.offset) for r in self.dehumidifier_offsets],
            sp,
        )
        return ClimateParameters(
            mode=self.mode,
            setpoint_temperature=sp,
            setpoint_humidity=self.setpoint_humidity,
            cooling_hysteresis=self.cooling_hysteresis,
            heating_hysteresis=self.heating_hysteresis,
            cooling_hysteresis_offset=cooling_offset,
            heating_hysteresis_offset=heating_offset,
            humidifier_hysteresis=self.humidifier_hysteresis,
            humidifier_hysteresis_offset=humidifier_offset,
            dehumidifier_hysteresis=self.dehumidifier_hysteresis,
            dehumidifier_hysteresis_offset=dehumidifier_offset,
            saturation_point=self.saturation_point,
            dehumidification=self.dehumidification,
            # Pi-Ager reads the delays with int(), which cuts off the fraction
            humidifier_delay_min=int(humidifier_delay),
            dehumidifier_delay_min=int(dehumidifier_delay),
            humidity_check=self.humidity_check,
            humidity_check_hysteresis=self.humidity_check_hysteresis,
        )


Seconds = Annotated[int, Field(ge=0, le=86_400)]
"""A timer duration; Pi-Ager's settings page allows 0 to 1440 minutes."""


class FanTimerSettings(_Model):
    """Circulation or exhaust fan: ``on_s`` on, then ``off_s`` pause."""

    on_s: Seconds = 0
    off_s: Seconds = 0
    """0 means always on (unless ``on_s`` is 0 as well)."""


class LightTimerSettings(_Model):
    """UV light or light: off, intervals or daily at a time (see :class:`LightMode`)."""

    mode: LightMode = LightMode.OFF
    on_s: Seconds = 0
    off_s: Seconds = 0
    switch_on_hour: int = Field(default=0, ge=0, le=23)
    switch_on_minute: int = Field(default=0, ge=0, le=59)


class TimerSettings(_Model):
    """What the user sets for the timers. Defaults as in a new Pi-Ager 4.1.3."""

    circulation: FanTimerSettings = FanTimerSettings(on_s=86_400, off_s=0)
    exhaust: FanTimerSettings = FanTimerSettings(on_s=0, off_s=86_400)
    uv: LightTimerSettings = LightTimerSettings(
        mode=LightMode.INTERVAL, on_s=86_400, off_s=0, switch_on_hour=11, switch_on_minute=30
    )
    light: LightTimerSettings = LightTimerSettings(
        mode=LightMode.OFF, on_s=0, off_s=86_400, switch_on_hour=12, switch_on_minute=30
    )
    uv_enabled: bool = True
    """``False`` pauses the UV light (Pi-Ager's button "UV-Licht aus")."""
    uv_circulation: bool = False
    """The circulation fan runs while the UV light is on (Pi-Ager ``uv_check``)."""

    def parameters(self) -> TimerParameters:
        def fan(timer: FanTimerSettings) -> FanTimer:
            return FanTimer(on_s=timer.on_s, off_s=timer.off_s)

        def light(timer: LightTimerSettings) -> LightTimer:
            return LightTimer(
                mode=timer.mode,
                on_s=timer.on_s,
                off_s=timer.off_s,
                switch_on_hour=timer.switch_on_hour,
                switch_on_minute=timer.switch_on_minute,
            )

        return TimerParameters(
            circulation=fan(self.circulation),
            exhaust=fan(self.exhaust),
            uv=light(self.uv),
            light=light(self.light),
            uv_enabled=self.uv_enabled,
            uv_circulation=self.uv_circulation,
        )


class SettingsError(ValueError):
    """Stored or imported settings cannot be used."""


def _number(value: JsonValue) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


type Row = tuple[float, float, float]


def _rows(value: JsonValue, *columns: str) -> list[Row]:
    """Rows of an imported Pi-Ager parameter table, in Pi-Ager's order (by id)."""
    if not isinstance(value, list):
        return []
    rows: list[tuple[int, Row]] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        numbers = [_number(row.get(column)) for column in columns]
        a, b, c = numbers
        if a is None or b is None or c is None:
            raise SettingsError(f"Zeile ohne Zahlen in der Tabelle: {row}")
        ident = _number(row.get("id"))
        rows.append((int(ident) if ident is not None else len(rows), (a, b, c)))
    return [values for _, values in sorted(rows)]


def settings_from_piager(values: Mapping[str, JsonValue]) -> ClimateSettings:
    """Map Pi-Ager's settings (the imported ``piager.*`` keys) to ReifeOS'.

    Pi-Ager before 4.1 has no parameter tables, only the offsets and delays in its
    config; they become tables with one row, which apply to every setpoint. A key a
    Pi-Ager version does not have keeps the ReifeOS default (``dehumidifier_turn_off_
    delay`` came with 4.1; without it the dehumidifier has no run-on time).
    """
    config = values.get("piager.config")
    if not isinstance(config, dict):
        raise SettingsError("Keine Pi-Ager-Einstellungen (piager.config) vorhanden.")

    def number(key: str) -> float | None:
        return _number(config.get(key))

    fields: dict[str, object] = {}
    plain = {
        "setpoint_temperature": "setpoint_temperature",
        "cooling_hysteresis": "cooling_hysteresis",
        "heating_hysteresis": "heating_hysteresis",
        "humidifier_hysteresis": "humidifier_hysteresis",
        "dehumidifier_hysteresis": "dehumidifier_hysteresis",
        "saturation_point": "saturation_point",
        "humidity_check_hysteresis": "humidity_check_hysteresis",
    }
    for name, key in plain.items():
        if (value := number(key)) is not None:
            fields[name] = value
    # Pi-Ager reads these with int()
    integers = {
        "mode": "modus",
        "setpoint_humidity": "setpoint_humidity",
        "dehumidification": "dehumidifier_modus",
    }
    for name, key in integers.items():
        if (value := number(key)) is not None:
            fields[name] = int(value)
    if (value := number("dewpoint_check")) is not None:
        fields["humidity_check"] = int(value) != 0

    sp = fields.get("setpoint_temperature", ClimateSettings().setpoint_temperature)
    assert isinstance(sp, float)

    def table(key: str, columns: tuple[str, str, str], single: tuple[str, str]) -> list[Row]:
        """The parameter table, or else one row from the values in the config."""
        rows = _rows(values.get(key), *columns)
        if rows:
            return rows
        first, second = number(single[0]), number(single[1])
        if first is None and second is None:
            return []
        return [(sp, first or 0.0, second or 0.0)]

    temperature = table(
        "piager.temperature_control_params",
        ("setpoint_temp", "cooler_offset", "heater_offset"),
        ("cooling_hysteresis_offset", "heating_hysteresis_offset"),
    )
    humidifier = table(
        "piager.humidifier_params",
        ("setpoint_temp", "delay_humidifier", "offset_humidifier"),
        ("delay_humidify", "humidifier_hysteresis_offset"),
    )
    dehumidifier = table(
        "piager.dehumidifier_params",
        ("setpoint_temp", "delay_dehumidifier", "offset_dehumidifier"),
        ("dehumidifier_turn_off_delay", "dehumidifier_hysteresis_offset"),
    )
    tables = {
        "temperature_offsets": [
            {"setpoint_temperature": t, "cooling_offset": c, "heating_offset": h}
            for t, c, h in temperature
        ],
        "humidifier_offsets": [
            {"setpoint_temperature": t, "delay_min": d, "offset": o} for t, d, o in humidifier
        ],
        "dehumidifier_offsets": [
            {"setpoint_temperature": t, "delay_min": d, "offset": o} for t, d, o in dehumidifier
        ],
    }
    fields.update({name: rows for name, rows in tables.items() if rows})
    try:
        return ClimateSettings.model_validate(fields)
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


PIAGER_FAN_TIMERS = {"circulation": "circulation_air", "exhaust": "exhaust_air"}
PIAGER_LIGHT_TIMERS = {"uv": "uv", "light": "light"}


def timers_from_piager(values: Mapping[str, JsonValue]) -> TimerSettings:
    """Map Pi-Ager's timer settings (``piager.config``) to ReifeOS'.

    Whether the UV light is paused is not a setting in Pi-Ager but the value
    ``status_uv_manual`` in ``current_values`` (``piager.current_values``). An import
    from before step 2.4 does not have it; then the UV light stays paused rather than
    switching on unasked.
    """
    config = values.get("piager.config")
    if not isinstance(config, dict):
        raise SettingsError("Keine Pi-Ager-Einstellungen (piager.config) vorhanden.")

    def integer(key: str) -> int | None:
        value = _number(config.get(key))
        return None if value is None else int(value)  # Pi-Ager reads them with int()

    def timer(default: _Model, keys: Mapping[str, str]) -> dict[str, JsonValue]:
        fields: dict[str, JsonValue] = default.model_dump(mode="json")
        for name, key in keys.items():
            if (value := integer(key)) is not None:
                fields[name] = value
        return fields

    defaults = TimerSettings()
    fields: dict[str, JsonValue] = {}
    for name, prefix in PIAGER_FAN_TIMERS.items():
        keys = {"on_s": f"{prefix}_duration", "off_s": f"{prefix}_period"}
        fields[name] = timer(getattr(defaults, name), keys)
    for name, prefix in PIAGER_LIGHT_TIMERS.items():
        keys = {
            "mode": f"{prefix}_modus",
            "on_s": f"{prefix}_duration",
            "off_s": f"{prefix}_period",
            "switch_on_hour": f"switch_on_{prefix}_hour",
            "switch_on_minute": f"switch_on_{prefix}_minute",
        }
        fields[name] = timer(getattr(defaults, name), keys)
    if (value := integer("uv_check")) is not None:
        fields["uv_circulation"] = value != 0
    current = values.get("piager.current_values")
    paused = _number(current.get("status_uv_manual")) if isinstance(current, dict) else None
    fields["uv_enabled"] = paused is not None and int(paused) != 0
    try:
        return TimerSettings.model_validate(fields)
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


def humidity_offsets_from_piager(values: Mapping[str, JsonValue]) -> dict[str, float]:
    """Humidity offsets of the sensors Pi-Ager had configured (table ``humidity_offset``)."""
    config, offsets = values.get("piager.config"), values.get("piager.humidity_offset")
    if not isinstance(config, dict) or not isinstance(offsets, dict):
        return {}
    result: dict[str, float] = {}
    for sensor, key, names in (
        ("climate", "sensortype", PIAGER_MAIN_SENSORS),
        ("climate_external", "secondsensortype", PIAGER_SECOND_SENSORS),
    ):
        number = _number(config.get(key))
        name = names.get(int(number)) if number is not None else None
        offset = _number(offsets.get(name)) if name is not None else None
        if offset is not None:
            result[sensor] = offset
    return result


def validation_message(exc: ValidationError) -> str:
    """A validation error as one line: field: message; field: message."""
    parts = []
    for error in exc.errors():
        where = ".".join(str(part) for part in error["loc"])
        parts.append(f"{where}: {error['msg']}" if where else error["msg"])
    return "; ".join(parts)


@dataclass(frozen=True, slots=True)
class ControlSetup:
    """Everything the control needs from the database at startup."""

    climate: ClimateSettings | None
    """``None``: nothing to control with, the relays stay off."""
    humidity_offsets: dict[str, float] = field(default_factory=dict)
    source: str = ""
    """Where the climate settings came from (for the log)."""
    problem: str = ""
    """Why there are no climate settings."""
    timers: TimerSettings | None = None
    """``None``: no timers, the fans run only when the climate control needs them, light
    and UV light stay off."""
    timers_problem: str = ""
    """Why there are no timer settings although there should be."""


def load(conn: sqlite3.Connection) -> ControlSetup:
    """Read the control settings, from ReifeOS' own keys or else from a Pi-Ager import."""
    stored = settings.get_all(conn)
    offsets = humidity_offsets_from_piager(stored)
    for sensor in CLIMATE_SENSORS:
        calibration = calibrations.get(conn, sensor)
        if calibration is not None:
            value = _number(calibration.get("humidity_offset"))
            offsets[sensor] = value if value is not None else 0.0
    offsets = {sensor: value for sensor, value in offsets.items() if value}

    timers, timers_problem = _load_timers(stored)
    setup = ControlSetup(None, offsets, timers=timers, timers_problem=timers_problem)
    if CLIMATE_KEY in stored:
        try:
            climate = ClimateSettings.model_validate(stored[CLIMATE_KEY])
        except ValidationError as exc:
            problem = (
                f"Die gespeicherten Regelungseinstellungen sind ungültig: {validation_message(exc)}"
            )
            return replace(setup, problem=problem)
        return replace(setup, climate=climate, source="ReifeOS")
    if "piager.config" in stored:
        try:
            climate = settings_from_piager(stored)
        except SettingsError as exc:
            problem = f"Die Pi-Ager-Einstellungen lassen sich nicht übernehmen: {exc}"
            return replace(setup, problem=problem)
        return replace(setup, climate=climate, source="Pi-Ager-Import")
    return replace(
        setup,
        problem="Es gibt noch keine Regelungseinstellungen. Pi-Ager-Datenbank importieren "
        "(reifeos import-piager), ab Schritt 3.2 auch über die Oberfläche.",
    )


def _load_timers(stored: Mapping[str, JsonValue]) -> tuple[TimerSettings | None, str]:
    if TIMERS_KEY in stored:
        try:
            return TimerSettings.model_validate(stored[TIMERS_KEY]), ""
        except ValidationError as exc:
            return None, f"Die gespeicherte Zeitsteuerung ist ungültig: {validation_message(exc)}"
    if "piager.config" in stored:
        try:
            return timers_from_piager(stored), ""
        except SettingsError as exc:
            return None, f"Die Pi-Ager-Zeitsteuerung lässt sich nicht übernehmen: {exc}"
    return None, ""


def save_climate(conn: sqlite3.Connection, climate: ClimateSettings, ts: int | None = None) -> None:
    settings.save(conn, {CLIMATE_KEY: climate.model_dump(mode="json")}, ts)


def save_timers(conn: sqlite3.Connection, timers: TimerSettings, ts: int | None = None) -> None:
    settings.save(conn, {TIMERS_KEY: timers.model_dump(mode="json")}, ts)


def save_humidity_offsets(
    conn: sqlite3.Connection, offsets: Mapping[str, float], ts: int | None = None
) -> None:
    for sensor in CLIMATE_SENSORS:
        if sensor in offsets:
            calibrations.save(conn, sensor, {"humidity_offset": offsets[sensor]}, ts)
