# SPDX-License-Identifier: GPL-3.0-only
"""Takes a picture of the cabinet every so often, for a timelapse of the curing (0.5.0).

A timelapse is recorded from its start until someone stops it. One that was started while
an aging program runs belongs to that run and ends with it; with the setting
``with_program`` the recorder starts one for every program by itself.

The pictures come at even intervals from the start (every hour, say), the first one at
once. For each the recorder turns the light on, waits a moment, takes and stores a fresh
picture and gives the light back: it stays on if the timer, the light button or the switch
want it on. The webcam delivers finished JPEG pictures, so the Pi has nothing to compute;
taking one happens in a thread, and the control goes on meanwhile.

Without light there is no picture: in the safe state the recorder waits. If the webcam
delivers none, it tries again up to :data:`ATTEMPTS` times and then waits for the next
interval; the first time that happens it is an event (``timelapse_failed``), which the
messages can report. The same goes for an SD card with less than :data:`MIN_FREE_BYTES`
left: the database and the backup need that space more.

The pictures are files, ``timelapse/<id>/<number>.jpg`` beside the database, and not part
of the data backup. The film is made by the browser (``frontend``, ``timelapse/video.ts``):
encoding video would keep the Pi busy for minutes.
"""

import asyncio
import contextlib
import logging
import os
import shutil
import sqlite3
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reifeos.core import Core
from reifeos.core.events import EventLog
from reifeos.db import Database, program_runs, settings, timelapses
from reifeos.db._common import JsonValue
from reifeos.db.history import Severity
from reifeos.db.program_runs import ProgramRun
from reifeos.db.timelapses import Picture, RecordingActiveError, Timelapse
from reifeos.hardware import Camera, CameraError, Relay

logger = logging.getLogger(__name__)

SETTINGS_KEY: Final = "timelapse"
SKIP_RUN_KEY: Final = "timelapse_skip_run"
"""The run whose timelapse was stopped by hand: it does not start again by itself."""
STARTED_KIND: Final = "timelapse_started"
STOPPED_KIND: Final = "timelapse_stopped"
FAILED_KIND: Final = "timelapse_failed"

NAME_MAX: Final = 80
INTERVAL_MIN_MAX: Final = 24 * 60
LIGHT_LEAD_S: Final = 2.0
"""From turning the light on to the webcam: a relay and a lamp need a moment. The webcam
then takes some seconds more to settle (:data:`reifeos.hardware.v4l2.SKIP_FRAMES`)."""
PICTURE_TIMEOUT_S: Final = 60.0
"""The webcam gets no longer than this for a picture, then the light goes off again."""
ATTEMPTS: Final = 3
RETRY_S: Final = 60.0
TICK_S: Final = 60.0
"""How often the recorder looks at least, for a program started with ``reifeos program``
or an SD card that has space again."""
MIN_FREE_BYTES: Final = 1_000_000_000

NO_CAMERA: Final = "Es ist keine Webcam eingerichtet."
ALREADY: Final = "Es wird schon eine Timelapse aufgenommen. Beende sie zuerst."
NOT_FOUND: Final = "Eine Timelapse mit der Nummer {id} gibt es nicht."
NOT_RECORDING: Final = "Diese Timelapse wird nicht mehr aufgenommen."
STILL_RECORDING: Final = "Diese Timelapse wird gerade aufgenommen. Beende sie zuerst."
SAFE_STATE: Final = (
    "Der Schrank ist wegen einer Störung im sicheren Zustand, das Licht bleibt aus. "
    "Das nächste Bild kommt danach."
)
CARD_FULL: Final = (
    "Auf der SD-Karte sind nur noch {free} GB frei, neue Bilder gibt es erst wieder ab 1 GB. "
    "Alte Timelapses löschen schafft Platz."
)


class TimelapseError(Exception):
    """It cannot be done now; the message says why, in German."""


class NoCameraError(TimelapseError):
    """There is no webcam."""


class NotFoundError(TimelapseError):
    """There is no such timelapse."""


class TimelapseSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    interval_min: int = Field(default=60, ge=1, le=INTERVAL_MIN_MAX)
    """Minutes from one picture to the next."""
    with_program: bool = False
    """Record every aging program by itself, from its start to its end."""


@dataclass(frozen=True, slots=True)
class _State:
    settings: TimelapseSettings
    recording: Timelapse | None
    run: ProgramRun | None
    skip_run: JsonValue


