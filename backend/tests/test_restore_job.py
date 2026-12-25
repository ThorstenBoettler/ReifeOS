# SPDX-License-Identifier: GPL-3.0-only
"""The job that puts a backup in place (0.17.0), on a made-up Pi with real databases."""

import threading
from collections.abc import Sequence
from pathlib import Path

import pytest

from reifeos.config import Settings
from reifeos.helper.base import Completed
from reifeos.restore import cli
from reifeos.restore.archive import RestoreError, unpack
from reifeos.restore.folder import RestoreFolder
from reifeos.restore.job import RestoreJob, made
from reifeos.restore.staged import check
from reifeos.restore.status import RestoreStage, RestoreStatus, read_status, write_status
from reifeos.restore.swap import swap, undo
from reifeos.update.system import SERVICE, AlreadyRunningError
from restoretest import CONFIG, make_backup, make_database, whose


class FakePi:
    """systemd, the service and ``reifeos restore`` as the user of the service."""

    def __init__(self, folder: RestoreFolder, config: Path, status_file: Path) -> None:
        self.folder = folder
        self.config = config
        self.status_file = status_file
        self.calls: list[tuple[list[str], str | None]] = []
        self.stages: list[str] = []
        self.time = 1_798_300_000.0
        self.active = True
        self.failing: dict[str, Completed] = {}
        self.refused: object = None
        """The service does not answer with the data of this person."""
        self.port = 8080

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
        if command[0] == "head":
            path = Path(command[-1])
            if not path.is_file():
                return Completed(1, "", f"head: cannot open '{path}'")
            return Completed(0, path.read_text("utf-8")[: int(command[2])], "")
        if command[0] == "systemctl":
            return self._systemctl(command[1:])
        assert command[:4] == ["/opt/bin/reifeos", "--config", str(self.config), "restore"]
        return self._restore(command[4], int(command[6]))

    def _restore(self, action: str, job: int) -> Completed:
        assert not self.active, "the data change with the service stopped"
        if action in self.failing:
            return self.failing[action]
        try:
            swap(self.folder, job) if action == "swap" else undo(self.folder, job)
        except RestoreError as exc:
            return Completed(1, "", f"reifeos: {exc}")
        return Completed(0, "", "")

    def _systemctl(self, args: list[str]) -> Completed:
        if args[0] in self.failing:
            return self.failing[args[0]]
        if args == ["stop", SERVICE]:
            self.active = False
        elif args == ["start", SERVICE]:
            self.active = True
        elif args[:2] == ["show", SERVICE]:
            return Completed(0, f"NRestarts=0\nActiveState={self._state()}\n", "")
        return Completed(0, "", "")

    def _state(self) -> str:
        return "active" if self.active else "inactive"

    def http_ok(self, url: str) -> bool:
        port = 8081 if "port = 8081" in self.config.read_text("utf-8") else 8080
        assert url == f"http://127.0.0.1:{port}/api/auth"
        return self.active and whose(self.folder.database) != self.refused

    def sleep(self, seconds: float) -> None:
        self.time += seconds

    def now(self) -> float:
        return self.time


