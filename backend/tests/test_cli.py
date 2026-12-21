# SPDX-License-Identifier: GPL-3.0-only
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from reifeos import __version__
from reifeos.cli import EXIT_CONFIG, EXIT_FAILURE, main
from reifeos.hardware import HardwareUnavailableError, gpio
from reifeos.hardware.gpio import GpioRelayBoard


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


def test_config_command_shows_effective_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text('data_dir = "state"\n', encoding="utf-8")
    assert main(["--config", str(path), "config"]) == 0
    out = capsys.readouterr().out
    shown = json.loads(out.split("\n# ")[0])
    assert shown["data_dir"] == str(tmp_path / "state")
    assert shown["hardware"]["backend"] == "simulator"
    assert f"# Datenbank: {tmp_path / 'state' / 'reifeos.sqlite3'}" in out


def test_missing_config_file_exits_with_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(tmp_path / "nope.toml"), "run"]) == EXIT_CONFIG
    assert "nicht gefunden" in capsys.readouterr().err


def test_run_fails_cleanly_when_data_dir_is_unusable(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    path = tmp_path / "reifeos.toml"
    path.write_text(f'data_dir = "{blocker}"\n', encoding="utf-8")
    assert main(["--config", str(path), "run"]) == EXIT_FAILURE


def test_service_process_starts_and_stops_on_sigterm(tmp_path: Path) -> None:
    """End to end: the real process, as systemd would start and stop it."""
    path = tmp_path / "reifeos.toml"
    path.write_text(f'data_dir = "{tmp_path / "data"}"\n', encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("REIFEOS_")}
    with subprocess.Popen(
        [sys.executable, "-m", "reifeos", "--config", str(path), "run"],
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    ) as proc:
        assert proc.stderr is not None
        output = []
        for line in proc.stderr:
            output.append(line)
            if "ReifeOS ready" in line:
                break
        proc.send_signal(signal.SIGTERM)
        _, rest = proc.communicate(timeout=10)
        output.append(rest)
    log = "".join(output)
    assert proc.returncode == 0, log
    assert "ReifeOS stopped" in log


def test_pi_parts_without_driver_are_a_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nbackend = "raspberry_pi"\nscales = 2\n',
        encoding="utf-8",
    )
    assert main(["--config", str(path), "run"]) == EXIT_CONFIG
    assert "Waagen (scales, Schritt 2.9)" in capsys.readouterr().err


def test_pi_backend_without_gpio_fails_and_may_be_restarted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*, active_low: bool = True, chip: object = None) -> GpioRelayBoard:
        raise HardwareUnavailableError("Die Relais-GPIOs auf /dev/gpiochip0 sind belegt.")

    monkeypatch.setattr(gpio, "open_gpio_relays", busy)
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nbackend = "raspberry_pi"\n', encoding="utf-8"
    )
    # not EXIT_CONFIG: systemd restarts the service, e.g. once `reifeos relay` has ended
    assert main(["--config", str(path), "run"]) == EXIT_FAILURE
