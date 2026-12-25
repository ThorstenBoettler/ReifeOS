# SPDX-License-Identifier: GPL-3.0-only
"""The update itself (step 5.2), on a made-up Pi: install.sh, systemd and the service."""

import json
import shutil
import threading
from collections.abc import Sequence
from pathlib import Path

import pytest

from helpertest import installed
from reifeos.config import ApiSettings, HardwareSettings, Settings, UpdateSettings
from reifeos.helper.base import Completed
from reifeos.update.job import UpdateJob, UpdateRequest, system_files
from reifeos.update.layout import Layout
from reifeos.update.releases import Releases
from reifeos.update.status import Stage, read_status
from reifeos.update.system import SERVICE, AlreadyRunningError
from test_update_bundle import make_bundle
from test_update_releases import FakeGitHub

OLD_UNIT = "[Service]\nExecStart=/opt/reifeos/current/bin/reifeos run\n"


class FakePi:
    """What the update runs, answered like on a Pi: the scripts only touch the folders."""

    def __init__(self, layout: Layout, etc: Path, database: Path, status_file: Path) -> None:
        self.layout = layout
        self.etc = etc
        self.database = database
        self.status_file = status_file
        self.calls: list[tuple[list[str], str | None]] = []
        self.stages: list[str] = []
        self.time = 1_798_000_000.0
        self.active = True
        self.running = layout.current_version()
        self.restarts = 0
        self.crashing: set[str] = set()
        """Versions that systemd keeps restarting."""
        self.mute: set[str] = set()
        """Versions whose API never answers."""
        self.failing: dict[str, Completed] = {}
        """Answers for steps that go wrong: prepare, config, backup, migrate, activate."""

    def commands(self) -> list[str]:
        return [" ".join(Path(args[0]).name if i == 0 else a for i, a in enumerate(args[:3]))
                for args, _ in self.calls]  # fmt: skip

    def ran(self, word: str) -> list[tuple[list[str], str | None]]:
        return [(args, user) for args, user in self.calls if word in args]

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 120.0,
        user: str | None = None,
        capture: bool = True,
    ) -> Completed:
        command = list(args)
        self.calls.append((command, user))
        status = read_status(self.status_file)
        if status is not None and (not self.stages or self.stages[-1] != status.stage.value):
            self.stages.append(status.stage.value)
        if command[0] == "bash":
            return self._install_sh(command)
        if command[0].endswith("/bin/reifeos"):
            return self._reifeos(Path(command[0]).parents[1].name, command[1:])
        if command[0] == "systemctl":
            return self._systemctl(command[1:])
        raise AssertionError(f"unexpected command {command}")

    def _install_sh(self, command: list[str]) -> Completed:
        wheel = Path(command[3]).name
        version = wheel.removeprefix("reifeos-").split("-")[0]
        if "--prepare" in command:
            if "prepare" in self.failing:
                (self.layout.version_dir(version) / "lib").mkdir(parents=True)  # half done
                return self.failing["prepare"]
            program = self.layout.version_dir(version) / "bin" / "reifeos"
            program.parent.mkdir(parents=True)
            program.write_text("#!/bin/sh\n", encoding="utf-8")
            assert Path(command[4]).name == "requirements.txt"
            return Completed(0, "", "")
        assert "--activate" in command
        if "activate" in self.failing:
            return self.failing["activate"]
        units = self.etc / "systemd" / "system"
        (units / "reifeos.service").write_text(f"new unit {version}\n", encoding="utf-8")
        (units / "reifeos-extra.service").write_text("added\n", encoding="utf-8")
        self.layout.switch(version)
        return Completed(0, "", "")

    def _reifeos(self, version: str, args: list[str]) -> Completed:
        if args == ["--version"]:
            return Completed(0, f"reifeos {version}\n", "")
        assert args[:2] == ["--config", str(self.etc / "reifeos" / "reifeos.toml")]
        step = args[2] if args[2] != "database" else args[3]
        if step == "restore":
            step = "restore"
        if step in self.failing:
            return self.failing[step]
        if step == "backup":
            assert not self.active, "the database is saved with the service stopped"
            Path(args[4]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.database, args[4])
        elif step == "migrate":
            self.database.write_text(f"migrated by {version}\n", encoding="utf-8")
        elif step == "restore":
            shutil.copy(args[4], self.database)
        return Completed(0, "", "")

    def _systemctl(self, args: list[str]) -> Completed:
        if args[:2] == ["stop", SERVICE]:
            self.active = False
        elif args[:2] == ["start", SERVICE]:
            self.active = True
            self.running = self.layout.current_version()
        elif args[:2] == ["show", SERVICE]:
            if self.active and self.running in self.crashing:
                self.restarts += 1
            state = "active" if self.active else "inactive"
            return Completed(0, f"NRestarts={self.restarts}\nActiveState={state}\n", "")
        return Completed(0, "", "")

    def http_ok(self, url: str) -> bool:
        assert url == "http://127.0.0.1:8080/api/auth"
        return self.active and self.running not in self.mute

    def sleep(self, seconds: float) -> None:
        self.time += seconds

    def now(self) -> float:
        return self.time


