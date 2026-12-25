# SPDX-License-Identifier: GPL-3.0-only
"""Settings of the monitoring, the switch, the buzzer (step 2.7) and the messages (3.4).

Stored like the control settings in the settings table, under ``monitoring``
(:class:`MonitoringSettings`), ``mithermometer`` (:class:`MiThermometerSettings`),
``switch`` (:class:`SwitchSettings`), ``buzzer`` (:class:`BuzzerSettings`) and
``notifications`` (:class:`NotificationSettings`, without any access data: those are in a
file of their own, :mod:`reifeos.notify.credentials`). The defaults are those of a new
Pi-Ager 4.1.3; the Pi-Ager import brings the cabinet's own values
(:mod:`reifeos.control.settings`).
"""

from enum import StrEnum
from typing import Annotated, Final, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from reifeos.control.alarms import BeepPattern
from reifeos.control.monitoring import (
    HumidifierCheckParameters,
    LimitParameters,
    MonitoringParameters,
)
from reifeos.control.switch import SwitchAction, SwitchRule
from reifeos.notify.channels import MessageChannel
from reifeos.translate import CODE_PATTERN


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MonitoringSettings(_Model):
    """Limits of the cabinet temperature, the humidifier check and the UPS."""

    temperature_low: float = Field(default=0.0, ge=-30, le=60)
    """Event when the mean temperature falls to this (Pi-Ager ``internal_temperature_
    low_limit``)."""
    temperature_high: float = Field(default=35.0, ge=-30, le=60)
    temperature_hysteresis: float = Field(default=3.0, ge=0, le=30)
    """A limit counts again only after the mean temperature moved this far back."""
    temperature_average_min: int = Field(default=40, ge=1, le=1440)
    """The limits are checked against the mean of this many minutes."""
    humidity_average_min: int = Field(default=40, ge=1, le=1440)
    humidifier_check: bool = False
    """Report when the humidity stays too low although the mode humidifies."""
    humidifier_check_delay_min: int = Field(default=10, ge=0, le=1440)
    """How long the humidity may stay too low, and how often the event repeats."""
    humidifier_check_tolerance: float = Field(default=10.0, ge=0, le=100)
    """Too low means more than this many percent below the setpoint."""
    shutdown_on_battery_low: bool = False
    """Shut the Raspberry Pi down when the UPS reports a low battery."""

    @model_validator(mode="after")
    def _check_limits(self) -> Self:
        if self.temperature_low >= self.temperature_high:
            raise ValueError("temperature_low muss kleiner als temperature_high sein")
        return self

    def parameters(self) -> MonitoringParameters:
        return MonitoringParameters(
            limits=LimitParameters(
                low=self.temperature_low,
                high=self.temperature_high,
                hysteresis=self.temperature_hysteresis,
            ),
            temperature_average_min=self.temperature_average_min,
            humidity_average_min=self.humidity_average_min,
            humidifier=HumidifierCheckParameters(
                active=self.humidifier_check,
                delay_s=self.humidifier_check_delay_min * 60,
                tolerance=self.humidifier_check_tolerance,
            ),
            shutdown_on_battery_low=self.shutdown_on_battery_low,
        )


class MiThermometerSettings(_Model):
    """When the MiThermometer (the outside sensor over Bluetooth) counts as failed."""

    warn_after_min: int = Field(default=2, ge=1, le=1440)
    """Without a packet for this many minutes comes the event ``sensor_failed``; Pi-Ager
    has a fixed 2 minutes (``Mi_Timeout``). The control stops using the last values after
    2 minutes at the latest, whatever is set here."""

    @property
    def warn_after_s(self) -> float:
        return self.warn_after_min * 60.0


class SwitchSettings(_Model):
    """What the manual switch (usually a door contact) does with light and UV light."""

    light: SwitchAction = SwitchAction.NONE
    """``open``: the light is on while the switch is open, ``closed``: while it is closed."""
    uv: SwitchAction = SwitchAction.NONE
    """``open``: the UV light is off while the switch is open, ``closed``: while closed."""

    def rule(self) -> SwitchRule:
        return SwitchRule(light=self.light, uv=self.uv)


class BeepPatternSettings(_Model):
    """A beep sequence, as Pi-Ager's ``config_alarm``."""

    repeat: int = Field(default=3, ge=1, le=20)
    on_s: float = Field(default=0.5, ge=0.05, le=10)
    off_s: float = Field(default=0.5, ge=0, le=10)
    pause_s: float = Field(default=0.5, ge=0, le=10)
    """Extra silence after every beep (Pi-Ager ``sleep``)."""

    def pattern(self) -> BeepPattern:
        return BeepPattern(
            repeat=self.repeat, on_s=self.on_s, off_s=self.off_s, pause_s=self.pause_s
        )


