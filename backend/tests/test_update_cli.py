# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos update`` on the command line (step 5.2)."""

from pathlib import Path

import pytest

from helpertest import installed
from reifeos.cli import main
from reifeos.update import cli
from reifeos.update.layout import Layout
from reifeos.update.status import Stage, UpdateStatus, write_status


@pytest.fixture
def pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    layout = installed(tmp_path / "opt", "0.8.0", "0.8.1")
    monkeypatch.setattr(cli, "Layout", lambda: Layout(layout.prefix))
    monkeypatch.setattr(cli, "STATUS_FILE", tmp_path / "status.json")
    return tmp_path


def test_status(pi: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["update", "status"]) == 0
    out = capsys.readouterr().out
    assert f"Aktiv:        {pi / 'opt' / 'versions' / '0.8.1'}" in out
    assert "Daneben:      0.8.0" in out
    assert "Letztes Update: noch keines" in out
    write_status(
        pi / "status.json",
        UpdateStatus("0.8.0", "0.8.1", Stage.DONE, "ReifeOS 0.8.1 läuft.", 1, 1_798_000_000),
    )
    assert main(["update", "status"]) == 0
    assert "done: ReifeOS 0.8.1 läuft." in capsys.readouterr().out


def test_status_before_0_8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "Layout", lambda: Layout(tmp_path / "nothing"))
    monkeypatch.setattr(cli, "STATUS_FILE", tmp_path / "status.json")
    assert main(["update", "status"]) == 0
    assert "Updates gehen erst nach einer" in capsys.readouterr().out


def test_install_needs_root(
    pi: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("reifeos.update.cli.os.geteuid", lambda: 1000)
    assert main(["update", "install", "0.8.2"]) == 1
    assert "sudo reifeos update" in capsys.readouterr().err


def test_install_a_missing_file(
    pi: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("reifeos.update.cli.os.geteuid", lambda: 0)
    assert main(["update", "install", "--file", str(pi / "missing.tar.gz")]) == 1
    assert "gibt es nicht" in capsys.readouterr().err