class Setup:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.layout = installed(tmp_path / "opt", "0.7.9", "0.8.0")
        self.etc = tmp_path / "etc"
        for name, text in (
            ("systemd/system/reifeos.service", OLD_UNIT),
            ("systemd/system/reifeos-helper.service", "helper\n"),
            ("reifeos/reifeos.toml", "old config\n"),
            ("systemd/journald.conf.d/90-reifeos.conf", "journal\n"),
        ):
            (self.etc / name).parent.mkdir(parents=True, exist_ok=True)
            (self.etc / name).write_text(text, encoding="utf-8")
        self.data = tmp_path / "data"
        self.data.mkdir()
        self.database = self.data / "reifeos.sqlite3"
        self.database.write_text("old data\n", encoding="utf-8")
        (self.data / "update").mkdir()
        (self.data / "update" / "before-0.8.0.sqlite3").write_text("older\n", encoding="utf-8")
        self.state = tmp_path / "state"
        self.pi = FakePi(self.layout, self.etc, self.database, self.state / "status.json")
        self.bundle = make_bundle(tmp_path / "bundle", "0.8.1")

    def job(self, releases: Releases | None = None, version: str = "0.8.0") -> UpdateJob:
        return UpdateJob(
            Settings(data_dir=self.data, api=ApiSettings(), update=UpdateSettings()),
            self.etc / "reifeos" / "reifeos.toml",
            system=self.pi,
            layout=self.layout,
            releases=releases,
            state_dir=self.state,
            etc=self.etc,
            own_prefix=self.layout.version_dir(version),
            version=version,
        )

    def run(self, **request: object) -> Stage:
        status = self.job().run(UpdateRequest(file=self.bundle, **request))  # type: ignore[arg-type]
        assert read_status(self.state / "status.json") == status
        return status.stage

    def unit(self) -> str:
        return (self.etc / "systemd" / "system" / "reifeos.service").read_text("utf-8")


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def test_no_update_in_the_demo_mode(setup: Setup) -> None:
    """It would save the data of the demo and leave out the real ones."""
    job = setup.job()
    job.settings = Settings(data_dir=setup.data, hardware=HardwareSettings(demo=True))
    status = job.run(UpdateRequest(file=setup.bundle))
    assert status.stage is Stage.FAILED
    assert "der Demo-Modus ist an" in status.message
    assert setup.pi.calls == [] and setup.layout.current_version() == "0.8.0"


def test_the_new_version_is_installed_beside_and_switched_to(setup: Setup) -> None:
    assert setup.run() is Stage.DONE

    pi = setup.pi
    assert setup.layout.current_version() == "0.8.1"
    assert setup.layout.installed() == ["0.8.0", "0.8.1"]  # the one before stays
    assert pi.running == "0.8.1" and pi.active
    assert pi.stages == ["install", "test", "switch", "check"]  # as each command ran
    assert pi.commands()[:4] == [
        "bash " + str(setup.state / "work/bundle/reifeos-0.8.1/deploy/install.sh") + " --prepare",
        "reifeos --version",
        "reifeos --config " + str(setup.etc / "reifeos/reifeos.toml"),
        "systemctl stop reifeos.service",
    ]
    # the old program saves, the new one migrates, both as the user of the service
    [(backup, user)] = pi.ran("backup")
    assert backup[0] == str(setup.layout.version_dir("0.8.0") / "bin" / "reifeos")
    assert user == "reifeos"
    [(migrate, user)] = pi.ran("migrate")
    assert migrate[0] == str(setup.layout.version_dir("0.8.1") / "bin" / "reifeos")
    assert user == "reifeos"
    assert setup.database.read_text("utf-8") == "migrated by 0.8.1\n"
    # one backup stays: the database as it was before this update
    saved = setup.data / "update" / "before-0.8.1.sqlite3"
    assert saved.read_text("utf-8") == "old data\n"
    assert sorted(path.name for path in (setup.data / "update").iterdir()) == [saved.name]
    assert not (setup.state / "work").exists()
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert status.message == "ReifeOS 0.8.1 läuft (vorher 0.8.0)."
    assert (status.from_version, status.to_version) == ("0.8.0", "0.8.1")


