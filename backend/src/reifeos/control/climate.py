# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien opt/pi-ager/pi_ager_loop.py (Betriebsarten, Temperatur- und Feuchteregelung,
# Einschaltverzögerung des Kompressors, Sperre beim Abtauen, Befeuchter-Sperre,
# Entfeuchter-Verzögerung, Vergleich der absoluten Feuchte innen und außen) und
# opt/pi-ager/pi_ager_helper.py (Interpolation der Offsets).
# Copyright (C) 2019 The Pi-Ager Project (Claus Fischer) und Pi-Ager-Autoren, siehe README.
"""Control of temperature and humidity, as in Pi-Ager's main loop.

:func:`control_step` is one pass of the control part of Pi-Ager's ``doMainLoop``. It
works on plain values: the effective :class:`ClimateParameters`, the latest readings,
the current relay states and the time. What Pi-Ager keeps in global variables between
two passes (the humidifier's two-point memory, the timers of the compressor delay, the
humidifier block and the dehumidifier delay, the result of the humidity comparison)
lives in :class:`ClimateState`. Thresholds, the order of the checks and every quirk are
Pi-Ager's, so the same inputs give the same switching decisions; the tests check that
against the original functions.

Operating modes (``modus``):

* 0 Kühlen: two-point control of the compressor; heater, humidifier, dehumidifier off.
* 1 Kühlen mit Befeuchtung: like 0, plus the humidifier.
* 2 Heizen mit Befeuchtung: two-point control of the heater, compressor off.
* 3 Automatik mit Befeuchtung: compressor and heater; if the external sensor is colder
  than the setpoint, the heater gets the narrow hysteresis instead of the compressor.
* 4 Automatik mit Be- und Entfeuchtung: like 3, and too humid air is removed by the
  exhaust fan, the dehumidifier or both (``dehumidifier_modus``). The dehumidifier can
  run on for a while after it is no longer needed. If the outside air is at least as
  humid (absolute humidity) as the inside air, the exhaust fan stays off.

Once the control has switched the compressor off, it stays off for ``delay_cooler``
seconds, however warm it gets; the pressure in the refrigerant circuit needs that time
to even out. In every mode except 0 the humidifier is blocked while the compressor runs
and for a few minutes (``delay_humidify``) after it stopped. The circulation fan runs
whenever the heater, the compressor or the humidifier runs; the timers of the fans,
light and UV light are in :mod:`reifeos.control.timers`.

While the cabinet defrosts (:mod:`reifeos.control.defrost`), the control does not touch
the compressor, the heater and the circulation fan: they keep the states the defrosting
gave them. Everything else, the compressor delay's timer included, carries on.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum

from reifeos.hardware import ClimateReading, Relay


class Mode(IntEnum):
    """Operating mode (Pi-Ager ``modus``)."""

    COOLING = 0
    """Kühlen"""
    COOLING_HUMIDIFYING = 1
    """Kühlen mit Befeuchtung"""
    HEATING_HUMIDIFYING = 2
    """Heizen mit Befeuchtung"""
    AUTOMATIC = 3
    """Automatik mit Befeuchtung"""
    AUTOMATIC_DEHUMIDIFYING = 4
    """Automatik mit Be- und Entfeuchtung"""


class Dehumidification(IntEnum):
    """How mode 4 lowers the humidity (Pi-Ager ``dehumidifier_modus``)."""

    EXHAUST = 1
    """nur Abluft"""
    EXHAUST_AND_DEHUMIDIFIER = 2
    """Abluft mit Unterstützung durch den Entfeuchter"""
    DEHUMIDIFIER = 3
    """nur Entfeuchter"""


@dataclass(frozen=True, slots=True)
class ClimateParameters:
    """Everything the control needs, offsets and delays already evaluated for the
    setpoint temperature (see :func:`interpolate`). Names follow Pi-Ager's config keys;
    the defaults are those of a new Pi-Ager 4.1.3."""

    mode: Mode = Mode.AUTOMATIC_DEHUMIDIFYING
    setpoint_temperature: float = 20.0
    setpoint_humidity: float = 80.0
    cooling_hysteresis: float = 1.6
    """Primary hysteresis in Kelvin, used for the compressor (and the heater in mode 2)."""
    heating_hysteresis: float = 5.0
    """Secondary hysteresis in Kelvin, used for the heater in modes 3 and 4."""
    cooling_hysteresis_offset: float = 0.5
    heating_hysteresis_offset: float = -0.5
    humidifier_hysteresis: float = 3.0
    humidifier_hysteresis_offset: float = 0.0
    dehumidifier_hysteresis: float = 2.0
    dehumidifier_hysteresis_offset: float = 0.0
    saturation_point: float = 93.0
    """Highest relative humidity the air can take in the cabinet; the humidifier always
    stops 1 % below it."""
    dehumidification: Dehumidification = Dehumidification.EXHAUST_AND_DEHUMIDIFIER
    """Pi-Ager ``dehumidifier_modus``."""
    humidifier_delay_min: int = 1
    """Minutes the humidifier stays blocked after the compressor stopped (Pi-Ager
    ``delay_humidify``)."""
    dehumidifier_delay_min: int = 0
    """Minutes the dehumidifier keeps running after it is no longer needed, mode 4 only
    (Pi-Ager ``dehumidifier_turn_off_delay``)."""
    humidity_check: bool = True
    """Compare the absolute humidity inside and outside before using the exhaust fan
    (Pi-Ager ``dewpoint_check``)."""
    humidity_check_hysteresis: float = 0.2
    """g/m³ the outside air must be drier than the inside air to release the exhaust fan
    again."""
    compressor_delay_s: int = 60
    """Seconds the compressor stays off after the control switched it off (Pi-Ager
    ``delay_cooler``); 0 switches it on again at once."""


@dataclass(slots=True)
class ClimateState:
    """What the control remembers between two passes (Pi-Ager's globals)."""

    humidifier: bool = False
    """Two-point memory of the humidifier (``status_humidifier``)."""
    dehumidifier: bool = False
    """Demand for the dehumidifier (``status_dehumidifier``)."""
    exhaust_fan: bool = False
    """Demand for the exhaust fan to lower the humidity (``status_exhaust_fan``)."""
    humidity_check: bool = False
    """Outside air too humid, exhaust fan blocked (``last_humidity_check_state``)."""
    compressor_delay_running: bool = False
    """The compressor was switched off and must not start yet (``cooler_delay_timer_running``)."""
    compressor_delay_start: float = 0.0
    last_cooling: bool = False
    humidifier_block_running: bool = False
    humidifier_block_start: float = 0.0
    last_dehumidifier: bool = False
    dehumidifier_delay_running: bool = False
    dehumidifier_delay_start: float = 0.0


# --- thresholds (pi_ager_loop.py: eval_switch_on_humidity and friends) ------------------


def humidifier_on_at(p: ClimateParameters) -> float:
    """At or below this humidity the humidifier switches on."""
    hum_temp = p.setpoint_humidity - p.humidifier_hysteresis / 2.0 + p.humidifier_hysteresis_offset
    return hum_temp if hum_temp > 0 else 0


def humidifier_off_at(p: ClimateParameters) -> float:
    """At or above this humidity the humidifier switches off."""
    hum_temp = p.setpoint_humidity + p.humidifier_hysteresis / 2.0 + p.humidifier_hysteresis_offset
    hum_max = p.saturation_point - 1
    return hum_max if hum_temp > hum_max else hum_temp


def dehumidifying_on_at(p: ClimateParameters) -> float:
    """At or above this humidity mode 4 starts to dehumidify."""
    hum_temp = (
        p.setpoint_humidity + p.dehumidifier_hysteresis / 2.0 + p.dehumidifier_hysteresis_offset
    )
    hum_max = p.saturation_point - 1
    return hum_max if hum_temp > hum_max else hum_temp


def dehumidifying_off_at(p: ClimateParameters) -> float:
    """At or below this humidity mode 4 stops dehumidifying."""
    hum_temp = (
        p.setpoint_humidity - p.dehumidifier_hysteresis / 2.0 + p.dehumidifier_hysteresis_offset
    )
    return hum_temp if hum_temp > 0 else 0


def absolute_humidity(temperature: float, humidity: float) -> float:
    """Absolute humidity in g/m³, rounded to 0.01 like Pi-Ager's sensors do."""
    return round(absolute_humidity_exact(temperature, humidity), 2)


def absolute_humidity_exact(temperature: float, humidity: float) -> float:
    """Absolute humidity in g/m³, not rounded (Pi-Ager ``calc_humidity_abs``)."""
    if humidity == 0:
        humidity = 1
    if temperature >= 0:
        a, b = 7.5, 237.3
    elif temperature > -4:
        a, b = 7.6, 240.7
    else:
        a, b = 9.5, 265.5
    r = 8314.3  # universal gas constant, J/(kmol*K)
    mw = 18.016  # molecular weight of water vapour, kg/kmol
    temperature_kelvin = temperature + 273.15
    sdd = 6.1078 * 10 ** ((a * temperature) / (b + temperature))
    dd = humidity / 100 * sdd
    return 10**5 * mw / r * dd / temperature_kelvin


def interpolate(
    table: Sequence[tuple[float, float, float]], setpoint_temperature: float
) -> tuple[float, float]:
    """Both values of a parameter table, linearly interpolated for the setpoint.

    Rows are ``(setpoint_temperature, first, second)`` sorted by temperature. Outside
    the table the first or last segment is extended (Pi-Ager does not clamp). A table
    with a single row gives its values for every setpoint; Pi-Ager always has six rows
    and would divide by zero with one.
    """
    if not table:
        raise ValueError("empty parameter table")
    if len(table) == 1:
        return table[0][1], table[0][2]
    i = -1
    for row in table:
        if setpoint_temperature < row[0]:
            break
        i += 1
    i = min(max(i, 0), len(table) - 2)
    row0, row1 = table[i], table[i + 1]
    d = (setpoint_temperature - row0[0]) / (row1[0] - row0[0])
    return row0[1] + d * (row1[1] - row0[1]), row0[2] + d * (row1[2] - row0[2])


# --- one pass of the loop -------------------------------------------------------------------


def control_step(
    p: ClimateParameters,
    state: ClimateState,
    climate: ClimateReading,
    external: ClimateReading | None,
    relays: Mapping[Relay, bool],
    now: float,
    *,
    defrosting: bool = False,
) -> dict[Relay, bool]:
    """Decide the climate relays for the current readings.

    ``relays`` are the current relay states (Pi-Ager reads them back from the GPIO
    pins), ``now`` is a time in seconds for the timers, e.g. :func:`time.monotonic`.
    While ``defrosting``, compressor, heater and circulation fan keep their state from
    ``relays``. Returns compressor, heater, humidifier, dehumidifier, circulation and
    exhaust fan.
    """
    # Pi-Ager rounds the readings before it compares them; the absolute humidity comes
    # from the unrounded values, as in its sensor classes
    temperature = round(climate.temperature, 2)
    humidity = round(climate.humidity, 2)
    external_temperature = round(external.temperature, 2) if external is not None else None
    out = _Outputs(p, state, now, defrosting, relays[Relay.COOLING], relays[Relay.HEATING])
    mode = p.mode

    if mode != Mode.AUTOMATIC_DEHUMIDIFYING:
        state.humidity_check = False
    if mode == Mode.COOLING:
        state.exhaust_fan = False
        state.dehumidifier = False
        state.humidifier = False
        out.heater(False)
        _simple_cooling(p, temperature, out)
    elif mode == Mode.COOLING_HUMIDIFYING:
        state.exhaust_fan = False
        state.dehumidifier = False
        out.heater(False)
        _simple_cooling(p, temperature, out)
        _simple_humidity_control(p, state, humidity)
    elif mode == Mode.HEATING_HUMIDIFYING:
        state.exhaust_fan = False
        state.dehumidifier = False
        out.compressor(False)
        _simple_heating(p, temperature, out)
        _simple_humidity_control(p, state, humidity)
    elif mode == Mode.AUTOMATIC:
        state.exhaust_fan = False
        state.dehumidifier = False
        _auto_temperature(p, temperature, external_temperature, out)
        _simple_humidity_control(p, state, humidity)
    else:
        _auto_temperature(p, temperature, external_temperature, out)
        _simple_humidity_control(p, state, humidity)
        _dehumidity_control(p, state, humidity)
    cooling, heating = out.cooling, out.heating

    blocked = _humidifier_block(p, state, cooling, now)  # every pass, it tracks the compressor
    if state.humidifier and blocked:
        state.humidifier = False
    if _dehumidifier_delay(p, state, now):
        state.dehumidifier = True

    humidifier = state.humidifier
    dehumidifier = state.dehumidifier and not state.humidifier
    circulation = heating or cooling or humidifier
    if defrosting:  # control_circulating_air does nothing while defrosting
        circulation = relays[Relay.CIRCULATION_FAN]

    internal_abs = absolute_humidity(climate.temperature, climate.humidity)
    external_abs = (
        absolute_humidity(external.temperature, external.humidity) if external is not None else None
    )
    check = _check_int_ext_humidity(p, state, internal_abs, external_abs)
    state.exhaust_fan = state.exhaust_fan and not check

    return {
        Relay.COOLING: cooling,
        Relay.HEATING: heating,
        Relay.HUMIDIFIER: humidifier,
        Relay.DEHUMIDIFIER: dehumidifier,
        Relay.CIRCULATION_FAN: circulation,
        Relay.EXHAUST_FAN: state.exhaust_fan,
    }


# --- temperature (simple_cooler_temperature_control and friends) ---------------------------


@dataclass(slots=True)
class _Outputs:
    """Compressor and heater during one pass.

    Pi-Ager's control functions switch the pins one call after the other and later
    calls read them back, so the order of the calls matters; these methods are those
    functions, the attributes are the pins.
    """

    p: ClimateParameters
    state: ClimateState
    now: float
    defrosting: bool
    cooling: bool
    heating: bool

    def heater(self, on: bool) -> None:
        """control_heater"""
        if not self.defrosting:
            self.heating = on

    def compressor(self, on: bool) -> None:
        """delay_cooling_compressor: switching off starts the delay, during which every
        request to switch on is ignored."""
        state, delay = self.state, self.p.compressor_delay_s
        if delay == 0:
            state.compressor_delay_running = False
            self._switch_compressor(on)
            return
        if self.cooling and not on and not state.compressor_delay_running:
            state.compressor_delay_start = self.now
            state.compressor_delay_running = True
            self._switch_compressor(False)
        if state.compressor_delay_running and self.now >= state.compressor_delay_start + delay:
            state.compressor_delay_running = False
        if not state.compressor_delay_running:
            self._switch_compressor(on)

    def _switch_compressor(self, on: bool) -> None:
        """control_cooling_compressor"""
        if not self.defrosting:
            self.cooling = on


def _simple_cooling(p: ClimateParameters, temperature: float, out: _Outputs) -> None:
    """Two-point control of the compressor with the primary hysteresis (modes 0 and 1)."""
    sp, offset = p.setpoint_temperature, p.cooling_hysteresis_offset
    switch_on, switch_off = p.cooling_hysteresis / 2, -p.cooling_hysteresis / 2
    if temperature >= sp + switch_on + offset:
        out.compressor(True)
    if temperature <= sp + switch_off + offset:
        out.compressor(False)


def _simple_heating(p: ClimateParameters, temperature: float, out: _Outputs) -> None:
    """Two-point control of the heater with the primary hysteresis (mode 2)."""
    sp, offset = p.setpoint_temperature, p.heating_hysteresis_offset
    switch_on, switch_off = p.cooling_hysteresis / 2, -p.cooling_hysteresis / 2
    if temperature <= sp - switch_on + offset:
        out.heater(True)
    if temperature >= sp - switch_off + offset:
        out.heater(False)


def _auto_temperature(
    p: ClimateParameters,
    temperature: float,
    external_temperature: float | None,
    out: _Outputs,
) -> None:
    """Compressor and heater together (modes 3 and 4).

    Without an external sensor, or if it is warmer than the setpoint, the cabinet is a
    fridge: the compressor gets the primary (narrow) hysteresis and the heater the
    secondary one. Otherwise the two are swapped.
    """
    sp = p.setpoint_temperature
    c_offset, h_offset = p.cooling_hysteresis_offset, p.heating_hysteresis_offset
    if external_temperature is None or external_temperature > sp:
        on_cooling, off_cooling = p.cooling_hysteresis / 2, -p.cooling_hysteresis / 2
        on_heater, off_heater = p.heating_hysteresis / 2, -p.heating_hysteresis / 2
    else:
        on_cooling, off_cooling = p.heating_hysteresis / 2, -p.heating_hysteresis / 2
        on_heater, off_heater = p.cooling_hysteresis / 2, -p.cooling_hysteresis / 2

    if temperature <= sp + off_cooling + c_offset or temperature <= sp + h_offset + off_heater:
        out.compressor(False)
    if temperature >= sp - off_heater + h_offset or temperature >= sp - off_cooling + c_offset:
        out.heater(False)
    if temperature >= sp + on_cooling + c_offset:
        out.compressor(True)
        if out.heating:
            out.heater(False)
    if temperature <= sp - on_heater + h_offset:
        out.heater(True)
        if out.cooling:
            out.compressor(False)


# --- humidity -----------------------------------------------------------------------------


def _simple_humidity_control(p: ClimateParameters, state: ClimateState, humidity: float) -> None:
    """Two-point control of the humidifier (modes 1 to 4)."""
    if humidity <= humidifier_on_at(p):
        state.humidifier = True
    if humidity >= humidifier_off_at(p):
        state.humidifier = False


def _dehumidity_control(p: ClimateParameters, state: ClimateState, humidity: float) -> None:
    """Exhaust fan and dehumidifier against too humid air (mode 4)."""
    exhaust = p.dehumidification in (
        Dehumidification.EXHAUST,
        Dehumidification.EXHAUST_AND_DEHUMIDIFIER,
    )
    if humidity >= dehumidifying_on_at(p):
        if exhaust:
            state.exhaust_fan = True
            state.dehumidifier = p.dehumidification == Dehumidification.EXHAUST_AND_DEHUMIDIFIER
        else:
            state.exhaust_fan = False
            state.dehumidifier = True
    if humidity <= dehumidifying_off_at(p):
        if exhaust:
            state.exhaust_fan = False
        state.dehumidifier = False


def _humidifier_block(p: ClimateParameters, state: ClimateState, cooling: bool, now: float) -> bool:
    """Whether the humidifier is blocked (generate_humidifier_block).

    The air at the evaporator is cold and wet; humidifying while the compressor runs or
    shortly after would only feed the ice. Called once per pass in every mode.
    """
    if p.mode == Mode.COOLING:
        state.humidifier_block_running = False
        state.last_cooling = cooling
        return False
    if cooling:
        state.last_cooling = True
        state.humidifier_block_running = False
        return True
    if state.last_cooling:  # the compressor just stopped
        state.last_cooling = False
        if p.humidifier_delay_min == 0:
            state.humidifier_block_running = False
            return False
        state.humidifier_block_start = now
        state.humidifier_block_running = True
        return True
    if state.humidifier_block_running:
        if now >= state.humidifier_block_start + p.humidifier_delay_min * 60:
            state.humidifier_block_running = False
            return False
        return True
    return False


def _dehumidifier_delay(p: ClimateParameters, state: ClimateState, now: float) -> bool:
    """Whether the dehumidifier has to keep running (generate_dehumidifier_delay)."""
    if p.mode != Mode.AUTOMATIC_DEHUMIDIFYING:
        state.last_dehumidifier = state.dehumidifier
        state.dehumidifier_delay_running = False
        return False
    if not state.dehumidifier_delay_running:
        just_stopped = not state.dehumidifier and state.last_dehumidifier
        state.last_dehumidifier = state.dehumidifier
        if not just_stopped or p.dehumidifier_delay_min == 0:
            return False
        state.dehumidifier_delay_start = now
        state.dehumidifier_delay_running = True
        return True
    state.last_dehumidifier = state.dehumidifier
    if now >= state.dehumidifier_delay_start + p.dehumidifier_delay_min * 60:
        state.dehumidifier_delay_running = False
        return False
    return True


def _check_int_ext_humidity(
    p: ClimateParameters, state: ClimateState, internal: float, external: float | None
) -> bool:
    """Whether the outside air is too humid for the exhaust fan (check_int_ext_humidity)."""
    if not p.humidity_check:
        state.humidity_check = False
        return False
    if external is not None:
        if external >= internal:
            state.humidity_check = True
        if external <= internal - p.humidity_check_hysteresis:
            state.humidity_check = False
    return state.humidity_check


__all__ = [
    "ClimateParameters",
    "ClimateState",
    "Dehumidification",
    "Mode",
    "absolute_humidity",
    "control_step",
    "dehumidifying_off_at",
    "dehumidifying_on_at",
    "humidifier_off_at",
    "humidifier_on_at",
    "interpolate",
]
