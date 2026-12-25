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
(:class:`TimerSettings`), in seconds like in Pi-Ager. Defrosting (step 2.5) is stored
under ``defrost`` (:class:`DefrostSettings`), the check of the compressor with the
current sensor under ``compressor_check`` (:class:`CompressorCheckSettings`).

The monitoring, the switch and the buzzer (step 2.7) are stored under ``monitoring``,
``switch`` and ``buzzer`` (:mod:`reifeos.control.monitoring_settings`), the time until a
silent MiThermometer is reported under ``mithermometer`` (0.9.0; not in Pi-Ager).

All the others come from the Pi-Ager import (:func:`settings_from_piager`,
:func:`timers_from_piager`, :func:`defrost_from_piager`,
:func:`compressor_check_from_piager`, :func:`monitoring_from_piager`,
:func:`switch_from_piager`, :func:`buzzer_from_piager`). A database that was imported
before a step only has the ``piager.*`` keys; :func:`load` then maps them on the fly.
"""

import itertools
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from reifeos.control.climate import ClimateParameters, Dehumidification, Mode, interpolate
from reifeos.control.compressor_check import CompressorCheckParameters
from reifeos.control.defrost import DefrostParameters
from reifeos.control.monitoring_settings import (
    BeepPatternSettings,
    BuzzerSettings,
    EventKind,
    MiThermometerSettings,
    MonitoringSettings,
    NotificationSettings,
    SwitchSettings,
    SystemSettings,
)
from reifeos.control.switch import SwitchAction
from reifeos.control.timers import FanTimer, LightMode, LightTimer, TimerParameters
from reifeos.db import calibrations, settings
from reifeos.db._common import JsonValue
from reifeos.notify.channels import MessageChannel

CLIMATE_KEY = "climate"
TIMERS_KEY = "timers"
DEFROST_KEY = "defrost"
COMPRESSOR_CHECK_KEY = "compressor_check"
MONITORING_KEY = "monitoring"
MITHERMOMETER_KEY = "mithermometer"
SWITCH_KEY = "switch"
BUZZER_KEY = "buzzer"
NOTIFICATIONS_KEY = "notifications"
SYSTEM_KEY = "system"
CLIMATE_SENSORS = ("climate", "climate_external")
SETPOINT_TEMPERATURE_MIN = -11
SETPOINT_TEMPERATURE_MAX = 70
SETPOINT_HUMIDITY_MIN = 0
SETPOINT_HUMIDITY_MAX = 95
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
    setpoint_temperature: float = Field(
        default=20.0, ge=SETPOINT_TEMPERATURE_MIN, le=SETPOINT_TEMPERATURE_MAX
    )
    setpoint_humidity: float = Field(
        default=80.0, ge=SETPOINT_HUMIDITY_MIN, le=SETPOINT_HUMIDITY_MAX
    )
    cooling_hysteresis: Hysteresis = 1.6
    heating_hysteresis: Hysteresis = 5.0
    humidifier_hysteresis: Hysteresis = 3.0
    dehumidifier_hysteresis: Hysteresis = 2.0
    saturation_point: float = Field(default=93.0, ge=80, le=100)
    dehumidification: Dehumidification = Dehumidification.EXHAUST_AND_DEHUMIDIFIER
    humidity_check: bool = True
    humidity_check_hysteresis: float = Field(default=0.2, ge=0, le=10)
    compressor_delay_s: int = Field(default=60, ge=0, le=600)
    """Switch-on delay of the compressor; Pi-Ager's settings page allows 0 to 120 s."""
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
            compressor_delay_s=self.compressor_delay_s,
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


class DefrostSettings(_Model):
    """Defrosting the evaporator. Defaults as in a new Pi-Ager 4.1.3."""

    active: bool = True
    temperature_offset: float = Field(default=4.0, ge=0, le=30)
    """Defrosting ends this much above the setpoint (Pi-Ager allows 1 to 22 K)."""
    cycle_hours: int = Field(default=6, ge=1, le=24)
    temperature_limit: float = Field(default=8.0, ge=-11, le=70)
    """Only defrost while the setpoint is below this."""
    circulation: bool = True
    """Run the circulation fan while defrosting."""

    def parameters(self) -> DefrostParameters:
        return DefrostParameters(
            active=self.active,
            temperature_offset=self.temperature_offset,
            cycle_hours=self.cycle_hours,
            temperature_limit=self.temperature_limit,
            circulation=self.circulation,
        )


