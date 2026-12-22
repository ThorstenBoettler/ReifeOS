# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/pi_ager_loop.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Monitoring of the cabinet: temperature limits, humidifier, UPS, power and switch.

Ported from Pi-Ager's main loop (``pi_ager_loop.py``):

* ``average_data``: the mean of the last readings, one every minute
  (:class:`MovingAverage`; Pi-Ager takes one every ``save_temperature_humidity_loops``
  passes, 12 of 5 s by default);
* ``check_internal_temperature_limits``: an event when the mean temperature reaches a
  limit, again only after it moved back by the hysteresis (:func:`check_limits`);
* ``check_monitoring_humidifier``: an event when the mean humidity stays more than the
  tolerance below the setpoint for the delay although the mode humidifies, repeated
  after every further delay (:func:`check_humidifier`);
* ``generate_ups_bat_events``: the UPS battery counts as low or ok after three equal
  readings in a row (:func:`check_battery`);
* ``generate_power_monitor_events``, ``generate_switch_event``: an event on every
  change (:func:`check_change`).

Pi-Ager starts with a battery and a power supply that are ok and an open switch, so a
closed switch or a failed power supply is reported at once. The functions keep their
state in a small object, like the other ported parts of the control.

Unlike Pi-Ager, :class:`Monitor` checks the inputs also when the climate sensor fails
(Pi-Ager does all of this only after a good reading), so a power failure is reported
in every case. While the control is stopped, the limits and the humidifier are not
checked, as in Pi-Ager, whose main loop does not run then; the inputs are. The means go
on (Pi-Ager does not even measure then), so they are current when the control starts.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, Protocol

from reifeos.core import CabinetStatus, ControlEvent
from reifeos.db.history import Severity

SAMPLE_INTERVAL_S: Final = 60.0
"""A reading for the means every minute (Pi-Ager: every 12 passes of 5 s)."""
BATTERY_READINGS: Final = 3
"""Equal readings in a row until the UPS battery counts as low or ok again."""


class MonitorEvent(StrEnum):
    TEMPERATURE_LOW = "temperature_low"
    TEMPERATURE_HIGH = "temperature_high"
    HUMIDIFIER_FAILURE = "humidifier_failure"
    UPS_BATTERY_LOW = "ups_battery_low"
    UPS_BATTERY_OK = "ups_battery_ok"
    POWER_FAILED = "power_failed"
    POWER_RESTORED = "power_restored"
    SWITCH_CLOSED = "switch_closed"
    SWITCH_OPENED = "switch_opened"


class MovingAverage:
    """The mean of the last ``length`` values (Pi-Ager ``average_data``)."""

    def __init__(self, length: int) -> None:
        self._values: deque[float] = deque(maxlen=length)

    def add(self, value: float) -> None:
        self._values.append(value)

    def value(self) -> float | None:
        """``None`` before the first value."""
        if not self._values:
            return None
        return sum(self._values) / len(self._values)

    def resize(self, length: int) -> None:
        """Average over ``length`` values from now on, keeping the newest ones."""
        if length != self._values.maxlen:
            self._values = deque(self._values, maxlen=length)


# --- temperature limits ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LimitParameters:
    low: float = 0.0
    high: float = 35.0
    hysteresis: float = 3.0


@dataclass(slots=True)
class LimitState:
    low_reached: bool = False
    high_reached: bool = False


def check_limits(p: LimitParameters, state: LimitState, temperature: float) -> list[MonitorEvent]:
    """Events for the limits the mean temperature has just reached, in Pi-Ager's order."""
    events = []
    if temperature <= p.low and not state.low_reached:
        state.low_reached = True
        events.append(MonitorEvent.TEMPERATURE_LOW)
    if temperature >= p.low + p.hysteresis:
        state.low_reached = False
    if temperature >= p.high and not state.high_reached:
        state.high_reached = True
        events.append(MonitorEvent.TEMPERATURE_HIGH)
    if temperature <= p.high - p.hysteresis:
        state.high_reached = False
    return events


