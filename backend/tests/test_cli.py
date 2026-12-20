# SPDX-License-Identifier: GPL-3.0-only
import pytest

from reifeos import __version__
from reifeos.cli import main


def test_version_is_set() -> None:
    assert __version__ != "0+unknown"


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_without_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: reifeos" in capsys.readouterr().out