class CompressorCheckSettings(_Model):
    """Checking the compressor with the current sensor. Defaults as in a new Pi-Ager 4.1.3."""

    active: bool = True
    threshold_a: float = Field(default=1.0, ge=0.1, le=25)
    """Above this many amperes the compressor counts as running."""
    repeat_min: int = Field(default=15, ge=1, le=1440)
    """Minutes between repeated alarms."""

    def parameters(self) -> CompressorCheckParameters:
        return CompressorCheckParameters(
            active=self.active, threshold_a=self.threshold_a, repeat_min=self.repeat_min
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
        "compressor_delay_s": "delay_cooler",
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


def _table_fields(
    values: Mapping[str, JsonValue], table: str, columns: Mapping[str, tuple[str, type]]
) -> dict[str, JsonValue] | None:
    """The fields of a single-row Pi-Ager table (``piager.<table>``), ``None`` without it."""
    row = values.get(f"piager.{table}")
    if not isinstance(row, dict):
        return None
    fields: dict[str, JsonValue] = {}
    for name, (column, kind) in columns.items():
        value = _number(row.get(column))
        if value is None:
            continue
        if kind is bool:
            fields[name] = int(value) != 0
        elif kind is int:
            fields[name] = int(value)  # Pi-Ager reads them with int()
        else:
            fields[name] = value
    return fields


def defrost_from_piager(values: Mapping[str, JsonValue]) -> DefrostSettings | None:
    """Map Pi-Ager's ``config_defrost``; ``None`` if the import does not have it."""
    columns = {
        "active": ("active", bool),
        "temperature_offset": ("temperature", float),
        "cycle_hours": ("cycle_hours", int),
        "temperature_limit": ("temp_limit", float),
        "circulation": ("circulate_air", bool),
    }
    fields = _table_fields(values, "config_defrost", columns)
    if fields is None:
        return None
    try:
        return DefrostSettings.model_validate(fields)
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


def compressor_check_from_piager(
    values: Mapping[str, JsonValue],
) -> CompressorCheckSettings | None:
    """Map Pi-Ager's ``config_current_check``; ``None`` if the import does not have it.

    Whether there is a current sensor at all is part of the hardware configuration
    (``current_sensor``); Pi-Ager has it as type 18 of meat probe 4.
    """
    columns = {
        "active": ("current_check_active", bool),
        "threshold_a": ("current_threshold", float),
        "repeat_min": ("repeat_event_cycle", int),
    }
    fields = _table_fields(values, "config_current_check", columns)
    if fields is None:
        return None
    try:
        return CompressorCheckSettings.model_validate(fields)
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


def _config_fields(
    values: Mapping[str, JsonValue], columns: Mapping[str, tuple[str, type]]
) -> dict[str, JsonValue]:
    """Fields from Pi-Ager's config; keys a Pi-Ager version does not have are left out."""
    config = values.get("piager.config")
    fields: dict[str, JsonValue] = {}
    if not isinstance(config, dict):
        return fields
    for name, (key, kind) in columns.items():
        value = _number(config.get(key))
        if value is None:
            continue
        if kind is bool:
            fields[name] = int(value) == 1
        elif kind is int:
            fields[name] = int(value)  # Pi-Ager reads them with int()
        else:
            fields[name] = value
    return fields


def monitoring_from_piager(values: Mapping[str, JsonValue]) -> MonitoringSettings:
    """Limits, humidifier check, means and the UPS shutdown from Pi-Ager's config."""
    columns = {
        "temperature_low": ("internal_temperature_low_limit", float),
        "temperature_high": ("internal_temperature_high_limit", float),
        "temperature_hysteresis": ("internal_temperature_hysteresis", float),
        "temperature_average_min": ("temp_avg_maxlen", int),
        "humidity_average_min": ("hum_avg_maxlen", int),
        "humidifier_check": ("check_monitoring_humidifier", bool),
        "humidifier_check_delay_min": ("delay_monitoring_humidifier", int),
        "humidifier_check_tolerance": ("tolerance_monitoring_humidifier", int),
        "shutdown_on_battery_low": ("shutdown_on_batlow", bool),
    }
    try:
        return MonitoringSettings.model_validate(_config_fields(values, columns))
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


PIAGER_SWITCH_ACTIONS = {0: SwitchAction.NONE, 1: SwitchAction.OPEN, 2: SwitchAction.CLOSED}


def switch_from_piager(values: Mapping[str, JsonValue]) -> SwitchSettings:
    """``switch_control_light`` and ``switch_control_uv_light`` (0, 1, 2)."""
    fields = _config_fields(
        values, {"light": ("switch_control_light", int), "uv": ("switch_control_uv_light", int)}
    )
    actions: dict[str, JsonValue] = {}
    for name, number in fields.items():
        assert isinstance(number, int)
        if number not in PIAGER_SWITCH_ACTIONS:
            raise SettingsError(f"{name}: Pi-Ager kennt nur 0, 1 und 2, nicht {number}")
        actions[name] = PIAGER_SWITCH_ACTIONS[number].value
    return SwitchSettings.model_validate(actions)


PIAGER_EVENTS = {
    "Int_Temp_Low_Limit": EventKind.TEMPERATURE_LOW,
    "Int_Temp_High_Limit": EventKind.TEMPERATURE_HIGH,
    "humidifier_failure": EventKind.HUMIDIFIER_FAILURE,
    "ups_bat_low": EventKind.UPS_BATTERY_LOW,
    "ups_bat_ok": EventKind.UPS_BATTERY_OK,
    "powerfail": EventKind.POWER_FAILED,
    "powergood": EventKind.POWER_RESTORED,
    "switch_on": EventKind.SWITCH_CLOSED,
    "switch_off": EventKind.SWITCH_OPENED,
    "Defrost_started": EventKind.DEFROST_STARTED,
    "Defrost_stopped": EventKind.DEFROST_STOPPED,
    "cooler_turned_on_failure": EventKind.COMPRESSOR_NOT_RUNNING,
    "cooler_turned_off_failure": EventKind.COMPRESSOR_NOT_STOPPING,
}
"""Pi-Ager's events (``config_messenger_event``) and their counterparts in ReifeOS."""


def buzzer_from_piager(values: Mapping[str, JsonValue]) -> BuzzerSettings | None:
    """Beep sequences (``config_alarm``) and the events that sound them.

    An event sounds its sequence in Pi-Ager only if it is active and names one
    (``config_messenger_event.alarm``). ``None`` if the import has neither table.
    """
    rows, events = values.get("piager.config_alarm"), values.get("piager.config_messenger_event")
    if not isinstance(rows, list) and not isinstance(events, list):
        return None
    patterns: dict[str, BeepPatternSettings] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("alarm"), str):
            continue
        numbers = [_number(row.get(c)) for c in ("replication", "high_time", "low_time", "sleep")]
        repeat, on_s, off_s, pause_s = numbers
        if repeat is None or on_s is None or off_s is None or pause_s is None:
            raise SettingsError(f"Tonfolge ohne Zahlen: {row}")
        try:
            patterns[str(row["alarm"]).strip()] = BeepPatternSettings(
                repeat=int(repeat), on_s=on_s, off_s=off_s, pause_s=pause_s
            )
        except ValidationError as exc:
            raise SettingsError(f"Tonfolge {row['alarm']}: {validation_message(exc)}") from None
    mapping: dict[str, JsonValue] = {}
    for event in events if isinstance(events, list) else []:
        if not isinstance(event, dict) or _number(event.get("active")) != 1:
            continue
        name, kind = event.get("alarm"), PIAGER_EVENTS.get(str(event.get("event")))
        if isinstance(name, str) and name.strip() and kind is not None:
            mapping[kind.value] = name.strip()
    try:
        return BuzzerSettings.model_validate(
            {"patterns": {k: v.model_dump() for k, v in patterns.items()}, "events": mapping}
            if patterns
            else {"events": mapping}
        )
    except ValidationError as exc:
        raise SettingsError(validation_message(exc)) from None