def test_the_environment_before_0_8_goes_after_the_first_update(setup: Setup) -> None:
    (setup.tmp / "opt" / "venv" / "bin").mkdir(parents=True)
    assert setup.run() is Stage.DONE
    assert (setup.tmp / "opt" / "venv").readlink() == Path("current")


def test_a_failed_install_leaves_the_running_version_alone(setup: Setup) -> None:
    setup.pi.failing["prepare"] = Completed(1, "", "")
    assert setup.run() is Stage.FAILED

    assert not setup.pi.ran("stop")
    assert setup.layout.current_version() == "0.8.0"
    assert "0.8.1" not in setup.layout.installed()  # the half-done one is gone
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert status.message.endswith("ReifeOS 0.8.0 läuft weiter.")
    assert "Exit-Code 1" in status.message


def test_a_configuration_the_new_version_refuses_stops_before_the_switch(setup: Setup) -> None:
    setup.pi.failing["config"] = Completed(2, "", "unknown key [foo]")
    assert setup.run() is Stage.FAILED
    assert not setup.pi.ran("stop")
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "lehnt die Konfiguration ab: unknown key [foo]" in status.message


def assert_back_on_the_old_version(setup: Setup) -> None:
    pi = setup.pi
    assert setup.layout.current_version() == "0.8.0"
    assert pi.running == "0.8.0" and pi.active
    assert setup.database.read_text("utf-8") == "old data\n"
    assert setup.unit() == OLD_UNIT
    assert not (setup.etc / "systemd" / "system" / "reifeos-extra.service").exists()
    assert "0.8.1" not in setup.layout.installed()
    assert pi.ran("daemon-reload")
    assert pi.ran("reifeos-helper.service")  # a helper with the new code must not stay


def test_a_crashing_new_version_brings_back_the_old_one_with_its_database(
    setup: Setup,
) -> None:
    setup.pi.crashing.add("0.8.1")
    assert setup.run() is Stage.ROLLED_BACK

    assert_back_on_the_old_version(setup)
    assert ["systemctl", "disable", "--now", "reifeos-extra.service"] in [
        args for args, _ in setup.pi.calls
    ]
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert status.message == (
        "Update auf 0.8.1 fehlgeschlagen: ReifeOS 0.8.1 ist abgestürzt und wurde neu "
        "gestartet. ReifeOS 0.8.0 läuft mit der Datenbank von vorher."
    )


def test_a_new_version_whose_api_never_answers_is_taken_back(setup: Setup) -> None:
    setup.pi.mute.add("0.8.1")
    assert setup.run() is Stage.ROLLED_BACK
    assert_back_on_the_old_version(setup)
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "antwortet nach 90 s nicht" in status.message


def test_a_failed_migration_puts_the_database_back(setup: Setup) -> None:
    original = setup.pi._reifeos

    def half_migrated(version: str, args: list[str]) -> Completed:
        if "migrate" in args:
            setup.database.write_text("half migrated\n", encoding="utf-8")
            return Completed(1, "", "Migration 0009_x failed: no such column")
        return original(version, args)

    setup.pi._reifeos = half_migrated  # type: ignore[method-assign]
    assert setup.run() is Stage.ROLLED_BACK
    assert setup.database.read_text("utf-8") == "old data\n"
    assert setup.layout.current_version() == "0.8.0"
    assert not setup.pi.ran("--activate")
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "Aktualisieren der Datenbank hat nicht geklappt: Migration 0009_x" in status.message


def test_without_a_backup_the_database_stays_as_it_is(setup: Setup) -> None:
    setup.pi.failing["backup"] = Completed(1, "", "disk full")
    assert setup.run() is Stage.ROLLED_BACK
    assert not setup.pi.ran("restore")
    assert not setup.pi.ran("migrate")
    assert setup.database.read_text("utf-8") == "old data\n"
    assert setup.pi.running == "0.8.0" and setup.pi.active


def test_simulated_failure_to_try_the_way_back(setup: Setup) -> None:
    assert setup.run(simulate_failure=True) is Stage.ROLLED_BACK
    assert_back_on_the_old_version(setup)
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "(--simulate-failure)" in status.message


def test_when_the_way_back_fails_too_it_says_so(setup: Setup) -> None:
    setup.pi.crashing |= {"0.8.1", "0.8.0"}
    assert setup.run() is Stage.FAILED
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "der Weg zurück auf 0.8.0 hat nicht ganz geklappt" in status.message
    assert "journalctl -u reifeos-update" in status.message


def test_an_older_or_equal_version_is_refused(setup: Setup) -> None:
    setup.bundle = make_bundle(setup.tmp / "same", "0.8.0")
    assert setup.run() is Stage.FAILED
    assert setup.pi.calls == []
    assert setup.layout.installed() == ["0.7.9", "0.8.0"]  # nothing removed for nothing


