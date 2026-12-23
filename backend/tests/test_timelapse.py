# SPDX-License-Identifier: GPL-3.0-only
"""The recorder of the timelapses (0.5.0): when it takes pictures, with which light, how it
follows the aging program and what it does when something is wrong."""

import asyncio
import dataclasses
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from reifeos import timelapse
from reifeos.config import CoreSettings
from reifeos.core import Core
from reifeos.core.events import EventLog
from reifeos.db import Database, history, program_runs, programs, timelapses
from reifeos.db.programs import Phase
from reifeos.db.timelapses import Timelapse
from reifeos.hardware import CameraError, Relay
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from reifeos.timelapse import (
    MIN_FREE_BYTES,
    NoCameraError,
    NotFoundError,
    TimelapseError,
    TimelapseRecorder,
    TimelapseSettings,
    interval_text,
)

START = 1_800_000_000.0
HOUR = 3600.0

pytestmark = pytest.mark.usefixtures("berlin")


class Camera:
    """Notes for every picture whether the light was on."""

    def __init__(self, cabinet: SimulatedCabinet) -> None:
        self.cabinet = cabinet
        self.lit: list[bool] = []
        self.problem: str | None = None
        self.meanwhile: Callable[[], object] = lambda: None
        """Happens while the picture is taken."""
        self.hangs = False

    async def snapshot(self, *, fresh: bool = False) -> bytes:
        assert fresh  # not one that was begun in the dark
        self.lit.append(self.cabinet.relays[Relay.LIGHT])
        if self.hangs:
            await asyncio.sleep(1e6)
        result = self.meanwhile()
        if asyncio.iscoroutine(result):
            await result
        if self.problem is not None:
            raise CameraError(self.problem)
        return b"\xff\xd8 picture %d \xff\xd9" % len(self.lit)


class Rig:
    def __init__(self, db: Database, directory: Path) -> None:
        self.db = db
        self.now = START
        self.free = 10 * MIN_FREE_BYTES
        self.sim = SimulatedCabinet(meat_probe_count=0, scale_count=0)
        self.camera = Camera(self.sim)
        self.events = EventLog(db)
        hardware = build_simulated_hardware(self.sim, display=False, camera=False)
        self.core = Core(CoreSettings(), hardware, db, events=self.events)
        self.recorder = TimelapseRecorder(
            db,
            directory,
            self.core,
            self.events,
            self.camera,
            wall_clock=lambda: self.now,
            free_bytes=lambda: self.free,
            light_lead_s=0,
            retry_s=0,
        )

    async def configure(self, interval_min: int = 60, with_program: bool = False) -> None:
        await self.recorder.configure(
            TimelapseSettings(interval_min=interval_min, with_program=with_program)
        )

    async def at(self, hours: float) -> float:
        """Look at this time, until there is nothing more to do right away."""
        self.now = START + hours * HOUR
        while (wait := await self.recorder.step()) == 0:
            pass
        return wait

    def problem(self) -> str | None:
        return self.recorder.problem

    async def recording(self) -> Timelapse | None:
        return await self.db.read(timelapses.recording)

    async def pictures(self) -> list[float]:
        """When the pictures of the newest timelapse were taken, in hours from the start."""
        newest = (await self.db.read(timelapses.all_timelapses))[0]
        taken = await self.db.read(lambda conn: timelapses.pictures(conn, newest.id))
        assert [picture.number for picture in taken] == list(range(1, len(taken) + 1))
        for picture in taken:
            file = self.recorder.picture_path(newest.id, picture.number)
            assert file.stat().st_size == picture.bytes
        assert len(list(self.recorder.folder(newest.id).glob("*"))) == len(taken)
        return [(picture.taken_at - START) / HOUR for picture in taken]

    async def messages(self) -> list[str]:
        events = await self.db.read(lambda conn: history.events(conn, limit=100))
        return [e.message for e in reversed(events) if e.kind.startswith("timelapse_")]

    async def start_program(self, name: str = "Salami") -> int:
        def begin(conn: sqlite3.Connection) -> int:
            program_id = programs.create(conn, name, [Phase(24, temperature=15.0)])
            program = programs.get(conn, program_id)
            assert program is not None
            return program_runs.start(conn, program, elapsed_s=0)

        return await self.db.write(begin)