PIAGER_COLUMNS: Final = {
    "e-mail": MessageChannel.EMAIL,
    "pushover": MessageChannel.PUSHOVER,
    "telegram": MessageChannel.TELEGRAM,
}
PIAGER_MESSAGE_EVENTS: Final = {
    "Mi_Sensor_failed": EventKind.SENSOR_FAILED,
    "Mi_Sensor_ok": EventKind.SENSOR_RECOVERED,
}
"""Events Pi-Ager only reports as messages, beyond those it also beeps for."""
PIAGER_EXCEPTION_EVENTS: Final = (
    EventKind.TASK_CRASHED,
    EventKind.SENSOR_FAILED,
    EventKind.SAFE_STATE_ENTERED,
)
"""What a Pi-Ager exception is in ReifeOS: a crash, a failing sensor, the stop."""


def notifications_from_piager(values: Mapping[str, JsonValue]) -> NotificationSettings | None:
    """The channels per event from ``config_messenger_event`` and ``_exception``.

    Only active rows count, as in Pi-Ager; its access data stay behind (they go into
    ReifeOS' own file, step 3.4). Pi-Ager reports an exception (a sensor
    that fails, a crash) on the channels of its row and then stops; ReifeOS reports a
    crash, a failed sensor and the safe state on the channels of all active rows.
    ``None`` if the import has neither table.
    """
    events, exceptions = (
        values.get("piager.config_messenger_event"),
        values.get("piager.config_messenger_exception"),
    )
    if not isinstance(events, list) and not isinstance(exceptions, list):
        return None
    routing: dict[EventKind, list[MessageChannel]] = {}

    def add(kind: EventKind, row: Mapping[str, JsonValue]) -> None:
        for column, channel in PIAGER_COLUMNS.items():
            if _flag(row.get(column)):
                channels = routing.setdefault(kind, [])
                if channel not in channels:
                    channels.append(channel)

    for row in events if isinstance(events, list) else []:
        if not isinstance(row, dict) or not _flag(row.get("active")):
            continue
        name = str(row.get("event"))
        kind = PIAGER_EVENTS.get(name) or PIAGER_MESSAGE_EVENTS.get(name)
        if kind is not None:
            add(kind, row)
    for row in exceptions if isinstance(exceptions, list) else []:
        if isinstance(row, dict) and _flag(row.get("active")):
            for kind in PIAGER_EXCEPTION_EVENTS:
                add(kind, row)
    return NotificationSettings(events=routing)


