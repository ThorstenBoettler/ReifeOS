# SPDX-License-Identifier: GPL-3.0-only
"""The helper starts an update in a unit of its own (step 5.2)."""

from pathlib import Path

import pytest

from fakesystem import FakeSystem
from helpertest import installed
from reifeos.helper.protocol import HelperError, Kind
from reifeos.helper.update import Updater


def updater(tmp_path: Path, fake: FakeSystem, *versions: str, runs: str = "0.8.0") -> Updater:
    layout = installed(tmp_path / "opt", *versions)
    return Updater(
        fake,
        layout=layout,
        prefix=layout.version_dir(runs),
        config_file=Path("/etc/reifeos/reifeos.toml"),
    )


def test_start_runs_the_update_with_the_own_program(tmp_path: Path) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3).on("systemd-run")
    outcome = updater(tmp_path, fake, "0.8.0").start({"version": "0.8.1"}, [])
    assert outcome.result == {"unit": "reifeos-update", "version": "0.8.1"}
    [command] = fake.ran("systemd-run")
    program = (tmp_path / "opt" / "versions" / "0.8.0" / "bin" / "reifeos").resolve()
    assert command[:3] == ["systemd-run", "--unit=reifeos-update", "--collect"]
    assert command[command.index("--") + 1 :] == [
        str(program), "--config", "/etc/reifeos/reifeos.toml", "update", "run", "0.8.1",
    ]  # fmt: skip
    assert "--property=Nice=10" in command


@pytest.mark.parametrize("version", [None, 81, "latest", "0.8", "0.8.1; rm -rf /", "v0.8.1"])
def test_only_a_version_number_is_accepted(tmp_path: Path, version: object) -> None:
    fake = FakeSystem()
    with pytest.raises(HelperError) as caught:
        updater(tmp_path, fake, "0.8.0").start({"version": version}, [])
    assert caught.value.kind is Kind.INVALID
    assert fake.calls == []


def test_one_update_at_a_time(tmp_path: Path) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=0)
    with pytest.raises(HelperError, match="läuft schon") as caught:
        updater(tmp_path, fake, "0.8.0").start({"version": "0.8.1"}, [])
    assert caught.value.kind is Kind.CONFLICT
    assert not fake.ran("systemd-run")


def test_not_while_a_backup_is_being_restored(tmp_path: Path) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3)
    fake.on("systemctl", "is-active", "--quiet", "reifeos-restore.service", returncode=0)
    with pytest.raises(HelperError, match="wird gerade ein Backup eingespielt") as caught:
        updater(tmp_path, fake, "0.8.0").start({"version": "0.8.1"}, [])
    assert caught.value.kind is Kind.CONFLICT
    assert not fake.ran("systemd-run")


def test_an_installation_before_0_8_cannot(tmp_path: Path) -> None:
    fake = FakeSystem()
    helper = updater(tmp_path, fake, "0.8.0")
    helper.prefix = tmp_path / "opt" / "venv"
    with pytest.raises(HelperError, match="Kein Update möglich") as caught:
        helper.start({"version": "0.8.1"}, [])
    assert caught.value.kind is Kind.CONFLICT


def test_systemd_refusing_is_an_error(tmp_path: Path) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3)
    fake.on("systemd-run", returncode=1, stderr="Failed to start transient service unit")
    with pytest.raises(HelperError, match="Failed to start transient service unit"):
        updater(tmp_path, fake, "0.8.0").start({"version": "0.8.1"}, [])
