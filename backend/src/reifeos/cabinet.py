# SPDX-License-Identifier: GPL-3.0-only
"""The running service as the display sees it, and what it may do (step 2.10).

:class:`Cabinet` puts the core, the climate control, the monitor and the database
together for the display and the API:

* the values to show: the means of temperature and humidity (from the monitor, rounded
  like Pi-Ager's ``temperature_avg``), setpoints and mode, the external sensor, meat
  probes, scales and relays;
* the light button (:meth:`Core.set_manual_light`);
* start and stop of the control, stored in the database (:mod:`reifeos.control.operation`).
  ``reifeos control start|stop`` writes it there too; :meth:`Cabinet.watch` picks that
  up within ten seconds;
* new setpoints and mode: checked like every other setting, stored and used by the
  control from its next pass, with an event that names the old and new values. Not
  while an aging program runs, as in Pi-Ager.

For the API (step 3.2) it also

* changes any settings (:meth:`Cabinet.change_settings`): all keys of a change are
  checked and stored in one transaction, and only once they are stored do the control,
  the monitor, the switch and the buzzer use them. ``settings_lock`` (shared with the
  aging program, which writes its phases into the settings) keeps two changes from
  overwriting each other;
* changes calibrations: humidity offsets of the climate sensors, probe types and the
  scales, with tare and calibration on the running scale. They apply at once as well;
* stores the target weights of the scales (:mod:`reifeos.weight_goals`);
* wakes the aging program after a start or stop, so it is picked up right away.
"""

import asyncio
import logging
import sqlite3
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from reifeos import logsetup, probetest
from reifeos.control import describe, display_options, edit
from reifeos.control import settings as control_settings
from reifeos.control.alarms import Alarms
from reifeos.control.climate import absolute_humidity, absolute_humidity_exact
from reifeos.control.monitoring import Monitor
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    MonitoringSettings,
    NotificationSettings,
    SwitchSettings,
    SystemSettings,
)
from reifeos.control.operation import is_running, start, stop
from reifeos.control.program import changed_values, day_of, phase_values, with_values
from reifeos.control.program_runner import ProgramRunner
from reifeos.control.settings import (
    CLIMATE_SENSORS,
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    TimerSettings,
)
from reifeos.control.strategy import ClimateStrategy
from reifeos.core import Core
from reifeos.db import Database, calibrations, program_runs, programs
from reifeos.db._common import JsonValue
from reifeos.db.program_runs import ProgramRun
from reifeos.hardware import (
    DisplayOptions,
    DisplayProblem,
    DisplayProgram,
    DisplayValues,
    Scale,
)
from reifeos.hardware.hx711 import Hx711Scale, ScaleCalibration, ScaleCalibrationError
from reifeos.hardware.mcp3204 import Mcp3204CurrentSensor, Mcp3204MeatProbes, probe_setup
from reifeos.hardware.mithermometer import MiThermometer
from reifeos.notify.notifier import Notifier
from reifeos.weight_goals import KEEP_S, WeightGoal, WeightGoals

logger = logging.getLogger(__name__)

WATCH_INTERVAL_S = 10.0
"""How often the service looks for a start or stop by ``reifeos control``."""
TARE_VALID_S = 900.0
"""A scale is calibrated through the API only within this time after it was tared."""
SENSOR_NAMES = {"climate": "Klimasensor", "climate_external": "Außensensor"}


class CalibrationError(ValueError):
    """A calibration cannot be done; the message says why, in German."""


class NotPossibleError(CalibrationError):
    """Not with this hardware or not now (a scale that is not there, not tared)."""


@dataclass(frozen=True, slots=True)
class SettingsChange:
    changes: list[edit.Change]
    text: str
    """What changed, in words (empty if the values stay the same)."""


def rounded(value: float) -> float:
    """To 0.01 as Pi-Ager rounds its means (``int(x * 100 + 0.5) / 100``)."""
    return int(value * 100 + 0.5) / 100


def _decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