@pytest.fixture
def rig(db: Database, tmp_path: Path) -> Rig:
    return Rig(db, tmp_path / "timelapse")


# --- when -------------------------------------------------------------------------------------


async def test_a_picture_at_once_and_then_at_even_intervals(rig: Rig) -> None:
    await rig.configure(60)
    await rig.recorder.start("Coppa")
    wait = await rig.at(0)
    assert wait == 60  # looks again in between
    await rig.at(0.5)
    assert await rig.at(0.995) == pytest.approx(18)
    assert await rig.pictures() == [0]
    for hours in (1.02, 1.5, 2.0, 2.9, 3.01):  # a late one does not shift the others
        await rig.at(hours)
    assert await rig.pictures() == pytest.approx([0, 1.02, 2.0, 3.01], abs=0.001)
    assert rig.camera.lit == [True] * 4
    assert not rig.sim.relays[Relay.LIGHT]


async def test_after_a_restart_it_goes_on(rig: Rig, tmp_path: Path) -> None:
    await rig.recorder.start("Coppa")
    await rig.at(0)
    later = Rig(rig.db, tmp_path / "timelapse")
    await later.recorder.prepare()
    await later.at(0.5)
    assert await later.pictures() == [0]
    await later.at(7.25)  # the Pi was off: one picture now, not seven
    await later.at(8)
    assert await later.pictures() == [0, 7.25, 8]


async def test_a_new_interval_counts_at_once(rig: Rig) -> None:
    await rig.configure(24 * 60)
    await rig.recorder.start("Coppa")
    await rig.at(0)
    await rig.at(5)
    await rig.configure(30)
    for hours in (5.1, 5.4, 5.5):
        await rig.at(hours)
    assert await rig.pictures() == pytest.approx([0, 5.1, 5.5])


async def test_a_clock_that_was_wrong(rig: Rig) -> None:
    """The Pi has no clock of its own: after a power cut its time jumps."""
    await rig.recorder.start("Coppa")
    await rig.at(1000)
    await rig.at(2)  # the time is right again, long before the latest picture
    await rig.at(3)
    assert await rig.pictures() == [1000, 2, 3]
    recording = await rig.recording()
    assert recording is not None
    assert (recording.first_at, recording.last_at) == (START + 1000 * HOUR, START + 3 * HOUR)


# --- light ------------------------------------------------------------------------------------


async def test_the_light_was_on_before(rig: Rig) -> None:
    await rig.core.set_manual_light(True)
    await rig.recorder.start("Coppa")
    await rig.at(0)
    assert rig.camera.lit == [True]
    assert rig.sim.relays[Relay.LIGHT]
    changes = await rig.db.read(lambda conn: history.relay_changes(conn, 0, 2**40))
    assert [(change.state, change.reason) for change in changes] == [(True, "light_button")]