def load_settings(conn: sqlite3.Connection) -> TimelapseSettings:
    value = settings.get(conn, SETTINGS_KEY)
    if value is None:
        return TimelapseSettings()
    try:
        return TimelapseSettings.model_validate(value)
    except ValidationError as exc:
        logger.warning("Stored timelapse settings are invalid, the defaults apply: %s", exc)
        return TimelapseSettings()


def _state(conn: sqlite3.Connection) -> _State:
    return _State(
        load_settings(conn),
        timelapses.recording(conn),
        program_runs.running(conn),
        settings.get(conn, SKIP_RUN_KEY),
    )


def interval_text(minutes: int) -> str:
    """``jede Stunde``, ``alle 2 Stunden``, ``alle 90 Minuten``."""
    if minutes % 60:
        return "jede Minute" if minutes == 1 else f"alle {minutes} Minuten"
    hours = minutes // 60
    return "jede Stunde" if hours == 1 else f"alle {hours} Stunden"


class TimelapseRecorder:
    def __init__(
        self,
        db: Database,
        directory: Path,
        core: Core,
        events: EventLog,
        camera: Camera | None,
        *,
        wall_clock: Callable[[], float] = time.time,
        free_bytes: Callable[[], int] | None = None,
        light_lead_s: float = LIGHT_LEAD_S,
        retry_s: float = RETRY_S,
        tick_s: float = TICK_S,
    ) -> None:
        self.db = db
        self.directory = directory
        self.core = core
        self.events = events
        self.camera = camera
        self.wall_clock = wall_clock
        self.light_lead_s = light_lead_s
        self.retry_s = retry_s
        self.tick_s = tick_s
        self.problem: str | None = None
        """Why there is no new picture right now, in German."""
        self._free_bytes = free_bytes or self._disk_free
        self._lock = asyncio.Lock()
        """Held while a timelapse starts, ends or is deleted, not while a picture is taken."""
        self._wake = asyncio.Event()
        self._recording: int | None = None
        """The timelapse the counters below are about."""
        self._attempts = 0
        self._retry_at = 0.0
        self._given_up: int | None = None
        """The interval that stays without a picture."""
        self._reported = False
        events.add_listener(self._notice)

    # --- files --------------------------------------------------------------------------

    def folder(self, timelapse_id: int) -> Path:
        return self.directory / str(timelapse_id)

    def picture_path(self, timelapse_id: int, number: int) -> Path:
        return self.folder(timelapse_id) / f"{number:06d}.jpg"

    def _disk_free(self) -> int:
        return shutil.disk_usage(self.directory.parent).free

    async def free_bytes(self) -> int:
        """Free space on the SD card."""
        return await asyncio.to_thread(self._free_bytes)

    async def prepare(self) -> None:
        """Forget timelapses whose pictures are gone, after a restored data backup."""
        known = await self.db.read(timelapses.all_timelapses)
        gone = [t for t in known if t.pictures and not self.folder(t.id).is_dir()]
        if not gone:
            return

        def forget(conn: sqlite3.Connection) -> None:
            for timelapse in gone:
                if timelapse.recording:
                    timelapses.forget_pictures(conn, timelapse.id)
                else:
                    timelapses.delete(conn, timelapse.id)

        await self.db.write(forget)
        logger.warning(
            "The pictures of %d timelapse(s) are gone: %s", len(gone), [t.name for t in gone]
        )

    # --- what the API does --------------------------------------------------------------

    async def settings(self) -> TimelapseSettings:
        return await self.db.read(load_settings)

    async def configure(self, new: TimelapseSettings) -> None:
        def save(conn: sqlite3.Connection) -> None:
            if new.with_program and not load_settings(conn).with_program:
                settings.delete(conn, SKIP_RUN_KEY)  # also the program that runs now
            settings.save(conn, {SETTINGS_KEY: new.model_dump(mode="json")})

        await self.db.write(save)
        logger.info("Timelapse settings: %s", new)
        self.wake()

    async def start(self, name: str = "") -> Timelapse:
        """Begin a timelapse now; of the program that runs, if one does."""
        if self.camera is None:
            raise NoCameraError(NO_CAMERA)
        async with self._lock:
            run = await self.db.read(program_runs.running)
            started = await self._begin(name.strip(), run)
        self.wake()
        return started

    async def stop(self, timelapse_id: int) -> None:
        """End the recording; without a single picture nothing of it stays."""
        async with self._lock:
            timelapse = await self._get(timelapse_id)
            if not timelapse.recording:
                raise TimelapseError(NOT_RECORDING)
            await self._end(timelapse, "user")
        self.wake()

    async def delete(self, timelapse_id: int) -> None:
        """Delete a timelapse with all its pictures."""
        async with self._lock:
            timelapse = await self._get(timelapse_id)
            if timelapse.recording:
                raise TimelapseError(STILL_RECORDING)
            # the files first: if that fails, it is still in the list and can be tried again
            await asyncio.to_thread(_remove_folder, self.folder(timelapse_id))
            await self.db.write(lambda conn: timelapses.delete(conn, timelapse_id))
        logger.info("Timelapse %r deleted (%d pictures)", timelapse.name, timelapse.pictures)

    async def _get(self, timelapse_id: int) -> Timelapse:
        timelapse = await self.db.read(lambda conn: timelapses.get(conn, timelapse_id))
        if timelapse is None:
            raise NotFoundError(NOT_FOUND.format(id=timelapse_id))
        return timelapse

    # --- start and end ------------------------------------------------------------------

    async def _begin(self, name: str, run: ProgramRun | None) -> Timelapse:
        now = self.wall_clock()
        if not name:
            day = time.strftime("%d.%m.%Y", time.localtime(now))
            name = run.program_name if run is not None else f"Reifung vom {day}"

        def begin(conn: sqlite3.Connection) -> tuple[Timelapse, TimelapseSettings]:
            timelapse_id = timelapses.start(conn, name, run.id if run else None, int(now))
            settings.delete(conn, SKIP_RUN_KEY)
            started = timelapses.get(conn, timelapse_id)
            assert started is not None
            return started, load_settings(conn)

        try:
            started, config = await self.db.write(begin)
        except RecordingActiveError:
            raise TimelapseError(ALREADY) from None
        await self.events.emit(
            STARTED_KIND,
            "info",
            f"Timelapse „{name}“ gestartet, {interval_text(config.interval_min)} ein Bild.",
            {"timelapse": started.id, "interval_min": config.interval_min},
        )
        return started

    async def _end(self, timelapse: Timelapse, reason: Literal["user", "program"]) -> None:
        def end(conn: sqlite3.Connection) -> int:
            if reason == "user":
                run = program_runs.running(conn)
                if run is not None:
                    settings.save(conn, {SKIP_RUN_KEY: run.id})
            current = timelapses.get(conn, timelapse.id)
            pictures = 0 if current is None else current.pictures
            if pictures:
                timelapses.end(conn, timelapse.id, int(self.wall_clock()))
            else:
                timelapses.delete(conn, timelapse.id)
            return pictures

        pictures = await self.db.write(end)
        count = {0: "kein Bild", 1: "1 Bild"}.get(pictures, f"{pictures} Bilder")
        why = "" if reason == "user" else " mit dem Reifeprogramm"
        await self.events.emit(
            STOPPED_KIND,
            "info",
            f"Timelapse „{timelapse.name}“{why} beendet: {count}.",
            {"timelapse": timelapse.id, "pictures": pictures},
        )

    async def _follow_program(self) -> _State:
        """End the timelapse of a program that has ended, start the one of a new program."""
        async with self._lock:
            state = await self.db.read(_state)
            active, run = state.recording, state.run
            if (
                active is not None
                and active.run_id is not None
                and (run is None or run.id != active.run_id)
            ):
                await self._end(active, "program")
                active = None
            if (
                active is None
                and state.settings.with_program
                and run is not None
                and run.phase is not None  # the service has taken it on, it does run
                and run.id != state.skip_run
            ):
                active = await self._begin("", run)
            return _State(state.settings, active, run, state.skip_run)

    # --- the task -----------------------------------------------------------------------

    def wake(self) -> None:
        """Look now: a timelapse or a program was started or stopped."""
        self._wake.set()

    def _notice(
        self, kind: str, severity: Severity, message: str, data: Mapping[str, JsonValue] | None
    ) -> None:
        if kind.startswith("program_") or kind == "safe_state_left":
            self.wake()

    async def run(self) -> None:
        """Take the pictures, forever (a task of the core)."""
        while True:
            wait = await self.step()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(wait):
                    await self._wake.wait()
            self._wake.clear()

    def next_at(self, timelapse: Timelapse, config: TimelapseSettings, now: float) -> float:
        """When its next picture is due; ``now`` if it is due already."""
        interval = config.interval_min * 60

        def slot(ts: float) -> int:
            return int((ts - timelapse.started_at) // interval)

        current = slot(now)
        done = None if timelapse.last_at is None else slot(timelapse.last_at)
        given_up = self._given_up if timelapse.id == self._recording else None
        if current in (done, given_up):
            return timelapse.started_at + (current + 1) * interval
        return now

    async def step(self) -> float:
        """Take the picture that is due, if any; returns the seconds until the next look."""
        state = await self._follow_program()
        active, config = state.recording, state.settings
        if active is None or active.id != self._recording:
            self._recording = active.id if active is not None else None
            self._given_up = None
            self._fresh_start()
        if active is None or self.camera is None:
            return self.tick_s
        now = self.wall_clock()
        due_in = self.next_at(active, config, now) - now
        if due_in > 0:
            return min(due_in, self.tick_s)
        retry_in = self._retry_at - asyncio.get_running_loop().time()
        if self._attempts and retry_in > 0:
            return min(retry_in, self.tick_s)
        if self.core.status.safe_state:
            self.problem = SAFE_STATE
            return self.tick_s
        free = await self.free_bytes()
        if free < MIN_FREE_BYTES:
            await self._report(active, CARD_FULL.format(free=f"{free / 1e9:.1f}".replace(".", ",")))
            return self.tick_s
        try:
            picture = await self._take_picture(self.camera)
            if picture is None:
                self.problem = SAFE_STATE
                return self.tick_s
            await self._store(active, picture, int(now))
            self._fresh_start()
            return 0.0  # with this picture stored, see when the next one is due
        except (CameraError, OSError) as exc:
            await self._failed(active, config, now, str(exc))
            return min(self.retry_s, self.tick_s)
        finally:
            # Last of all: when the light goes off, the page loads the timelapse again, so
            # the picture has to be there by then, or the reason why there is none.
            await self.core.set_camera_light(False)

    async def _take_picture(self, camera: Camera) -> bytes | None:
        """A picture with the light on, which the caller gives back; ``None`` if a fault
        turned it off meanwhile."""
        core = self.core
        lit = core.status.relays[Relay.LIGHT]
        try:
            await core.set_camera_light(True)
            async with asyncio.timeout(PICTURE_TIMEOUT_S):
                if not lit:
                    await asyncio.sleep(self.light_lead_s)
                picture = await camera.snapshot(fresh=True)
            return None if core.status.safe_state else picture
        except TimeoutError:
            raise CameraError("Die Webcam antwortet nicht.") from None

    async def _store(self, timelapse: Timelapse, picture: bytes, taken_at: int) -> None:
        number = timelapse.last_number + 1
        path = self.picture_path(timelapse.id, number)
        await asyncio.to_thread(_write, path, picture)
        entry = Picture(number, taken_at, len(picture))
        if not await self.db.write(lambda conn: timelapses.add_picture(conn, timelapse.id, entry)):
            await asyncio.to_thread(_discard, path)  # stopped while it was taken

    # --- what goes wrong ----------------------------------------------------------------

    def _fresh_start(self) -> None:
        self.problem = None
        self._attempts = 0
        self._reported = False

    async def _failed(
        self, timelapse: Timelapse, config: TimelapseSettings, now: float, reason: str
    ) -> None:
        self._attempts += 1
        self._retry_at = asyncio.get_running_loop().time() + self.retry_s
        logger.warning("No picture for timelapse %r: %s", timelapse.name, reason)
        self.problem = reason
        if self._attempts % ATTEMPTS == 0:
            self._given_up = int((now - timelapse.started_at) // (config.interval_min * 60))
            await self._report(timelapse, reason)

    async def _report(self, timelapse: Timelapse, reason: str) -> None:
        """An event, but only one until there is a picture again."""
        self.problem = reason
        if self._reported:
            return
        self._reported = True
        await self.events.emit(
            FAILED_KIND,
            "warning",
            f"Timelapse „{timelapse.name}“: kein neues Bild. {reason}",
            {"timelapse": timelapse.id},
        )


def _write(path: Path, data: bytes) -> None:
    """Complete or not at all, also if the power goes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with part.open("wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    part.replace(path)


def _discard(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()
        path.parent.rmdir()  # only if it was the first


def _remove_folder(folder: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        shutil.rmtree(folder)