class Cabinet:
    def __init__(
        self,
        core: Core,
        strategy: ClimateStrategy,
        monitor: Monitor,
        db: Database,
        *,
        external_sensor: bool = False,
        watch_interval_s: float = WATCH_INTERVAL_S,
        program: ProgramRunner | None = None,
        alarms: Alarms | None = None,
        notifier: Notifier | None = None,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.core = core
        self.strategy = strategy
        self.monitor = monitor
        self.db = db
        self.external_sensor = external_sensor
        self.watch_interval_s = watch_interval_s
        self.program = program
        self.alarms = alarms
        self.notifier = notifier
        """Messages and MQTT (step 3.4); it needs the cabinet, so it may come later."""
        self.settings_lock = program.lock if program is not None else asyncio.Lock()
        """Held while settings are read, stored and handed to the control."""
        self.wall_clock = wall_clock
        self.goals = WeightGoals(db, wall_clock)
        """The target weights of the scales (0.19.0)."""
        self._stored_running = core.status.running
        """What the database said last; only a change there counts."""
        self._tared: dict[int, float] = {}
        """When each scale was tared through the API (wall clock)."""

    # --- values -------------------------------------------------------------------------

    def display_values(self) -> DisplayValues:
        status = self.core.status
        temperature = humidity = humidity_abs = None
        mean_temperature = self.monitor.temperature.value()
        mean_humidity = self.monitor.humidity.value()
        if status.climate is not None and mean_temperature is not None:
            assert mean_humidity is not None
            temperature = rounded(mean_temperature)
            humidity = rounded(mean_humidity)
            humidity_abs = rounded(absolute_humidity_exact(mean_temperature, mean_humidity))
        climate, external = self.strategy.settings, status.climate_external
        return DisplayValues(
            running=status.running,
            temperature=temperature,
            humidity=humidity,
            humidity_abs=humidity_abs,
            temperature_setpoint=climate.setpoint_temperature if climate else None,
            humidity_setpoint=climate.setpoint_humidity if climate else None,
            mode=int(climate.mode) if climate else None,
            external_sensor=self.external_sensor,
            temperature_external=external.temperature if external else None,
            humidity_external=external.humidity if external else None,
            humidity_abs_external=(
                absolute_humidity(external.temperature, external.humidity) if external else None
            ),
            meat=status.meat,
            weights=status.weights,
            relays=dict(status.relays),
            light=status.manual_light,
            program=self._display_program(),
            problem=self._display_problem(temperature),
        )

    def _display_program(self) -> DisplayProgram | None:
        runner = self.program
        position = runner.position() if runner is not None else None
        if runner is None or position is None or runner.current is None:
            return None
        _, phase, elapsed_s = position
        hours = [phase.duration_hours or 0 for phase in runner.current.phases]
        day, days = day_of(hours, phase, elapsed_s / runner.hour_s)
        return DisplayProgram(runner.current.program_name, day, days)

    def _display_problem(self, temperature: float | None) -> DisplayProblem | None:
        """The most urgent thing the person at the cabinet should know, in few words."""
        if self.core.status.safe_state:
            return DisplayProblem(
                "climate_sensor_failed",
                "Klimasensor antwortet nicht",
                "Alle Geräte sind aus, bis er wieder misst. Prüfe das Kabel.",
            )
        limits, parameters = self.monitor.limits, self.monitor.parameters.limits
        if self.core.status.running and (limits.high_reached or limits.low_reached):
            high = limits.high_reached
            now = "" if temperature is None else f"Im Mittel {_decimal(temperature)}\u00a0°C. "
            limit = _decimal(parameters.high if high else parameters.low)
            return DisplayProblem(
                "temperature_high" if high else "temperature_low",
                "Zu warm im Schrank" if high else "Zu kalt im Schrank",
                f"{now}Die Grenze liegt bei {limit}\u00a0°C.",
            )
        if self.monitor.power_failed:
            return DisplayProblem(
                "power_failed",
                "Stromausfall",
                "Der Pi läuft über die USV. Prüfe Stecker und Sicherung.",
            )
        return None

    async def display_options(self) -> DisplayOptions:
        return await self.db.read(display_options.load)

    async def save_display_options(self, options: DisplayOptions) -> None:
        await self.db.write(lambda conn: display_options.save(conn, options))

    # --- light, start and stop ----------------------------------------------------------

    async def set_light(self, on: bool) -> None:
        await self.core.set_manual_light(on)

    async def set_running(self, running: bool, source: str = "display") -> None:
        """Start or stop the control and store it; stopping also stops a program."""
        try:
            await self.db.write(start if running else stop)
        except Exception:  # the control matters more than the stored state
            logger.exception(
                "Could not store that the control was %s", "started" if running else "stopped"
            )
        self._stored_running = running
        await self.core.set_running(running, source)
        if not running:
            self.wake_program()  # stopping stopped the program as well

    async def watch(self) -> None:
        """Pick up a start or stop by ``reifeos control`` (a task of the core)."""
        while True:
            await asyncio.sleep(self.watch_interval_s)
            await self.check_stored_running()

    async def check_stored_running(self) -> None:
        stored = await self.db.read(is_running)
        if stored != self._stored_running:
            self._stored_running = stored
            await self.core.set_running(stored, "command")

    # --- setpoints ----------------------------------------------------------------------

    async def program_running(self) -> bool:
        return await self.db.read(program_runs.running) is not None

    async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
        """Store and use new setpoints and mode; ``False`` if nothing was saved."""
        async with self.settings_lock:
            return await self._save_setpoints(temperature, humidity, mode)

    async def _save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
        climate = self.strategy.settings
        if climate is None:
            logger.warning("No climate settings, the display cannot change the setpoints")
            return False
        change: dict[str, JsonValue] = {
            "setpoint_temperature": temperature,
            "setpoint_humidity": humidity,
            "mode": mode,
        }
        try:
            new = _changed(climate, change)
        except ValidationError as exc:
            logger.warning("Setpoints from the display not saved: %s", exc)
            return False

        def store(conn: sqlite3.Connection) -> bool:
            if program_runs.running(conn) is not None:
                return False
            stored = control_settings.load(conn).climate
            control_settings.save_climate(conn, _changed(stored, change) if stored else new)
            return True

        if not await self.db.write(store):
            return False
        timers = self.strategy.timers
        before = phase_values(climate, timers)
        self.strategy.apply(new, timers, self.strategy.defrost, self.strategy.compressor_check)
        after = phase_values(new, timers)
        text = describe.changes_text(before, after)
        message = (
            f"Am Display geändert: {text}" if text else "Am Display gespeichert, ohne Änderung."
        )
        data: dict[str, JsonValue] = {"source": "display", "changes": changed_values(before, after)}
        await self.core.events.emit("settings_changed", "info", message, data)
        logger.info(
            "Setpoints from the display: %g °C, %g %%, mode %d", temperature, humidity, mode
        )
        return True

    # --- settings (API) -----------------------------------------------------------------

    async def change_settings(
        self, changes: Mapping[str, JsonValue], source: str = "api", *, program_phase: bool = False
    ) -> SettingsChange:
        """Check, store and use changed settings: ``{key: object to merge in}``.

        Every key is stored in one transaction, or none: :class:`~reifeos.control.edit.
        EditError` says why not, an error of the database reaches the caller unchanged.
        The running service uses the settings only once they are stored.

        With ``program_phase`` the changed values of a phase (mode, setpoints, fan times)
        are also stored in the running phase of the aging program, in the same
        transaction, so that it keeps them, also after a restart (step 4.5).
        """

        def store(
            conn: sqlite3.Connection,
        ) -> tuple[dict[str, BaseModel | None], list[edit.Change], str]:
            setup = control_settings.load(conn)
            before = edit.effective(setup)
            changed = edit.update_many(conn, changes)
            saved = ""
            if program_phase:
                saved = self._store_in_phase(conn, setup, control_settings.load(conn))
            return before, changed, saved

        async with self.settings_lock:
            before, changed, saved = await self.db.write(store)
            self._use(changed)
        if saved:
            self.wake_program()
        after = {**before, **{change.key: change.after for change in changed}}
        text = edit.changes_text(before, after)
        where = "Im Browser" if source == "api" else "Mit reifeos settings"
        message = f"{where} geändert: {text}" if text else f"{where} gespeichert, ohne Änderung."
        if saved:
            message = f"{message.removesuffix('.')}. {saved}"
        data: dict[str, JsonValue] = {
            "source": source,
            "keys": [change.key for change in changed],
            "changes": edit.changed_paths(before, after),
        }
        await self.core.events.emit("settings_changed", "info", message, data)
        return SettingsChange(changed, text)

    def _store_in_phase(
        self,
        conn: sqlite3.Connection,
        before: control_settings.ControlSetup,
        after: control_settings.ControlSetup,
    ) -> str:
        """Put the changed phase values into the running phase; says what it did."""
        run = program_runs.running(conn)
        if run is None:
            raise edit.EditError(
                "Es läuft kein Reifeprogramm, in dessen Phase die Werte gespeichert werden "
                "könnten. Nichts wurde gespeichert."
            )
        if before.climate is None or after.climate is None:
            return ""
        old, new = (
            phase_values(before.climate, before.timers),
            phase_values(after.climate, after.timers),
        )
        values = {name: value for name, value in new.items() if old.get(name) != value}
        if not values:
            return ""
        temperature = values.get("setpoint_temperature")
        if isinstance(temperature, int | float) and temperature > programs.PHASE_TEMPERATURE_MAX:
            raise edit.EditError(
                f"In einer Phase gehen höchstens {programs.PHASE_TEMPERATURE_MAX} °C. "
                "Nichts wurde gespeichert."
            )
        number = self.program_phase(run)
        phases = list(run.phases)
        phases[number - 1] = with_values(phases[number - 1], values)
        program_runs.replace_phases(conn, run.id, phases)
        program = programs.get(conn, run.program_id) if run.program_id is not None else None
        if program is not None and number <= len(program.phases):
            own = list(program.phases)
            own[number - 1] = with_values(own[number - 1], values)
            programs.update(conn, program.id, program.name, own, program.description)
        return f"Auch in Phase {number} von „{run.program_name}“ gespeichert."

    def program_phase(self, run: ProgramRun) -> int:
        """The phase (from 1) that ``run`` is in: exact from the runner, else as stored."""
        position = self.program.position() if self.program is not None else None
        if position is not None and position[0] == run.id:
            return position[1]
        return min(run.phase if run.phase is not None else run.start_phase, len(run.phases))

    def _use(self, changed: list[edit.Change]) -> None:
        """Hand stored settings to the parts of the service that work with them."""
        new = {change.key: change.after for change in changed}
        strategy = self.strategy
        if new.keys() & {
            control_settings.CLIMATE_KEY,
            control_settings.TIMERS_KEY,
            control_settings.DEFROST_KEY,
            control_settings.COMPRESSOR_CHECK_KEY,
        }:
            climate = new.get(control_settings.CLIMATE_KEY, strategy.settings)
            timers = new.get(control_settings.TIMERS_KEY, strategy.timers)
            defrost = new.get(control_settings.DEFROST_KEY, strategy.defrost)
            check = new.get(control_settings.COMPRESSOR_CHECK_KEY, strategy.compressor_check)
            assert climate is None or isinstance(climate, ClimateSettings)
            assert timers is None or isinstance(timers, TimerSettings)
            assert defrost is None or isinstance(defrost, DefrostSettings)
            assert check is None or isinstance(check, CompressorCheckSettings)
            strategy.apply(climate, timers, defrost, check)
        monitoring = new.get(control_settings.MONITORING_KEY)
        if isinstance(monitoring, MonitoringSettings):
            self.monitor.reconfigure(monitoring.parameters())
        thermometer = self.core.hardware.climate_external
        times = new.get(control_settings.MITHERMOMETER_KEY)
        if isinstance(times, MiThermometerSettings) and isinstance(thermometer, MiThermometer):
            thermometer.warn_after_s = times.warn_after_s
        switch = new.get(control_settings.SWITCH_KEY)
        if isinstance(switch, SwitchSettings):
            self.core.outputs = switch.rule()
        buzzer = new.get(control_settings.BUZZER_KEY)
        if isinstance(buzzer, BuzzerSettings) and self.alarms is not None:
            self.alarms.patterns = buzzer.beep_patterns()
        notifications = new.get(control_settings.NOTIFICATIONS_KEY)
        if isinstance(notifications, NotificationSettings) and self.notifier is not None:
            self.notifier.routing = notifications
        system = new.get(control_settings.SYSTEM_KEY)
        if isinstance(system, SystemSettings):
            logsetup.use_language(system.language)
            if self.notifier is not None:
                self.notifier.language = system.language

    # --- aging program (API) ------------------------------------------------------------

    def wake_program(self) -> None:
        """A program was started or stopped: let the runner look right away."""
        if self.program is not None:
            self.program.wake()

    # --- calibrations (API) -------------------------------------------------------------

    async def set_humidity_offset(self, sensor: str, offset: float) -> None:
        """Percent RH added to the readings of ``climate`` or ``climate_external``."""
        if sensor not in CLIMATE_SENSORS:
            raise NotPossibleError(f"Einen Klimasensor „{sensor}“ gibt es nicht.")

        def store(conn: sqlite3.Connection) -> tuple[float, dict[str, float]]:
            previous = control_settings.load(conn).humidity_offsets.get(sensor, 0.0)
            stored = calibrations.get(conn, sensor) or {}
            calibrations.save(conn, sensor, {**stored, "humidity_offset": offset})
            return previous, control_settings.load(conn).humidity_offsets

        previous, offsets = await self.db.write(store)
        self.core.humidity_offsets = dict(offsets)
        name = SENSOR_NAMES[sensor]
        await self._calibrated(
            sensor,
            f"Feuchte des {name}s korrigiert um {_signed(offset)} % (vorher {_signed(previous)} %)",
            {"humidity_offset": offset, "previous": previous},
        )

    async def set_probe_type(self, channel: int, type_number: int | None) -> tuple[str, ...]:
        """Store the probe type of a channel (``None``: none) and read it from now on.

        Returns the problems the probes still have (a channel without type, ...).
        """
        try:
            value = probetest.calibration_for(
                channel, "0" if type_number is None else str(type_number)
            )
        except probetest.ProbeTypeError as exc:
            raise CalibrationError(str(exc)) from None
        device = f"meat_probe_{channel}"

        def store(conn: sqlite3.Connection) -> dict[str, dict[str, JsonValue]]:
            if value is None:
                calibrations.delete(conn, device)
            else:
                calibrations.save(conn, device, value)
            return calibrations.get_all(conn)

        stored = await self.db.write(store)
        hw = self.core.hardware
        meat = hw.meat_probes if isinstance(hw.meat_probes, Mcp3204MeatProbes) else None
        current = hw.current_sensor if isinstance(hw.current_sensor, Mcp3204CurrentSensor) else None
        setup = probe_setup(meat.channels if meat else 0, current is not None, stored)
        if meat is not None:
            meat.types = setup.meat
        if current is not None and setup.current is not None:
            current.probe = setup.current
        name = "kein Fühler" if value is None else str(value["name"])
        await self._calibrated(
            device, f"Fühler {channel}: {name}", {"type": type_number, "name": name}
        )
        return setup.problems

    def _scale(self, number: int) -> Scale:
        scales = self.core.hardware.scales
        if not 1 <= number <= len(scales):
            raise NotPossibleError(
                f"Waage {number} gibt es nicht"
                + (f", nur 1 bis {len(scales)}." if scales else ", es ist keine eingerichtet.")
            )
        return scales[number - 1]

    async def set_scale_calibration(self, number: int, calibration: ScaleCalibration) -> None:
        """Store reference value and zero point of a scale and use them at once."""
        if calibration.reference_unit == 0:
            raise CalibrationError("Der Referenzwert darf nicht 0 sein.")
        scale = self._scale(number)
        await self._store_scale(number, calibration)
        if isinstance(scale, Hx711Scale):
            await asyncio.to_thread(scale.recalibrate, calibration)
        await self._calibrated(
            f"scale_{number}",
            f"Waage {number} eingestellt: Referenzwert {_comma(calibration.reference_unit, 3)}, "
            f"Nullpunkt {_comma(calibration.offset, 3)} g",
            {"reference_unit": calibration.reference_unit, "offset": calibration.offset},
        )

    async def tare_scale(self, number: int) -> None:
        """Take what lies on the scale now as zero, and store it."""
        scale = self._scale(number)
        await scale.tare()
        self._tared[number] = self.wall_clock()
        data: dict[str, JsonValue] = {}
        if isinstance(scale, Hx711Scale):
            await self._store_scale(number, scale.calibration)
            data = {"offset": scale.offset}
        await self._calibrated(f"scale_{number}", f"Waage {number} tariert", data)

    async def calibrate_scale(self, number: int, weight: float) -> ScaleCalibration:
        """Step 2 of calibrating a scale: it was tared empty, now ``weight`` grams lie on it."""
        scale = self._scale(number)
        if not isinstance(scale, Hx711Scale):
            raise NotPossibleError(f"Waage {number} lässt sich hier nicht kalibrieren (Simulator).")
        tared = self._tared.get(number)
        if tared is None or self.wall_clock() - tared > TARE_VALID_S:
            raise NotPossibleError(
                f"Erst die leere Waage {number} tarieren, dann das Gewicht auflegen und "
                f"innerhalb von {TARE_VALID_S / 60:.0f} Minuten kalibrieren."
            )
        if weight <= 0:
            raise CalibrationError("Das Gewicht muss größer als 0 g sein.")
        try:
            new = await asyncio.to_thread(scale.calibrate_with_weight, weight)
        except ScaleCalibrationError as exc:
            raise CalibrationError(str(exc)) from None
        self._tared.pop(number, None)
        await self._store_scale(number, new)
        await self._calibrated(
            f"scale_{number}",
            f"Waage {number} mit {_comma(weight, 0)} g kalibriert: Referenzwert "
            f"{_comma(new.reference_unit, 3)}",
            {"weight": weight, "reference_unit": new.reference_unit, "offset": new.offset},
        )
        return new

    async def _store_scale(self, number: int, calibration: ScaleCalibration) -> None:
        device = f"scale_{number}"

        def store(conn: sqlite3.Connection) -> None:
            calibrations.save(conn, device, calibration.stored(calibrations.get(conn, device)))

        await self.db.write(store)

    # --- target weights (API) -----------------------------------------------------------

    async def set_weight_goal(self, number: int, goal: WeightGoal | None) -> None:
        """Store the target weight for what hangs on a scale, or remove it (``None``)."""
        self._scale(number)
        if not await self.goals.store(number, goal):
            return
        if goal is None:
            await self.core.events.emit(
                "weight_goal_changed",
                "info",
                f"Kein Zielgewicht mehr für Waage {number}",
                {"scale": number},
            )
            return
        percent = (goal.start_g - goal.target_g) / goal.start_g * 100
        await self.core.events.emit(
            "weight_goal_changed",
            "info",
            f"Zielgewicht für Waage {number}: {_comma(goal.target_g, 0)} g, "
            f"{_comma(percent, 1)} % weniger als {_comma(goal.start_g, 0)} g",
            {"scale": number, "start_g": goal.start_g, "target_g": goal.target_g},
        )

    async def watch_weight_goals(self) -> None:
        """Tell when a target weight is reached (a task of the core)."""
        while True:
            await asyncio.sleep(KEEP_S)
            await self.tell_reached_goals()

    async def tell_reached_goals(self) -> None:
        """One event per goal, whenever it happens and however often the service starts."""
        for number, goal, outlook in await self.goals.newly_reached(len(self.core.hardware.scales)):
            grams = goal.target_g if outlook.weight_g is None else outlook.weight_g
            percent = (goal.start_g - grams) / goal.start_g * 100
            await self.core.events.emit(
                "weight_goal_reached",
                "info",
                f"Das Stück an Waage {number} wiegt noch {_comma(grams, 0)} g, "
                f"{_comma(percent, 1)} % weniger als am Anfang. "
                f"Das Zielgewicht war {_comma(goal.target_g, 0)} g.",
                {
                    "scale": number,
                    "weight_g": round(grams, 1),
                    "start_g": goal.start_g,
                    "target_g": goal.target_g,
                    "reached_at": outlook.reached_at,
                },
            )
            await self.goals.told(number, goal)

    async def _calibrated(self, device: str, message: str, data: dict[str, JsonValue]) -> None:
        await self.core.events.emit(
            "calibration_changed", "info", message, {"device": device, **data}
        )


def _comma(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _signed(value: float) -> str:
    return f"{value:+.1f}".replace(".", ",")


def _changed(climate: ClimateSettings, change: dict[str, JsonValue]) -> ClimateSettings:
    values = climate.model_dump(mode="json")
    values.update(change)
    return ClimateSettings.model_validate(values)
