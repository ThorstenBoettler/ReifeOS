# SPDX-License-Identifier: GPL-3.0-only
"""The versions side by side under /opt/reifeos (step 5.2)."""

from pathlib import Path

import pytest

from helpertest import installed
from reifeos.update.layout import Layout, LayoutError, main, valid_name


def test_switching_replaces_one_symlink(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.8.0", "0.8.1")
    assert layout.current_version() == "0.8.1"
    assert (tmp_path / "current").readlink() == Path("versions/0.8.1")  # relative: image too

    layout.switch("0.8.0")
    assert layout.current_version() == "0.8.0"
    assert not (tmp_path / ".current.new").exists()


def test_only_complete_versions_can_become_current(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.8.0")
    (tmp_path / "versions" / "0.8.1").mkdir()
    with pytest.raises(LayoutError, match="keine vollständige"):
        layout.switch("0.8.1")
    with pytest.raises(LayoutError, match="keine gültige"):
        layout.switch("../0.8.0")
    assert layout.current_version() == "0.8.0"


def test_before_0_8_there_is_no_current(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    assert layout.current_version() is None
    assert layout.installed() == []
    assert not layout.replace_legacy()  # nothing else runs yet
    assert (tmp_path / "venv").is_dir()


def test_the_old_environment_becomes_a_link(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.8.0")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "reifeos").write_text("old", encoding="utf-8")

    assert layout.replace_legacy()
    assert (tmp_path / "venv").readlink() == Path("current")
    assert (tmp_path / "venv" / "bin" / "reifeos").read_text("utf-8") == "#!/bin/sh\n"
    assert not layout.replace_legacy()  # once is enough


def test_prune_keeps_the_running_and_the_named_versions(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.7.9", "0.8.0", "0.8.2", "0.8.1")
    assert layout.prune(keep={"0.8.0"}) == ["0.7.9", "0.8.2"]
    assert layout.installed() == ["0.8.0", "0.8.1"]
    assert layout.prune(keep=set()) == ["0.8.0"]
    assert layout.installed() == ["0.8.1"]


def test_the_running_version_is_never_removed(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.8.0", "0.8.1")
    with pytest.raises(LayoutError, match="läuft gerade"):
        layout.remove("0.8.1")
    assert layout.remove("0.8.0")
    assert not layout.remove("0.8.0")


def test_which_version_a_program_belongs_to(tmp_path: Path) -> None:
    layout = installed(tmp_path, "0.8.0")
    assert layout.version_of(tmp_path / "versions" / "0.8.0") == "0.8.0"
    assert layout.version_of(tmp_path / "current") == "0.8.0"
    assert layout.version_of(tmp_path / "venv") is None
    assert layout.version_of(Path("/usr")) is None


@pytest.mark.parametrize(
    ("name", "valid"),
    [("0.8.0", True), ("0.8.0+dev1", True), ("", False), ("..", False), ("a/b", False)],
)
def test_version_names(name: str, valid: bool) -> None:
    assert valid_name(name) is valid


def test_command_line_for_install_sh(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    installed(tmp_path, "0.8.0", "0.8.1")
    prefix = ["--prefix", str(tmp_path)]
    assert main([*prefix, "current"]) == 0
    assert capsys.readouterr().out == "0.8.1\n"
    assert main([*prefix, "switch", "0.8.0"]) == 0
    assert main([*prefix, "prune", "0.8.0"]) == 0
    assert "ReifeOS 0.8.1 gelöscht" in capsys.readouterr().out
    assert main([*prefix, "switch", "0.8.1"]) == 1
    assert "Fehler" in capsys.readouterr().err
