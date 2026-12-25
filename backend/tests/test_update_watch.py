# SPDX-License-Identifier: GPL-3.0-only
"""What the service knows about updates and reports as events (step 5.2)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from helpertest import installed
from reifeos.config import UpdateSettings
from reifeos.db import Database
from reifeos.update.layout import Layout
from reifeos.update.releases import Releases
from reifeos.update.status import Stage, UpdateStatus, write_status
from reifeos.update.watch import UpdateWatch
from test_update_changelog import CHANGELOG
from test_update_releases import LATEST, REPO, changelog_url, github, release

NOW = 1_798_000_000.0


class Events:
    def __init__(self) -> None:
        self.emitted: list[tuple[str, str, str, dict[str, Any] | None]] = []

    async def emit(
        self, kind: str, severity: Any, message: str = "", data: dict[str, Any] | None = None
    ) -> None:
        self.emitted.append((kind, severity, message, data))

    def kinds(self) -> list[str]:
        return [kind for kind, *_ in self.emitted]


def status(stage: Stage, started_at: int = int(NOW) - 100, **changes: Any) -> UpdateStatus:
    values: dict[str, Any] = {
        "from_version": "0.8.0",
        "to_version": "0.8.1",
        "stage": stage,
        "message": f"Update {stage.value}",
        "started_at": started_at,
        "updated_at": int(NOW) - 10,
    }
    values.update(changes)
    return UpdateStatus(**values)


def watch(
    db: Database,
    tmp_path: Path,
    events: Events,
    *,
    answer: Any = None,
    changelog: bytes | int = CHANGELOG.encode(),
    english: bytes | int = 404,
    version: str = "0.8.0",
    **kwargs: Any,
) -> UpdateWatch:
    layout = installed(tmp_path / "opt", version)
    kwargs.setdefault("clock", lambda: NOW)
    latest = answer or release()
    answers = {LATEST: latest}
    if isinstance(latest, dict):
        tag = latest["tag_name"][1:]
        answers[changelog_url(tag)] = changelog
        answers[changelog_url(tag, "CHANGELOG.en.md")] = english
    return UpdateWatch(
        db,
        events,
        UpdateSettings(),
        version=version,
        status_file=tmp_path / "status.json",
        releases=Releases(REPO, opener=github(**answers)),
        layout=layout,
        prefix=layout.version_dir(version),
        **kwargs,
    )


async def test_a_newer_release_is_an_event_once(db: Database, tmp_path: Path) -> None:
    events = Events()
    found = await watch(db, tmp_path, events).check()
    assert found is not None and found.version == "0.8.1"
    assert events.emitted == [
        (
            "update_available",
            "info",
            "ReifeOS 0.8.1 ist erschienen (läuft: 0.8.0).",
            {"version": "0.8.1"},
        )
    ]
    # after a restart of the service, too
    await watch(db, tmp_path / "again", events).check()
    assert events.kinds() == ["update_available"]


async def test_the_notes_have_everything_since_the_version_that_runs(
    db: Database, tmp_path: Path
) -> None:
    # Thorsten: 0.11.0 never got a release, the update to 0.11.1 did not mention it
    updates = watch(db, tmp_path, Events(), answer=release("0.11.1"), version="0.10.0")
    found = await updates.check()
    assert found is not None and updates.latest == found
    assert found.notes_since == "0.10.0"
    assert [line for line in found.notes.splitlines() if line.startswith("## ")] == [
        "## 0.11.1 (25.12.2026)",
        "## 0.11.0 (25.12.2026)",
        "## 0.10.1 (24.12.2026)",
    ]


async def test_the_notes_in_english(db: Database, tmp_path: Path) -> None:
    english = CHANGELOG.replace("### Geändert", "### Changed").replace("### Neu", "### New")
    updates = watch(
        db,
        tmp_path,
        Events(),
        answer=release("0.11.1"),
        english=english.encode(),
        version="0.10.1",
    )
    found = await updates.check()
    assert found is not None
    assert [line for line in found.notes_en.splitlines() if line.startswith("#")] == [
        "## 0.11.1 (25.12.2026)",
        "### Changed",
        "## 0.11.0 (25.12.2026)",
        "### New",
    ]
    assert "### Geändert" in found.notes


@pytest.mark.parametrize("english", [404, 403, b"# What's new\n"])
async def test_without_english_notes_the_german_ones_stay(
    db: Database, tmp_path: Path, english: bytes | int
) -> None:
    updates = watch(
        db, tmp_path, Events(), answer=release("0.11.1"), english=english, version="0.10.1"
    )
    found = await updates.check()
    assert found is not None
    assert (found.notes_en, found.notes_since) == ("", "0.10.1")
    assert found.notes.startswith("## 0.11.1") and updates.check_error == ""


@pytest.mark.parametrize("changelog", [404, 403, b"# Was ist neu\n"])
async def test_without_the_changelog_the_release_text_has_to_do(
    db: Database, tmp_path: Path, changelog: bytes | int
) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, changelog=changelog)
    found = await updates.check()
    assert found is not None
    assert (found.notes, found.notes_since) == ("## 0.8.1\n\n- Neu", None)
    # the update is offered all the same
    assert updates.check_error == ""
    assert events.kinds() == ["update_available"]


async def test_a_build_without_version_shows_the_release_text(db: Database, tmp_path: Path) -> None:
    updates = watch(db, tmp_path, Events())
    updates.version = "0+unknown"
    found = await updates.check()
    assert found is not None and found.notes_since is None


async def test_the_same_or_an_older_release_is_no_event(db: Database, tmp_path: Path) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, version="0.8.1")
    assert await updates.check() is not None
    assert updates.latest is not None and updates.check_error == ""
    assert updates.latest.notes_since is None
    assert events.emitted == []


async def test_a_release_without_update_file_is_no_event(db: Database, tmp_path: Path) -> None:
    events = Events()
    answer = release()
    answer["assets"] = []
    await watch(db, tmp_path, events, answer=answer).check()
    assert events.emitted == []


async def test_github_problems_are_kept_for_the_page(db: Database, tmp_path: Path) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, answer=500)
    assert await updates.check() is None
    assert updates.check_error == "GitHub antwortet mit Fehler 500"
    assert updates.checked_at == int(NOW)


@pytest.mark.parametrize(
    ("stage", "kind", "severity"),
    [
        (Stage.DONE, "update_finished", "info"),
        (Stage.FAILED, "update_failed", "warning"),
        (Stage.ROLLED_BACK, "update_rolled_back", "warning"),
    ],
)
async def test_how_an_update_ended_is_reported_once(
    db: Database, tmp_path: Path, stage: Stage, kind: str, severity: str
) -> None:
    write_status(tmp_path / "status.json", status(stage))
    events = Events()
    updates = watch(db, tmp_path, events, first_check_s=3600)
    task = asyncio.create_task(updates.run())
    await asyncio.sleep(0.05)
    task.cancel()
    assert events.emitted == [
        (kind, severity, f"Update {stage.value}", {"from": "0.8.0", "to": "0.8.1"})
    ]
    # the next start of the service does not report it again
    again = watch(db, tmp_path / "again", events, first_check_s=3600)
    again.status_file = updates.status_file
    task = asyncio.create_task(again.run())
    await asyncio.sleep(0.05)
    task.cancel()
    assert len(events.emitted) == 1


async def test_a_running_update_is_followed_until_it_ends(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    write_status(path, status(Stage.CHECK))
    events = Events()
    updates = watch(db, tmp_path, events, first_check_s=3600, poll_s=0.01)
    assert updates.running(await updates.last())
    task = asyncio.create_task(updates.run())
    await asyncio.sleep(0.05)
    assert events.emitted == []
    write_status(path, status(Stage.DONE))
    await asyncio.sleep(0.1)
    task.cancel()
    assert events.kinds() == ["update_finished"]


async def test_a_status_that_stopped_changing_is_no_longer_running(
    db: Database, tmp_path: Path
) -> None:
    updates = watch(db, Path(tmp_path), Events())
    assert not updates.running(status(Stage.INSTALL, updated_at=int(NOW) - 3 * 3600))
    assert not updates.running(None)
    assert not updates.running(status(Stage.FAILED))


async def test_a_started_update_is_followed_before_it_writes(db: Database, tmp_path: Path) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, first_check_s=3600, poll_s=0.01)
    task = asyncio.create_task(updates.run())
    await asyncio.sleep(0.02)
    updates.started(None)
    await asyncio.sleep(0.02)
    write_status(tmp_path / "status.json", status(Stage.FAILED, started_at=int(NOW)))
    await asyncio.sleep(0.1)
    task.cancel()
    assert events.kinds() == ["update_failed"]


async def test_until_a_started_update_writes_it_counts_as_running(
    db: Database, tmp_path: Path
) -> None:
    clock = [NOW]
    updates = watch(db, tmp_path, Events(), clock=lambda: clock[0])
    before = status(Stage.ROLLED_BACK)  # the last update, e.g. a test with a failure
    assert not updates.running(before)
    updates.started(before)
    assert updates.waiting(before)
    assert updates.running(before)
    # the new update writes, also when it ends at once
    new = status(Stage.FAILED, started_at=int(NOW))
    assert not updates.waiting(new)
    assert not updates.running(new)
    assert updates.running(status(Stage.DOWNLOAD, started_at=int(NOW)))
    # it never writes: after a minute, the status from before counts again
    clock[0] = NOW + 61
    assert not updates.waiting(before)
    assert not updates.running(before)


async def test_the_daily_look(db: Database, tmp_path: Path) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, first_check_s=0.0)
    task = asyncio.create_task(updates.run())
    await asyncio.sleep(0.05)
    task.cancel()
    assert events.kinds() == ["update_available"]


async def test_no_look_when_switched_off(db: Database, tmp_path: Path) -> None:
    events = Events()
    updates = watch(db, tmp_path, events, first_check_s=0.0)
    updates.settings = UpdateSettings(check=False)
    task = asyncio.create_task(updates.run())
    await asyncio.sleep(0.05)
    task.cancel()
    assert events.emitted == []
    assert updates.checked_at is None


async def test_why_no_update_is_possible(db: Database, tmp_path: Path) -> None:
    updates = watch(db, tmp_path, Events())
    assert updates.problem() == ""
    updates.prefix = Path("/usr")
    assert "nicht aus einer installierten Version" in updates.problem()
    layout = installed(tmp_path / "two", "0.8.0", "0.8.1")
    updates.layout, updates.prefix = layout, layout.version_dir("0.8.0")
    assert "zeigt nicht auf die laufende Version 0.8.0" in updates.problem()
    updates.layout = Layout(tmp_path / "none")
    assert updates.problem()


def test_status_file_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    write_status(path, status(Stage.SWITCH))
    data = json.loads(path.read_text("utf-8"))
    assert data["stage"] == "switch"
    assert path.stat().st_mode & 0o777 == 0o644  # the service reads it


def test_a_broken_status_file_is_no_status(tmp_path: Path) -> None:
    from reifeos.update.status import read_status

    path = tmp_path / "status.json"
    assert read_status(path) is None
    path.write_text('{"stage": "nonsense"}', encoding="utf-8")
    assert read_status(path) is None