class Setup:
    """The data of Berta and a checked backup of Anna's."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = RestoreFolder(tmp_path / "data")
        make_database(self.folder.database, "Berta")
        self.config = tmp_path / "etc" / "reifeos.toml"
        self.config.parent.mkdir()
        self.old = f'data_dir = "{self.folder.data_dir}"\n{CONFIG}'
        self.new = self.old.replace("scales = 1", "scales = 2") + "\n[api]\nport = 8081\n"
        self.config.write_text(self.old, encoding="utf-8")
        self.config.chmod(0o640)
        self.ready(self.new)
        self.state = tmp_path / "state"
        self.pi = FakePi(self.folder, self.config, self.state / "restore.json")

    def ready(self, config: str | None) -> None:
        (self.folder.root / "anna.db").unlink(missing_ok=True)
        backup = make_backup(
            self.folder.root / "incoming.tar.gz",
            make_database(self.folder.root / "anna.db", "Anna"),
            config=config,
        )
        self.folder.ready.mkdir()
        check(self.folder.ready, unpack(backup, self.folder.ready), "0.17.0", self.config)

    def job(self) -> RestoreJob:
        return RestoreJob(
            Settings(data_dir=self.folder.data_dir),
            self.config,
            system=self.pi,
            state_dir=self.state,
            program=Path("/opt/bin/reifeos"),
            version="0.17.0",
        )

    def run(self, *, with_config: bool = False) -> RestoreStatus:
        status = self.job().run(with_config=with_config)
        assert read_status(self.state / "restore.json") == status
        return status


@pytest.fixture
def setup(tmp_path: Path, berlin: None) -> Setup:
    return Setup(tmp_path)


def test_the_data_of_the_backup(setup: Setup) -> None:
    status = setup.run()
    assert (status.stage, status.message) == (
        RestoreStage.DONE,
        "Backup vom 25.12.2026 13:00 eingespielt.",
    )
    assert whose(setup.folder.database) == "Anna"
    assert setup.pi.active
    assert setup.pi.stages == ["prepare", "switch", "check"]
    assert setup.config.read_text("utf-8") == setup.old  # nobody asked for the other one
    # root touches nothing in the data folder, that is the business of the service's user
    assert {user for args, user in setup.pi.calls if args[0] != "systemctl"} == {"reifeos"}
    assert (setup.state / "restore.json").stat().st_mode & 0o777 == 0o644


def test_with_the_configuration_of_the_backup(setup: Setup) -> None:
    assert setup.run(with_config=True).stage is RestoreStage.DONE  # it answers on port 8081
    assert setup.config.read_text("utf-8") == setup.new
    assert setup.config.with_name("reifeos.toml.bak").read_text("utf-8") == setup.old
    assert setup.config.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("with_config", [False, True])
def test_a_service_that_does_not_come_up_goes_back(setup: Setup, with_config: bool) -> None:
    setup.pi.refused = "Anna"
    status = setup.run(with_config=with_config)
    assert (status.stage, status.message) == (
        RestoreStage.ROLLED_BACK,
        "Backup vom 25.12.2026 13:00 nicht eingespielt: ReifeOS 0.17.0 antwortet nach 90 s "
        "nicht. ReifeOS läuft wieder mit dem Stand von vorher.",
    )
    assert whose(setup.folder.database) == "Berta"
    assert setup.config.read_text("utf-8") == setup.old
    assert setup.pi.active


def test_data_that_cannot_be_replaced(setup: Setup) -> None:
    setup.pi.failing["swap"] = Completed(1, "", "reifeos: disk full")
    status = setup.run()
    assert status.stage is RestoreStage.ROLLED_BACK
    assert "Tauschen der Daten hat nicht geklappt: reifeos: disk full" in status.message
    assert whose(setup.folder.database) == "Berta"
    assert setup.pi.active


def test_a_service_that_does_not_stop(setup: Setup) -> None:
    """What an earlier restore left must not come back in its place."""
    assert setup.run().stage is RestoreStage.DONE
    assert setup.folder.before.is_dir()
    setup.pi.time += 86400
    setup.ready(None)
    setup.pi.failing["stop"] = Completed(1, "", "Job timed out")
    setup.pi.active = False
    status = setup.run()
    assert status.stage is RestoreStage.FAILED  # it cannot be stopped on the way back either
    assert "Job timed out" in status.message
    assert whose(setup.folder.database) == "Anna"


def test_when_the_way_back_fails_too_it_says_so(setup: Setup) -> None:
    setup.pi.refused = "Anna"
    setup.pi.failing["undo"] = Completed(1, "", "reifeos: Input/output error")
    status = setup.run()
    assert status.stage is RestoreStage.FAILED
    assert "der Weg zurück hat nicht ganz geklappt: Daten zurückholen: " in status.message
    assert "journalctl -u reifeos-restore" in status.message


def test_nothing_is_ready(setup: Setup) -> None:
    (setup.folder.ready / "manifest.json").unlink()
    status = setup.run()
    assert (status.stage, status.message) == (
        RestoreStage.FAILED,
        "Backup nicht eingespielt: Es liegt kein geprüftes Backup bereit (manifest.json fehlt). "
        "ReifeOS läuft weiter wie bisher.",
    )
    assert not setup.pi.ran("stop")


@pytest.mark.parametrize(
    ("config", "why"),
    [
        ("[hardware]\nwarp_drive = true\n", "ist ungültig: hardware.warp_drive"),
        ('data_dir = "/etc"\n', "ändert data_dir oder update.repository"),
        ('[update]\nrepository = "a/b"\n', "ändert data_dir oder update.repository"),
        ("#" * (1024 * 1024 + 1), "ist zu groß"),
    ],
)
def test_a_configuration_root_does_not_take(setup: Setup, config: str, why: str) -> None:
    """The folder belongs to the user of the service, who could put anything there after the
    check: this job is root and looks again."""
    data = f'data_dir = "{setup.folder.data_dir}"\n' if "data_dir" not in config else ""
    (setup.folder.ready / "reifeos.toml").write_text(data + config, encoding="utf-8")
    status = setup.run(with_config=True)
    assert status.stage is RestoreStage.FAILED
    assert why in status.message
    assert not setup.pi.ran("stop")
    assert setup.config.read_text("utf-8") == setup.old


def test_one_at_a_time(setup: Setup) -> None:
    entered, leave = threading.Event(), threading.Event()
    real = setup.pi.http_ok

    def slow(url: str) -> bool:
        entered.set()
        leave.wait(10)
        return real(url)

    setup.pi.http_ok = slow  # type: ignore[method-assign]
    first = threading.Thread(target=setup.run)
    first.start()
    try:
        assert entered.wait(10)
        with pytest.raises(AlreadyRunningError, match="Backup wird gerade eingespielt"):
            setup.job().run(with_config=False)
    finally:
        leave.set()
        first.join()
    assert whose(setup.folder.database) == "Anna"


def test_a_backup_without_a_date() -> None:
    assert made(None) == "Backup"


def test_the_status_file(tmp_path: Path) -> None:
    file = tmp_path / "restore.json"
    assert read_status(file) is None
    status = RestoreStatus(None, RestoreStage.SWITCH, "Halte ReifeOS an", 1, 2)
    write_status(file, status)
    assert read_status(file) == status
    for broken in ("", "[]", "{}", '{"stage": "flying"}'):
        file.write_text(broken, encoding="utf-8")
        assert read_status(file) is None


# --- the command line ---------------------------------------------------------------------


def _command(setup: Setup, *args: str) -> int:
    from reifeos.cli import build_parser

    parsed = build_parser().parse_args(["restore", *args])
    return cli.restore_command(Settings(data_dir=setup.folder.data_dir), setup.config, parsed)


def test_back_and_forth_on_the_command_line(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "_not_now", lambda: "")
    assert _command(setup, "undo") == 1
    assert "Es gibt keinen Stand von vorher." in capsys.readouterr().err
    assert _command(setup, "swap", "--job", "7") == 0
    assert whose(setup.folder.database) == "Anna"
    assert _command(setup, "undo", "--job", "8") == 0  # another job, nothing to do
    assert whose(setup.folder.database) == "Anna"
    assert _command(setup, "undo") == 0
    assert whose(setup.folder.database) == "Berta"
    assert _command(setup, "swap", "--job", "9") == 1
    assert "reifeos: Es liegt kein geprüftes Backup bereit." in capsys.readouterr().err


def test_by_hand_only_as_the_user_of_the_service_and_when_it_is_stopped(
    setup: Setup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("os.geteuid", lambda: 0)
    assert _command(setup, "undo") == 1
    assert "sudo -u reifeos" in capsys.readouterr().err
    monkeypatch.setattr("os.geteuid", lambda: 999)
    assert _command(setup, "run") == 1
    assert "braucht root" in capsys.readouterr().err

    def runs(*args: object, **kwargs: object) -> Completed:
        return Completed(0, "", "")

    monkeypatch.setattr("subprocess.run", runs)
    assert _command(setup, "undo") == 1
    assert "zuerst den Dienst anhalten" in capsys.readouterr().err