class EventKind(StrEnum):
    """The events the buzzer can sound for and the messages can report (step 3.4)."""

    TEMPERATURE_LOW = "temperature_low"
    TEMPERATURE_HIGH = "temperature_high"
    HUMIDIFIER_FAILURE = "humidifier_failure"
    UPS_BATTERY_LOW = "ups_battery_low"
    UPS_BATTERY_OK = "ups_battery_ok"
    POWER_FAILED = "power_failed"
    POWER_RESTORED = "power_restored"
    SWITCH_CLOSED = "switch_closed"
    SWITCH_OPENED = "switch_opened"
    DEFROST_STARTED = "defrost_started"
    DEFROST_STOPPED = "defrost_stopped"
    COMPRESSOR_NOT_RUNNING = "compressor_not_running"
    COMPRESSOR_NOT_STOPPING = "compressor_not_stopping"
    SENSOR_FAILED = "sensor_failed"
    SAFE_STATE_ENTERED = "safe_state_entered"
    PROGRAM_PHASE = "program_phase"
    PROGRAM_FINISHED = "program_finished"
    SENSOR_RECOVERED = "sensor_recovered"
    SAFE_STATE_LEFT = "safe_state_left"
    PROGRAM_STARTED = "program_started"
    PROGRAM_STOPPED = "program_stopped"
    PROGRAM_FAILED = "program_failed"
    CONTROL_STARTED = "control_started"
    CONTROL_STOPPED = "control_stopped"
    TASK_CRASHED = "task_crashed"
    BACKUP_FINISHED = "backup_finished"
    BACKUP_FAILED = "backup_failed"
    TIMELAPSE_FAILED = "timelapse_failed"
    UPDATE_AVAILABLE = "update_available"
    UPDATE_FINISHED = "update_finished"
    UPDATE_FAILED = "update_failed"
    UPDATE_ROLLED_BACK = "update_rolled_back"
    WEIGHT_GOAL_REACHED = "weight_goal_reached"


DEFAULT_PATTERNS: Final = {
    "short": BeepPatternSettings(repeat=3, on_s=0.5, off_s=0.5, pause_s=0.5),
    "long": BeepPatternSettings(repeat=3, on_s=3.0, off_s=3.0, pause_s=2.0),
}


class BuzzerSettings(_Model):
    """Beep sequences and which events sound them (none in a new Pi-Ager)."""

    patterns: dict[str, BeepPatternSettings] = Field(default_factory=lambda: dict(DEFAULT_PATTERNS))
    events: dict[EventKind, str] = Field(default_factory=dict)
    """Event -> name of the beep sequence."""

    @model_validator(mode="after")
    def _check_patterns(self) -> Self:
        missing = sorted({name for name in self.events.values() if name not in self.patterns})
        if missing:
            known = ", ".join(sorted(self.patterns)) or "keine"
            raise ValueError(f"unbekannte Tonfolge {', '.join(missing)} (vorhanden: {known})")
        return self

    def beep_patterns(self) -> dict[str, BeepPattern]:
        """Event -> the beep sequence it sounds."""
        return {str(kind): self.patterns[name].pattern() for kind, name in self.events.items()}


class NotificationSettings(_Model):
    """Which events go to which channels (none in a new Pi-Ager); MQTT gets them all."""

    events: dict[EventKind, list[MessageChannel]] = Field(default_factory=dict)
    """Event -> the channels that report it; the channel needs its access data too."""

    @field_validator("events")
    @classmethod
    def _unique(
        cls, events: dict[EventKind, list[MessageChannel]]
    ) -> dict[EventKind, list[MessageChannel]]:
        return {
            kind: list(dict.fromkeys(channels)) for kind, channels in events.items() if channels
        }

    def channels_for(self, kind: str) -> list[MessageChannel]:
        try:
            return self.events.get(EventKind(kind), [])
        except ValueError:
            return []


class SystemSettings(_Model):
    """What holds for the whole service (since 0.18.0)."""

    language: Annotated[str, Field(pattern=CODE_PATTERN)] = "de"
    """What the service writes on its own: messages on every channel, and its log (that in
    English for an uploaded language). A page in the browser has a language of its own."""