async def test_the_light_goes_off_even_if_the_webcam_hangs(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(timelapse, "PICTURE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(rig.recorder, "retry_s", 30)
    rig.camera.hangs = True
    await rig.recorder.start("Coppa")
    await rig.at(0)
    assert rig.camera.lit == [True]
    assert not rig.sim.relays[Relay.LIGHT]
    assert not rig.core.status.camera_light
    assert rig.problem() == "Die Webcam antwortet nicht."


async def test_everything_is_stored_when_the_light_goes_off(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page loads the timelapse again at that moment, and then not for a minute."""
    seen: list[tuple[int, str | None]] = []
    switch = rig.core.set_camera_light

    async def set_camera_light(on: bool) -> None:
        if not on:
            seen.append((len(await rig.pictures()), rig.problem()))
        await switch(on)

    monkeypatch.setattr(rig.core, "set_camera_light", set_camera_light)
    monkeypatch.setattr(rig.recorder, "retry_s", 30)
    await rig.recorder.start("Coppa")
    await rig.at(0)
    rig.camera.problem = "Belegt."
    await rig.at(1)
    monkeypatch.setattr(rig.recorder, "retry_s", 0)
    rig.recorder._retry_at = 0
    rig.camera.problem = None
    await rig.at(1.1)
    assert seen == [(1, None), (1, "Belegt."), (2, None)]


async def test_no_picture_in_the_dark_of_the_safe_state(rig: Rig) -> None:
    await rig.recorder.start("Coppa")
    rig.core.status.safe_state_reasons.add("climate_sensor_failed")
    await rig.at(0)
    assert rig.camera.lit == []
    assert rig.problem() == timelapse.SAFE_STATE
    rig.core.status.safe_state_reasons.clear()
    await rig.at(0.1)  # made up for as soon as it is over
    assert rig.problem() is None
    assert await rig.pictures() == [0.1]

    rig.camera.meanwhile = lambda: rig.core.status.safe_state_reasons.add("climate_sensor_failed")
    await rig.at(1)
    assert await rig.pictures() == [0.1]  # the light went off in the middle of it
    assert len(await rig.messages()) == 1  # the fault has an alarm of its own


# --- the aging program --------------------------------------------------------------------------


async def test_with_every_program(rig: Rig) -> None:
    await rig.configure(120, with_program=True)
    await rig.at(0)
    assert await rig.recording() is None
    run = await rig.start_program("Fenchelsalami")
    await rig.at(1)
    recording = await rig.recording()
    assert recording is not None
    assert (recording.name, recording.run_id) == ("Fenchelsalami", run)
    await rig.at(3)
    await rig.db.write(lambda conn: program_runs.end(conn, run, "finished"))
    await rig.at(4)
    assert await rig.recording() is None
    assert await rig.pictures() == [1, 3]
    assert await rig.messages() == [
        "Timelapse „Fenchelsalami“ gestartet, alle 2 Stunden ein Bild.",
        "Timelapse „Fenchelsalami“ mit dem Reifeprogramm beendet: 2 Bilder.",
    ]
    await rig.start_program("Coppa")
    await rig.at(5)
    recording = await rig.recording()
    assert recording is not None and recording.name == "Coppa"


async def test_not_before_the_service_runs_the_program(rig: Rig) -> None:
    """A program with impossible phases ends at once, it gets no timelapse."""
    await rig.configure(with_program=True)

    def begin(conn: sqlite3.Connection) -> None:
        program = programs.get(conn, programs.create(conn, "Salami", [Phase(24)]))
        assert program is not None
        program_runs.start(conn, program)

    await rig.db.write(begin)
    await rig.at(0)
    assert await rig.recording() is None


async def test_stopped_by_hand_it_stays_stopped_for_this_program(rig: Rig, tmp_path: Path) -> None:
    await rig.configure(with_program=True)
    run = await rig.start_program()
    await rig.at(0)
    recording = await rig.recording()
    assert recording is not None
    await rig.recorder.stop(recording.id)
    await rig.at(1)
    await rig.recorder.delete(recording.id)
    await rig.at(2)
    await Rig(rig.db, tmp_path / "timelapse").at(3)  # also after a restart
    assert await rig.recording() is None

    # switching it on again means this program too
    await rig.configure(with_program=True)
    await rig.at(4)
    assert await rig.recording() is None
    await rig.configure(with_program=False)
    await rig.configure(with_program=True)
    await rig.at(5)
    recording = await rig.recording()
    assert recording is not None and recording.run_id == run


async def test_by_hand_while_a_program_runs_it_belongs_to_it(rig: Rig) -> None:
    run = await rig.start_program()
    started = await rig.recorder.start()
    assert (started.name, started.run_id) == ("Salami", run)
    await rig.at(0)
    await rig.db.write(program_runs.stop)
    await rig.at(1)
    assert await rig.recording() is None


async def test_without_a_program_it_goes_on_until_stopped(rig: Rig) -> None:
    await rig.configure(with_program=True)
    started = await rig.recorder.start("  ")
    assert (started.name, started.run_id) == ("Reifung vom 15.01.2027", None)
    await rig.at(0)
    run = await rig.start_program()
    await rig.at(1)
    await rig.db.write(lambda conn: program_runs.end(conn, run, "finished"))
    await rig.at(2)
    recording = await rig.recording()
    assert recording is not None and recording.id == started.id
    assert await rig.pictures() == [0, 1, 2]


# --- start, stop, delete --------------------------------------------------------------------


async def test_one_at_a_time(rig: Rig) -> None:
    first = await rig.recorder.start("Coppa")
    with pytest.raises(TimelapseError, match="schon eine Timelapse"):
        await rig.recorder.start("Salami")
    await rig.at(0)
    with pytest.raises(TimelapseError, match="gerade aufgenommen"):
        await rig.recorder.delete(first.id)
    await rig.recorder.stop(first.id)
    with pytest.raises(TimelapseError, match="nicht mehr aufgenommen"):
        await rig.recorder.stop(first.id)
    second = await rig.recorder.start("Salami")
    assert second.id != first.id
    folder = rig.recorder.folder(first.id)
    assert folder.is_dir()
    await rig.recorder.delete(first.id)
    assert not folder.exists()
    with pytest.raises(NotFoundError, match=f"Nummer {first.id} gibt es nicht"):
        await rig.recorder.delete(first.id)
    assert [t.id for t in await rig.db.read(timelapses.all_timelapses)] == [second.id]


async def test_a_number_is_never_used_again(rig: Rig) -> None:
    """Browsers keep the pictures of a timelapse under its number for a year."""
    first = await rig.recorder.start("Coppa")
    await rig.at(0)
    await rig.recorder.stop(first.id)
    await rig.recorder.delete(first.id)
    assert (await rig.recorder.start("Salami")).id == first.id + 1


async def test_stopped_without_a_picture_nothing_stays(rig: Rig) -> None:
    started = await rig.recorder.start("Coppa")
    await rig.recorder.stop(started.id)
    assert await rig.db.read(timelapses.all_timelapses) == []
    assert (await rig.messages())[-1] == "Timelapse „Coppa“ beendet: kein Bild."


async def test_stopped_while_a_picture_is_taken(rig: Rig) -> None:
    started = await rig.recorder.start("Coppa")
    rig.camera.meanwhile = lambda: rig.recorder.stop(started.id)
    await rig.at(0)
    assert await rig.db.read(timelapses.all_timelapses) == []
    assert not rig.recorder.folder(started.id).exists()


async def test_without_a_webcam(db: Database, tmp_path: Path) -> None:
    rig = Rig(db, tmp_path / "timelapse")
    started = await rig.recorder.start("Coppa")
    await rig.at(0)
    rig.recorder.camera = None
    await rig.at(1)
    assert await rig.pictures() == [0]
    await rig.recorder.stop(started.id)  # what there is can still be seen and deleted
    with pytest.raises(NoCameraError, match="keine Webcam"):
        await rig.recorder.start("Salami")
    await rig.recorder.delete(started.id)


# --- what goes wrong --------------------------------------------------------------------------


async def test_a_webcam_without_pictures(rig: Rig) -> None:
    await rig.recorder.start("Coppa")
    await rig.at(0)
    rig.camera.problem = "Keine Webcam unter /dev/video0 (eingesteckt?)."
    rig.camera.lit.clear()
    await rig.at(1)
    assert rig.problem() == rig.camera.problem
    assert len(rig.camera.lit) == 3  # then it waits for the next hour
    await rig.at(1.5)
    assert len(rig.camera.lit) == 3
    await rig.at(2)
    assert len(rig.camera.lit) == 6
    failed = "Timelapse „Coppa“: kein neues Bild. Keine Webcam unter /dev/video0 (eingesteckt?)."
    assert (await rig.messages())[1:] == [failed]  # once, not every hour
    rig.camera.problem = None
    await rig.at(3)
    assert rig.problem() is None
    assert await rig.pictures() == [0, 3]
    rig.camera.problem = "Weg."
    await rig.at(4)
    assert (await rig.messages())[-1] == "Timelapse „Coppa“: kein neues Bild. Weg."
    assert not rig.sim.relays[Relay.LIGHT]


async def test_a_failure_is_tried_again_after_a_moment(rig: Rig) -> None:
    rig.recorder.retry_s = 30
    await rig.recorder.start("Coppa")
    rig.camera.problem = "Belegt."
    assert await rig.at(0) == 30
    assert 0 < await rig.at(0.001) <= 30  # woken too early
    assert len(rig.camera.lit) == 1
    assert await rig.messages() == ["Timelapse „Coppa“ gestartet, jede Stunde ein Bild."]


async def test_a_full_card(rig: Rig) -> None:
    await rig.recorder.start("Coppa")
    await rig.at(0)
    rig.free = 940_000_000
    await rig.at(1)
    await rig.at(2)
    assert rig.camera.lit == [True]
    assert "nur noch 0,9 GB frei" in (rig.problem() or "")
    assert len(await rig.messages()) == 2
    rig.free = 2 * MIN_FREE_BYTES
    await rig.at(2.5)
    assert rig.problem() is None
    assert await rig.pictures() == [0, 2.5]


async def test_a_card_that_cannot_be_written(rig: Rig) -> None:
    await rig.recorder.start("Coppa")
    rig.recorder.directory.write_text("no directory")
    await rig.at(0)
    assert rig.problem() is not None
    recording = await rig.recording()
    assert recording is not None and recording.pictures == 0


async def test_pictures_that_are_gone_after_a_restored_backup(rig: Rig) -> None:
    first = await rig.recorder.start("Coppa")
    await rig.at(0)
    await rig.recorder.stop(first.id)
    second = await rig.recorder.start("Salami")
    await rig.at(1)
    await rig.recorder.prepare()
    assert len(await rig.db.read(timelapses.all_timelapses)) == 2
    shutil.rmtree(rig.recorder.directory)
    await rig.recorder.prepare()
    left = await rig.db.read(timelapses.all_timelapses)
    assert left == [
        dataclasses.replace(second, pictures=0, bytes=0, first_at=None, last_at=None, last_number=0)
    ]
    await rig.at(2)
    assert await rig.pictures() == [2]


async def test_the_task_wakes_up_for_a_program(rig: Rig) -> None:
    await rig.configure(with_program=True)
    taken = asyncio.Event()
    rig.camera.meanwhile = taken.set
    task = asyncio.create_task(rig.recorder.run())
    try:
        await asyncio.sleep(0.05)
        run = await rig.start_program()
        await rig.events.emit("program_started", "info", "", {"run": run})
        async with asyncio.timeout(5):
            await taken.wait()
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_invalid_stored_settings_are_the_defaults(tmp_path: Path) -> None:
    async def check() -> None:
        async with Database(tmp_path / "test.sqlite3") as db:
            rig = Rig(db, tmp_path / "timelapse")
            await db.write(
                lambda conn: conn.execute(
                    "INSERT INTO settings (key, value, updated_at) "
                    """VALUES ('timelapse', '{"interval_min": 0}', 0)"""
                )
            )
            assert await rig.recorder.settings() == TimelapseSettings()

    asyncio.run(check())


@pytest.mark.parametrize(
    ("minutes", "text"),
    [
        (1, "jede Minute"),
        (15, "alle 15 Minuten"),
        (60, "jede Stunde"),
        (90, "alle 90 Minuten"),
        (1440, "alle 24 Stunden"),
    ],
)
def test_interval_text(minutes: int, text: str) -> None:
    assert interval_text(minutes) == text