def test_the_file_must_be_the_asked_version(setup: Setup) -> None:
    assert setup.run(version="0.8.2") is Stage.FAILED
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "für ReifeOS 0.8.1, nicht 0.8.2" in status.message


def test_an_installation_before_0_8_cannot_update_itself(setup: Setup) -> None:
    job = setup.job()
    job.own_prefix = setup.tmp / "opt" / "venv"
    status = job.run(UpdateRequest(file=setup.bundle))
    assert status.stage is Stage.FAILED
    assert "kann sich nicht selbst aktualisieren" in status.message


def test_too_little_space_stops_before_installing(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda path: shutil._ntuple_diskusage(10**9, 10**9, 1000),
    )
    assert setup.run() is Stage.FAILED
    assert not setup.pi.ran("--prepare")
    status = read_status(setup.state / "status.json")
    assert status is not None
    assert "Zu wenig Platz" in status.message


def test_only_one_update_at_a_time(setup: Setup) -> None:
    entered, release = threading.Event(), threading.Event()
    original = setup.pi.run

    def slow(args: Sequence[str], **kwargs: object) -> Completed:
        entered.set()
        release.wait(5)
        return original(args, **kwargs)  # type: ignore[arg-type]

    setup.pi.run = slow  # type: ignore[method-assign]
    first = threading.Thread(target=setup.run)
    first.start()
    assert entered.wait(5)
    try:
        with pytest.raises(AlreadyRunningError):
            setup.job().run(UpdateRequest(file=setup.bundle))
    finally:
        release.set()
        first.join(10)
    assert read_status(setup.state / "status.json").stage is Stage.DONE  # type: ignore[union-attr]


def test_loading_the_release_from_github(setup: Setup) -> None:
    data = setup.bundle.read_bytes()
    latest = "https://api.github.com/repos/ThorstenBoettler/ReifeOS/releases/latest"
    download = "https://github.com/ThorstenBoettler/ReifeOS/releases/download/v0.8.1/x.tar.gz"
    answer = {
        "tag_name": "v0.8.1",
        "assets": [
            {
                "name": "reifeos-0.8.1-update.tar.gz",
                "size": len(data),
                "browser_download_url": download,
            }
        ],
    }
    fake = FakeGitHub({latest: json.dumps(answer).encode(), download: data})
    releases = Releases("ThorstenBoettler/ReifeOS", opener=fake)

    status = setup.job(releases).run(UpdateRequest())
    assert status.stage is Stage.DONE, status.message
    assert [request.full_url for request in fake.requests] == [latest, download]


def test_a_release_without_update_file_is_refused(setup: Setup) -> None:
    latest = "https://api.github.com/repos/ThorstenBoettler/ReifeOS/releases/latest"
    fake = FakeGitHub({latest: json.dumps({"tag_name": "v0.8.1", "assets": []}).encode()})
    status = setup.job(Releases("ThorstenBoettler/ReifeOS", opener=fake)).run(UpdateRequest())
    assert status.stage is Stage.FAILED
    assert "hat auf GitHub keine Update-Datei" in status.message
    assert setup.pi.calls == []


def test_system_files_cover_what_install_sh_writes(tmp_path: Path) -> None:
    """Everything install.sh installs into /etc comes back after a failed update."""
    install = (Path(__file__).parents[1] / "deploy" / "install.sh").read_text("utf-8")
    for target in (
        "/etc/systemd/journald.conf.d/90-reifeos.conf",
        "/etc/systemd/system.conf.d/90-reifeos-watchdog.conf",
        "/etc/NetworkManager/dnsmasq-shared.d/90-reifeos-portal.conf",
        "/etc/modules-load.d/reifeos.conf",
    ):
        assert target in install, target
        path = tmp_path / target.removeprefix("/etc/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    for unit in ("reifeos.service", "reifeos-portal.service", "reifeos-helper.socket"):
        (tmp_path / "systemd" / "system").mkdir(parents=True, exist_ok=True)
        (tmp_path / "systemd" / "system" / unit).write_text("x", encoding="utf-8")
    (tmp_path / "systemd" / "system" / "other.service").write_text("x", encoding="utf-8")
    (tmp_path / "reifeos").mkdir()
    (tmp_path / "reifeos" / "portal.nft").write_text("x", encoding="utf-8")
    names = {path.relative_to(tmp_path).as_posix() for path in system_files(tmp_path)}
    assert "systemd/system/other.service" not in names
    assert "reifeos/portal.nft" in names
    assert len(names) == 8
