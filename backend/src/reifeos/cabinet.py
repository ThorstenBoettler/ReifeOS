# SPDX-License-Identifier: GPL-3.0-only
"""The running service as the display sees it, and what it may do (step 2.10).

:class:`Cabinet` puts the core, the climate control, the monitor and the database
together for the display (later also for the API of step 3.2):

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
"""

import asyncio
import logging
import sqlite3

from pydantic import ValidationError

from reifeos.control import describe
from reifeos.control import settings as control_settings
from reifeos.control.climate import absolute_humidity, absolute_humidity_exact
from reifeos.control.monitoring import Monitor
from reifeos.control.operation import is_running, start, stop
from reifeos.control.program import changed_values, phase_values
from reifeos.control.settings import ClimateSettings
from reifeos.control.strategy import ClimateStrategy
from reifeos.core import Core
from reifeos.db import Database, program_runs
from reifeos.db._common import JsonValue
from reifeos.hardware import DisplayValues

logger = logging.getLogger(__name__)

WATCH_INTERVAL_S = 10.0
"""How often the service looks for a start or stop by ``reifeos control``."""


def rounded(value: float) -> float:
    """To 0.01 as Pi-Ager rounds its means (``int(x * 100 + 0.5) / 100``)."""
    return int(value * 100 + 0.5) / 100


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
    ) -> None:
        self.core = core
        self.strategy = strategy
        self.monitor = monitor
        self.db = db
        self.external_sensor = external_sensor
        self.watch_interval_s = watch_interval_s
        self._stored_running = core.status.running
        """What the database said last; only a change there counts."""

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
        )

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

    async def save_setpoints(self, temperature: int, humidity: int, mode: int) -> bool:
        """Store and use new setpoints and mode; ``False`` if nothing was saved."""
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
            "Setpoints from the display: %.0f °C, %.0f %%, mode %d", temperature, humidity, mode
        )
        return True


def _changed(climate: ClimateSettings, change: dict[str, JsonValue]) -> ClimateSettings:
    values = climate.model_dump(mode="json")
    values.update(change)
    return ClimateSettings.model_validate(values)
