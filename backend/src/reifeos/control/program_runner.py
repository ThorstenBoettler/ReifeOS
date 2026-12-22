# SPDX-License-Identifier: GPL-3.0-only
"""Runs the aging program the user started, inside the service (step 2.6).

The user starts and stops a program in the database (``reifeos program``, later the
API); the runner looks for that every ``interval_s``, like Pi-Ager's aging table thread
looks at ``status_agingtable`` every second. It then

* applies the phase that is due (:func:`~reifeos.control.program.phase_settings`): the
  control switches with the new values from the next decision on, and the values are
  stored as the settings, as Pi-Ager writes them into its config. Only the seven values
  of a phase are written; other settings that were changed in the database but not yet
  taken over by a restart stay as they are stored;
* reports every start, phase change, end and stop as an event, with the values before
  and after, so a setpoint that a phase overwrote can always be traced;
* stores the current phase and the hours done in it whenever the hour changes, and
  exactly when the service stops (:meth:`ProgramRunner.save`). After a restart it
  continues there; the time the service was off does not count, as in Pi-Ager.

The values of the last phase stay after the end of the program and after a stop.

A program changed while it runs (step 4.5, the editor) goes on with its new phases, in
the same phase and with the time spent in it. If the values of the running phase
changed, the control takes them at once; later phases count from their start. A phase
made shorter than the time already spent in it ends right away.

The API (step 3.2) changes the settings while the service runs. Applying a phase reads
the control's settings, stores them and hands them back to the control; ``lock`` keeps a
change by the API out of that, so neither overwrites the other. After a start or stop
through the API, :meth:`ProgramRunner.wake` makes the runner look right away.
"""

import asyncio
import contextlib
import logging
import sqlite3
import time
from collections.abc import Callable

from reifeos.control import describe
from reifeos.control import settings as control_settings
from reifeos.control.program import (
    HOUR_S,
    ProgramTimer,
    changed_values,
    phase_settings,
    phase_values,
    same_values,
)
from reifeos.control.settings import ClimateSettings, SettingsError, TimerSettings
from reifeos.control.strategy import ClimateStrategy
from reifeos.core.events import EventLog
from reifeos.db import Database, program_runs
from reifeos.db._common import JsonValue
from reifeos.db.program_runs import ProgramRun

logger = logging.getLogger(__name__)