# --- humidifier --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HumidifierCheckParameters:
    active: bool = False
    delay_s: float = 600.0
    tolerance: float = 10.0


@dataclass(slots=True)
class HumidifierCheckState:
    timer_running: bool = False
    timer_start: float = 0.0


def check_humidifier(
    p: HumidifierCheckParameters,
    state: HumidifierCheckState,
    humidity: float,
    setpoint: float,
    mode: int,
    now: float,
) -> bool:
    """Whether to report the humidifier now; mode 0 (cooling only) never humidifies."""
    if not p.active or mode == 0:
        state.timer_running = False
        return False
    if humidity >= setpoint - p.tolerance:  # setpoint reached, stop the timer
        state.timer_running = False
        return False
    if not state.timer_running:
        state.timer_start = now
        state.timer_running = True
        return False
    if now >= state.timer_start + p.delay_s:
        state.timer_start = now  # start again, the event repeats after the delay
        return True
    return False


# --- inputs ------------------------------------------------------------------------------


@dataclass(slots=True)
class BatteryState:
    ok: bool = True
    low_readings: int = 0
    ok_readings: int = 0


def check_battery(state: BatteryState, low: bool) -> MonitorEvent | None:
    """The event when the UPS battery has counted as low or ok for three readings."""
    if low:
        state.low_readings += 1
        state.ok_readings = 0
    else:
        state.ok_readings += 1
        state.low_readings = 0
    if state.ok and state.low_readings >= BATTERY_READINGS:
        state.ok = False
        return MonitorEvent.UPS_BATTERY_LOW
    if not state.ok and state.ok_readings >= BATTERY_READINGS:
        state.ok = True
        return MonitorEvent.UPS_BATTERY_OK
    return None


def check_change[E](
    previous: bool, active: bool, on_active: E, on_inactive: E
) -> tuple[bool, E | None]:
    """The new state and the event if it changed (power monitor and switch)."""
    if active == previous:
        return active, None
    return active, on_active if active else on_inactive


# --- the monitor the core runs -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MonitoringParameters:
    limits: LimitParameters = field(default_factory=LimitParameters)
    temperature_average_min: int = 40
    humidity_average_min: int = 40
    humidifier: HumidifierCheckParameters = field(default_factory=HumidifierCheckParameters)
    shutdown_on_battery_low: bool = False


class HumiditySetpoint(Protocol):
    """Where the monitor finds the current mode and humidity setpoint (the strategy)."""

    def humidity_setpoint(self) -> tuple[int, float] | None:
        """``(mode, setpoint)``, ``None`` without climate settings."""
        ...


def _decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