def _flag(value: JsonValue) -> bool:
    return _number(value) == 1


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
    defrost: DefrostSettings | None = None
    """``None``: no defrosting."""
    defrost_problem: str = ""
    compressor_check: CompressorCheckSettings | None = None
    """``None``: the compressor is not checked, even with a current sensor."""
    compressor_check_problem: str = ""
    monitoring: MonitoringSettings | None = None
    """``None``: nothing stored or imported, the monitoring runs with the defaults."""
    monitoring_problem: str = ""
    mithermometer: MiThermometerSettings | None = None
    """``None``: nothing stored, a silent MiThermometer is reported after the default time."""
    mithermometer_problem: str = ""
    switch: SwitchSettings | None = None
    """``None``: the switch does nothing with light and UV light."""
    switch_problem: str = ""
    buzzer: BuzzerSettings | None = None
    """``None``: the default beep sequences, no event sounds one."""
    buzzer_problem: str = ""
    notifications: NotificationSettings | None = None
    """``None``: no event is reported to people (MQTT gets them all anyway)."""
    notifications_problem: str = ""
    system: SystemSettings | None = None
    """``None``: nothing stored, the service writes German."""
    system_problem: str = ""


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

    timers, timers_problem = _load_optional(
        stored, TIMERS_KEY, TimerSettings, timers_from_piager, "die Zeitsteuerung"
    )
    defrost, defrost_problem = _load_optional(
        stored, DEFROST_KEY, DefrostSettings, defrost_from_piager, "das Abtauen"
    )
    check, check_problem = _load_optional(
        stored,
        COMPRESSOR_CHECK_KEY,
        CompressorCheckSettings,
        compressor_check_from_piager,
        "die Prüfung des Kompressors",
    )
    monitoring, monitoring_problem = _load_optional(
        stored, MONITORING_KEY, MonitoringSettings, monitoring_from_piager, "die Überwachung"
    )
    mithermometer, mithermometer_problem = _load_optional(
        stored, MITHERMOMETER_KEY, MiThermometerSettings, lambda _: None, "das MiThermometer"
    )
    switch, switch_problem = _load_optional(
        stored, SWITCH_KEY, SwitchSettings, switch_from_piager, "den Schalter"
    )
    buzzer, buzzer_problem = _load_optional(
        stored, BUZZER_KEY, BuzzerSettings, buzzer_from_piager, "den Summer"
    )
    notifications, notifications_problem = _load_optional(
        stored,
        NOTIFICATIONS_KEY,
        NotificationSettings,
        notifications_from_piager,
        "die Benachrichtigungen",
    )
    system, system_problem = _load_optional(
        stored, SYSTEM_KEY, SystemSettings, lambda _: None, "das System"
    )
    setup = ControlSetup(
        None,
        offsets,
        timers=timers,
        timers_problem=timers_problem,
        defrost=defrost,
        defrost_problem=defrost_problem,
        compressor_check=check,
        compressor_check_problem=check_problem,
        monitoring=monitoring,
        monitoring_problem=monitoring_problem,
        mithermometer=mithermometer,
        mithermometer_problem=mithermometer_problem,
        switch=switch,
        switch_problem=switch_problem,
        buzzer=buzzer,
        buzzer_problem=buzzer_problem,
        notifications=notifications,
        notifications_problem=notifications_problem,
        system=system,
        system_problem=system_problem,
    )
    if CLIMATE_KEY in stored:
        try:
            climate = ClimateSettings.model_validate(_with_compressor_delay(stored))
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
        "(reifeos import-piager) oder über die API einstellen (PATCH /api/settings).",
    )