class ProgramRunner:
    def __init__(
        self,
        db: Database,
        strategy: ClimateStrategy,
        *,
        clock: Callable[[], float] = time.monotonic,
        interval_s: float = 10.0,
        hour_s: float = HOUR_S,
        events: EventLog | None = None,
        lock: asyncio.Lock | None = None,
    ) -> None:
        self.db = db
        self.strategy = strategy
        self.events = events or EventLog(db)
        self.lock = lock or asyncio.Lock()
        """Held while the settings of the control are read, stored and applied."""
        self._wake = asyncio.Event()
        self.interval_s = interval_s
        self.hour_s = hour_s
        self._clock = clock
        self.current: ProgramRun | None = None
        """The run that is going, as it was picked up."""
        self.timer: ProgramTimer | None = None
        self._stored_hour = 0

    async def run(self) -> None:
        """Check for the program every ``interval_s``, forever (a task of the core)."""
        while True:
            await self.step()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(self.interval_s):
                    await self._wake.wait()
            self._wake.clear()

    def position(self) -> tuple[int, int, float] | None:
        """Run id, phase (from 1) and seconds in it, as the runner counts now.

        ``None`` while it has picked up no run. Unlike the stored progress (saved every
        hour) this is exact, and in the cabinet's time (time-lapse with the simulator).
        """
        run, timer = self.current, self.timer
        if run is None or timer is None:
            return None
        return run.id, timer.phase + 1, timer.elapsed_s(self._clock())

    def wake(self) -> None:
        """Look for a started or stopped program now, not only after ``interval_s``."""
        self._wake.set()

    async def step(self) -> None:
        """Pick up a started or stopped program and apply the phase that is due."""
        run = await self.db.read(program_runs.running)
        now = self._clock()
        if self.current is not None and (run is None or run.id != self.current.id):
            await self._stopped(now)
        if self.current is None and run is not None:
            await self._begin(run, now)
        elif self.current is not None and run is not None and run.phases != self.current.phases:
            await self._follow(run, now)
        if self.current is not None:
            await self._advance(now)

    async def save(self) -> None:
        """Store exactly where the program is; call it when the service stops."""
        run, timer = self.current, self.timer
        if run is None or timer is None:
            return
        phase, elapsed = timer.phase + 1, timer.elapsed_s(self._clock())
        await self.db.write(lambda conn: program_runs.save_progress(conn, run.id, phase, elapsed))

    # --- start, phases, end -------------------------------------------------------------

    def _data(self, run: ProgramRun, phase: int | None = None) -> dict[str, JsonValue]:
        data: dict[str, JsonValue] = {
            "run": run.id,
            "program": run.program_name,
            "phases": len(run.phases),
        }
        if phase is not None:
            data["phase"] = phase + 1
            data["hours"] = run.phases[phase].duration_hours
        return data

    async def _begin(self, run: ProgramRun, now: float) -> None:
        hours = [phase.duration_hours or 0 for phase in run.phases]
        try:
            if run.phase is None:
                timer = ProgramTimer.start(hours, now, run.start_phase, run.start_hour, self.hour_s)
            else:
                phase = min(run.phase, len(hours)) - 1
                timer = ProgramTimer(hours, phase, run.phase_elapsed_s, now, self.hour_s)
        except ValueError as exc:
            await self._fail(run, f"die Phasen sind ungültig ({exc})")
            return
        if self.strategy.settings is None:
            await self._fail(run, "es gibt keine Regelungseinstellungen")
            return
        resumed = run.phase is not None
        self.current, self.timer = run, timer
        self._stored_hour = timer.hour(now)
        name, number, total = run.program_name, timer.phase + 1, len(run.phases)
        applied = await self._apply_phase(run, timer.phase, timer.elapsed_s(now))
        if applied is None:
            await self._stopped(now)
            return
        text, changes = applied
        data = self._data(run, timer.phase)
        data["hour"] = timer.hour(now)
        data["changes"] = changes
        if resumed:
            message = (
                f"Reifeprogramm „{name}“ läuft weiter: Phase {number} von {total}, "
                f"Stunde {timer.hour(now)} von {hours[timer.phase]}"
            )
            if changes:
                message += f". {text}"
            await self.events.emit("program_resumed", "info", message, data)
            return
        start = f"ab Stunde {timer.hour(now)} " if timer.hour(now) > 1 else ""
        message = (
            f"Reifeprogramm „{name}“ gestartet: Phase {number} von {total} {start}"
            f"({hours[timer.phase]} h). {text}"
        )
        await self.events.emit("program_started", "info", message, data)

    async def _follow(self, run: ProgramRun, now: float) -> None:
        """The program was changed while it runs: go on with its new phases."""
        before, timer = self.current, self.timer
        assert before is not None and timer is not None
        hours = [phase.duration_hours or 0 for phase in run.phases]
        index = min(timer.phase, len(hours) - 1)
        try:
            followed = ProgramTimer(hours, index, 0.0, now, self.hour_s)
        except ValueError as exc:
            logger.warning("New phases of %r not taken: %s", run.program_name, exc)
            return
        # the same start of the phase: a phase made shorter than its time so far ends now
        followed.phase_start = timer.phase_start
        self.current, self.timer = run, followed
        phase = run.phases[index]
        if index < len(before.phases) and same_values(before.phases[index], phase):
            return
        climate, timers = self.strategy.settings, self.strategy.timers
        if climate is None:
            return
        with contextlib.suppress(SettingsError):
            # already set, as when the values were saved with the settings (step 4.5)
            if phase_values(*phase_settings(phase, climate, timers)) == phase_values(
                climate, timers
            ):
                return
        elapsed = followed.restart_elapsed_s(now)
        applied = await self._apply_phase(run, index, elapsed)
        if applied is None:
            await self._stopped(now)
            return
        text, changes = applied
        message = (
            f"Reifeprogramm „{run.program_name}“ geändert, Phase {index + 1} von "
            f"{len(run.phases)} gilt sofort. {text}"
        )
        data = self._data(run, index)
        data["changes"] = changes
        await self.events.emit("program_changed", "info", message, data)

    async def _advance(self, now: float) -> None:
        run, timer = self.current, self.timer
        assert run is not None and timer is not None
        for change in timer.advance(now):
            if change.phase is None:
                await self._finished(run)
                return
            last = change.phase == timer.phase
            elapsed = timer.restart_elapsed_s(now) if last else 0.0
            applied = await self._apply_phase(run, change.phase, elapsed)
            if applied is None:
                await self._stopped(now)
                return
            text, changes = applied
            total, hours = len(run.phases), run.phases[change.phase].duration_hours
            message = (
                f"Reifeprogramm „{run.program_name}“: Phase {change.phase + 1} von {total} "
                f"({hours} h). {text}"
            )
            data = self._data(run, change.phase)
            data["changes"] = changes
            await self.events.emit("program_phase", "info", message, data)
            self._stored_hour = timer.hour(now)
        hour = timer.hour(now)
        if hour != self._stored_hour:
            self._stored_hour = hour
            phase, elapsed = timer.phase + 1, timer.restart_elapsed_s(now)
            await self.db.write(
                lambda conn: program_runs.save_progress(conn, run.id, phase, elapsed)
            )

    async def _apply_phase(
        self, run: ProgramRun, index: int, elapsed_s: float
    ) -> tuple[str, dict[str, JsonValue]] | None:
        """Apply phase ``index`` and store it; returns its text and the changed values.

        ``None`` if the run was stopped in the meantime: then nothing is applied.
        """
        async with self.lock:
            return await self._apply_phase_locked(run, index, elapsed_s)

    async def _apply_phase_locked(
        self, run: ProgramRun, index: int, elapsed_s: float
    ) -> tuple[str, dict[str, JsonValue]] | None:
        phase = run.phases[index]
        climate, timers = self.strategy.settings, self.strategy.timers
        assert climate is not None
        before = phase_values(climate, timers)
        try:
            new_climate, new_timers = phase_settings(phase, climate, timers)
        except SettingsError as exc:
            logger.warning("Phase %d of %r not applied: %s", index + 1, run.program_name, exc)
            going = await self.db.write(
                lambda conn: program_runs.save_progress(conn, run.id, index + 1, elapsed_s)
            )
            text = f"Ihre Werte lassen sich nicht übernehmen, es bleibt bei den alten: {exc}"
            return (text, {}) if going else None

        def store(conn: sqlite3.Connection) -> bool:
            if not program_runs.save_progress(conn, run.id, index + 1, elapsed_s):
                return False
            stored_climate, stored_timers = _stored(conn, new_climate, new_timers, timers)
            try:
                stored_climate, stored_timers = phase_settings(phase, stored_climate, stored_timers)
            except SettingsError:
                stored_climate, stored_timers = new_climate, new_timers
            control_settings.save_climate(conn, stored_climate)
            if stored_timers is not None:
                control_settings.save_timers(conn, stored_timers)
            return True

        if not await self.db.write(store):
            return None
        self.strategy.apply(
            new_climate, new_timers, self.strategy.defrost, self.strategy.compressor_check
        )
        after = phase_values(new_climate, new_timers)
        text = describe.changes_text(before, after)
        changes = changed_values(before, after)
        return (f"Neue Werte: {text}" if text else "Die Werte bleiben gleich."), changes

    async def _finished(self, run: ProgramRun) -> None:
        await self.db.write(lambda conn: program_runs.end(conn, run.id, "finished"))
        climate, timers = self.strategy.settings, self.strategy.timers
        values = describe.values_text(phase_values(climate, timers)) if climate else ""
        message = f"Reifeprogramm „{run.program_name}“ ist fertig. Es bleibt bei {values}."
        await self.events.emit("program_finished", "info", message, self._data(run))
        self.current = self.timer = None

    async def _stopped(self, now: float) -> None:
        run, timer = self.current, self.timer
        assert run is not None and timer is not None
        message = (
            f"Reifeprogramm „{run.program_name}“ angehalten in Phase {timer.phase + 1} von "
            f"{len(run.phases)}, Stunde {timer.hour(now)}. Die Werte der Phase bleiben."
        )
        data = self._data(run, timer.phase)
        data["hour"] = timer.hour(now)
        await self.events.emit("program_stopped", "info", message, data)
        self.current = self.timer = None

    async def _fail(self, run: ProgramRun, problem: str) -> None:
        await self.db.write(lambda conn: program_runs.end(conn, run.id, "failed"))
        message = f"Reifeprogramm „{run.program_name}“ kann nicht laufen: {problem}"
        await self.events.emit("program_failed", "warning", message, self._data(run))


def _stored(
    conn: sqlite3.Connection,
    climate: ClimateSettings,
    timers: TimerSettings | None,
    timers_before: TimerSettings | None,
) -> tuple[ClimateSettings, TimerSettings | None]:
    """The settings as stored, to put the phase on; the control's if there are none."""
    setup = control_settings.load(conn)
    if setup.climate is None:
        return climate, timers
    return setup.climate, setup.timers if setup.timers is not None else timers_before