class Monitor:
    """Watches the cabinet after every measurement round and reports what it finds.

    ``climate`` tells the current mode and humidity setpoint, which an aging program may
    change at any time; ``clock`` is the cabinet's clock (monotonic or simulated).
    """

    def __init__(
        self,
        parameters: MonitoringParameters,
        climate: HumiditySetpoint,
        *,
        clock: Callable[[], float],
    ) -> None:
        self.parameters = parameters
        self._climate = climate
        self._clock = clock
        self.temperature = MovingAverage(parameters.temperature_average_min)
        self.humidity = MovingAverage(parameters.humidity_average_min)
        self.limits = LimitState()
        self.humidifier = HumidifierCheckState()
        self.battery = BatteryState()
        self.power_failed = False
        self.switch_closed = False
        self._next_sample: float | None = None

    def reconfigure(self, parameters: MonitoringParameters) -> None:
        """Use changed settings from the next check on (step 3.2); the means keep their
        values, limits and checks that are already reported stay reported."""
        self.parameters = parameters
        self.temperature.resize(parameters.temperature_average_min)
        self.humidity.resize(parameters.humidity_average_min)

    def check(self, status: CabinetStatus) -> list[ControlEvent]:
        now = self._clock()
        events: list[ControlEvent] = []
        due = self._next_sample is None or now >= self._next_sample
        if not status.running:
            self.humidifier = HumidifierCheckState()  # starts anew with the control
        if status.climate is not None and due:
            self._next_sample = now + SAMPLE_INTERVAL_S
            self.temperature.add(status.climate.temperature)
            self.humidity.add(status.climate.humidity)
            if status.running:
                events += self._check_limits()
        if status.inputs is not None:
            events += self._check_inputs(status.inputs.battery_low, status.inputs.power_failed)
            self.switch_closed, switch = check_change(
                self.switch_closed,
                status.inputs.switch_closed,
                MonitorEvent.SWITCH_CLOSED,
                MonitorEvent.SWITCH_OPENED,
            )
            if switch is MonitorEvent.SWITCH_CLOSED:
                events.append(_event(switch, "info", "Der Schalter ist geschlossen."))
            elif switch is MonitorEvent.SWITCH_OPENED:
                events.append(_event(switch, "info", "Der Schalter ist offen."))
        if status.climate is not None and status.running:
            events += self._check_humidifier(now)
        return events

    def _check_limits(self) -> list[ControlEvent]:
        mean = self.temperature.value()
        assert mean is not None
        mean = int(mean * 100 + 0.5) / 100  # as Pi-Ager's temperature_avg
        p = self.parameters.limits
        events = []
        minutes = self.parameters.temperature_average_min
        for event in check_limits(p, self.limits, mean):
            low = event is MonitorEvent.TEMPERATURE_LOW
            limit = p.low if low else p.high
            message = (
                f"Die Temperatur im Schrank hat die {'Untergrenze' if low else 'Obergrenze'} "
                f"von {_decimal(limit)} °C erreicht: {_decimal(mean, 2)} °C im Mittel der "
                f"letzten {minutes} min."
            )
            data = {"temperature": mean, "limit": limit, "hysteresis": p.hysteresis}
            events.append(_event(event, "alarm", message, data))
        return events

    def _check_inputs(self, battery_low: bool, power_failed: bool) -> list[ControlEvent]:
        events = []
        battery = check_battery(self.battery, battery_low)
        if battery is MonitorEvent.UPS_BATTERY_LOW:
            shutdown = self.parameters.shutdown_on_battery_low
            message = "Die USV meldet einen schwachen Akku."
            if shutdown:
                message += " Der Raspberry Pi fährt herunter."
            events.append(_event(battery, "alarm", message, {"shutdown": shutdown}))
        elif battery is MonitorEvent.UPS_BATTERY_OK:
            events.append(_event(battery, "info", "Der Akku der USV ist wieder in Ordnung."))
        self.power_failed, power = check_change(
            self.power_failed,
            power_failed,
            MonitorEvent.POWER_FAILED,
            MonitorEvent.POWER_RESTORED,
        )
        if power is MonitorEvent.POWER_FAILED:
            events.append(_event(power, "alarm", "Die Stromversorgung ist ausgefallen."))
        elif power is MonitorEvent.POWER_RESTORED:
            events.append(_event(power, "info", "Die Stromversorgung ist wieder da."))
        return events

    def _check_humidifier(self, now: float) -> list[ControlEvent]:
        mean, climate = self.humidity.value(), self._climate.humidity_setpoint()
        if mean is None or climate is None:
            return []
        mode, setpoint = climate
        p = self.parameters.humidifier
        if not check_humidifier(p, self.humidifier, mean, setpoint, mode, now):
            return []
        minutes = round(p.delay_s / 60)
        message = (
            f"Die Feuchte bleibt seit {minutes} min mehr als {_decimal(p.tolerance)} % unter "
            f"dem Sollwert von {_decimal(setpoint)} % ({_decimal(mean)} % im Mittel): "
            "vielleicht arbeitet der Befeuchter nicht."
        )
        data = {"humidity": round(mean, 2), "setpoint": setpoint, "tolerance": p.tolerance}
        return [_event(MonitorEvent.HUMIDIFIER_FAILURE, "warning", message, data)]


def _event(
    kind: MonitorEvent,
    severity: Severity,
    message: str,
    data: dict[str, float | bool] | None = None,
) -> ControlEvent:
    return ControlEvent(kind, severity, message, dict(data) if data is not None else None)