def _with_compressor_delay(stored: Mapping[str, JsonValue]) -> JsonValue:
    """The stored climate settings; those stored before step 2.5 get Pi-Ager's delay."""
    climate = stored[CLIMATE_KEY]
    config = stored.get("piager.config")
    if isinstance(climate, dict) and "compressor_delay_s" not in climate:
        delay = _number(config.get("delay_cooler")) if isinstance(config, dict) else None
        if delay is not None:
            return {**climate, "compressor_delay_s": int(delay)}
    return climate


def _load_optional[M: BaseModel](
    stored: Mapping[str, JsonValue],
    key: str,
    model: type[M],
    from_piager: Callable[[Mapping[str, JsonValue]], M | None],
    what: str,
) -> tuple[M | None, str]:
    """Settings from their own key, else mapped from a Pi-Ager import, plus a problem."""
    if key in stored:
        try:
            return model.model_validate(stored[key]), ""
        except ValidationError as exc:
            problem = validation_message(exc)
            return None, f"Die gespeicherten Einstellungen für {what} sind ungültig: {problem}"
    if "piager.config" in stored:
        try:
            return from_piager(stored), ""
        except SettingsError as exc:
            return None, f"Die Pi-Ager-Einstellungen für {what} lassen sich nicht übernehmen: {exc}"
    return None, ""


def save_climate(conn: sqlite3.Connection, climate: ClimateSettings, ts: int | None = None) -> None:
    settings.save(conn, {CLIMATE_KEY: climate.model_dump(mode="json")}, ts)


def save_timers(conn: sqlite3.Connection, timers: TimerSettings, ts: int | None = None) -> None:
    settings.save(conn, {TIMERS_KEY: timers.model_dump(mode="json")}, ts)


def save_defrost(conn: sqlite3.Connection, defrost: DefrostSettings, ts: int | None = None) -> None:
    settings.save(conn, {DEFROST_KEY: defrost.model_dump(mode="json")}, ts)


def save_compressor_check(
    conn: sqlite3.Connection, check: CompressorCheckSettings, ts: int | None = None
) -> None:
    settings.save(conn, {COMPRESSOR_CHECK_KEY: check.model_dump(mode="json")}, ts)


def save_humidity_offsets(
    conn: sqlite3.Connection, offsets: Mapping[str, float], ts: int | None = None
) -> None:
    for sensor in CLIMATE_SENSORS:
        if sensor in offsets:
            calibrations.save(conn, sensor, {"humidity_offset": offsets[sensor]}, ts)


def save_model(conn: sqlite3.Connection, key: str, model: BaseModel, ts: int | None = None) -> None:
    """Store settings under their own key (``monitoring``, ``switch``, ``buzzer``, ...)."""
    settings.save(conn, {key: model.model_dump(mode="json")}, ts)
