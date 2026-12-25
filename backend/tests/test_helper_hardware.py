# SPDX-License-Identifier: GPL-3.0-only
"""Changing the parts in the cabinet in /etc/reifeos/reifeos.toml (step 4.6)."""

import stat
import tomllib
from pathlib import Path

import pytest

from fakesystem import FakeSystem
from reifeos.config import HardwareSettings
from reifeos.helper.hardware import (
    HardwareConfig,
    Value,
    check_changes,
    edit_section,
    validated,
)
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind

SHIPPED = Path(__file__).parents[1] / "deploy" / "reifeos.toml"
NOW = 1766400000.0


def hardware(text: str) -> dict[str, object]:
    section = tomllib.loads(text)["hardware"]
    assert isinstance(section, dict)
    return section


def test_changes_the_shipped_file_line_by_line() -> None:
    text = SHIPPED.read_text(encoding="utf-8")
    changes: dict[str, Value] = {
        "sensor_address": 0x45,
        "external_sensor": True,
        "external_sensor_type": "mithermometer",
        "mithermometer": "ATC_800BF3",
        "meat_probes": 2,
        "camera": True,
    }
    edited = edit_section(text, changes)
    assert hardware(edited) == {**hardware(text), **changes}
    # the rest of the file is the same, comments included
    document, before = tomllib.loads(edited), tomllib.loads(text)
    assert {k: v for k, v in document.items() if k != "hardware"} == {
        k: v for k, v in before.items() if k != "hardware"
    }
    lines = edited.splitlines()
    assert "sensor_address = 0x45" in lines  # took the line "# sensor_address = 0x44"
    assert "# sensor_address = 0x44" not in lines
    assert 'mithermometer = "ATC_800BF3"' in lines
    assert any(
        line.startswith("meat_probes = 2 ")
        and line.endswith("# Fleischfühler an Kanal 1 bis N, 0 bis 4")
        for line in lines
    )
    assert any(line.startswith("camera = true ") and "# USB-Webcam" in line for line in lines)
    assert len(lines) == len(text.splitlines())


def test_none_comments_a_key_out_and_new_keys_go_last() -> None:
    text = "[hardware]\nsensor_address = 0x45  # mod\nscales = 1\n\n[api]\nport = 8080\n"
    edited = edit_section(text, {"sensor_address": None, "display": True})
    assert edited == (
        "[hardware]\n# sensor_address = 0x45  # mod\nscales = 1\ndisplay = true\n\n"
        "[api]\nport = 8080\n"
    )
    assert edit_section('log_level = "INFO"\n', {"scales": 2}) == (
        'log_level = "INFO"\n\n[hardware]\nscales = 2\n'
    )


def test_does_not_touch_keys_of_other_sections_or_longer_names() -> None:
    text = (
        '[hardware]\nexternal_sensor_type = "sht3x"\ncamera_width = 640\n[simulator]\ncamera = 1\n'
    )
    edited = edit_section(text, {"sensor_type": "sht4x", "camera": True})
    assert hardware(edited) == {
        "external_sensor_type": "sht3x",
        "camera_width": 640,
        "sensor_type": "sht4x",
        "camera": True,
    }
    assert tomllib.loads(edited)["simulator"] == {"camera": 1}


def test_checks_what_may_change() -> None:
    assert check_changes({"scales": 2, "mithermometer": None}) == {
        "scales": 2,
        "mithermometer": None,
    }
    for refused in ({}, None, {"i2c_bus": 1}, {"scales": [2]}, {"mithermometer": "a\nb"}):
        with pytest.raises(InvalidRequestError):
            check_changes(refused)
    with pytest.raises(InvalidRequestError, match="höchstens 3 Fleischfühler"):
        validated(
            {"backend": "raspberry_pi", "current_sensor": True},
            {"meat_probes": 4},
        )
    assert validated({"sensor_address": 0x45}, {"sensor_address": None}) == {}


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "reifeos.toml"
    path.write_text(SHIPPED.read_text(encoding="utf-8"), encoding="utf-8")
    path.chmod(0o644)
    return path


def make(fake: FakeSystem, config: Path, tmp_path: Path) -> HardwareConfig:
    return HardwareConfig(
        fake,
        config_file=config,
        result_file=tmp_path / "run" / "hardware-change.json",
        clock=lambda: NOW,
        sleep=lambda seconds: None,
    )


def test_writes_keeps_a_copy_and_restarts(config: Path, tmp_path: Path) -> None:
    fake = FakeSystem().on("systemctl")
    helper = make(fake, config, tmp_path)
    before = config.read_bytes()
    outcome = helper.configure({"changes": {"scales": 1, "display": True}}, [])
    assert outcome.result == {"in_s": 1.0}
    assert hardware(config.read_text(encoding="utf-8"))["scales"] == 1
    assert (tmp_path / "reifeos.toml.bak").read_bytes() == before
    assert stat.S_IMODE(config.stat().st_mode) == 0o644
    HardwareSettings.model_validate(hardware(config.read_text(encoding="utf-8")))
    assert fake.calls == []  # the restart comes after the answer
    assert outcome.after is not None
    outcome.after()
    assert fake.calls == [["systemctl", "restart", "reifeos.service"]]
    assert helper.status({}, []).result == {
        "ok": True,
        "message": "ReifeOS läuft mit den neuen Komponenten.",
        "keys": ["display", "scales"],
        "at": int(NOW),
    }


@pytest.mark.parametrize(
    ("changes", "section", "message"),
    [
        ({"demo": True}, (True, "simulator"), "Der Demo-Modus ist an."),
        ({"demo": False}, (False, "simulator"), "ReifeOS arbeitet mit der echten Hardware."),
        (
            {"demo": False, "backend": "raspberry_pi"},
            (False, "raspberry_pi"),
            "ReifeOS arbeitet mit der echten Hardware.",
        ),
    ],
)
def test_switches_the_demo_mode(
    config: Path, tmp_path: Path, changes: dict[str, Value], section: object, message: str
) -> None:
    helper = make(FakeSystem().on("systemctl"), config, tmp_path)
    outcome = helper.configure({"changes": changes}, [])
    written = hardware(config.read_text(encoding="utf-8"))
    assert (written["demo"], written["backend"]) == section
    assert outcome.after is not None
    outcome.after()
    assert helper.status({}, []).result["message"] == message


def test_stays_as_it_was_if_the_real_hardware_does_not_start(config: Path, tmp_path: Path) -> None:
    before = config.read_bytes()
    results = iter([1, 0])
    fake = FakeSystem()
    fake.rules.clear()

    def restart(command: list[str]) -> None:
        fake.rules[0].returncode = next(results)

    fake.on("journalctl", stdout="reifeos.cli: Kein GPIO-Controller eines Raspberry Pi gefunden.\n")
    fake.on("systemctl", effect=restart)
    helper = make(fake, config, tmp_path)
    outcome = helper.configure({"changes": {"backend": "raspberry_pi"}}, [])
    assert outcome.after is not None
    outcome.after()
    assert config.read_bytes() == before
    result = helper.status({}, []).result
    assert result["ok"] is False
    assert result["message"] == (
        "Das Umschalten hat nicht geklappt: Kein GPIO-Controller eines Raspberry Pi gefunden. "
        "ReifeOS läuft wieder wie vorher."
    )


def test_puts_the_old_file_back_if_the_service_does_not_start(config: Path, tmp_path: Path) -> None:
    before = config.read_bytes()
    attempts: list[bytes] = []
    fake = FakeSystem().on(
        "systemctl",
        returncode=1,
        stderr="Job for reifeos.service failed.",
        effect=lambda command: attempts.append(config.read_bytes()),
    )
    fake.on("journalctl", stdout="reifeos: Kein HX711 an GPIO 5 (Waage 1)\n")
    helper = make(fake, config, tmp_path)
    outcome = helper.configure({"changes": {"scales": 1}}, [])
    assert outcome.after is not None
    outcome.after()
    assert config.read_bytes() == before
    assert attempts[0] != before and attempts[1] == before
    assert fake.ran("journalctl")[0][-7:-5] == ["--since", f"@{int(NOW)}"]
    result = helper.status({}, []).result
    assert result["ok"] is False
    assert result["message"] == (
        "ReifeOS ist mit den neuen Komponenten nicht angelaufen: Kein HX711 an GPIO 5 (Waage 1). "
        "Auch mit den alten Komponenten startet ReifeOS nicht, bitte auf dem Pi nachsehen: "
        "journalctl -u reifeos"
    )


def test_old_parts_again(config: Path, tmp_path: Path) -> None:
    results = iter([1, 0])
    fake = FakeSystem()
    fake.rules.clear()

    def restart(command: list[str]) -> None:
        fake.rules[0].returncode = next(results)

    fake.on("journalctl", stdout="")
    fake.on("systemctl", effect=restart)
    helper = make(fake, config, tmp_path)
    outcome = helper.configure({"changes": {"display": True}}, [])
    assert outcome.after is not None
    outcome.after()
    assert helper.status({}, []).result["message"].endswith("Die alten Komponenten gelten wieder.")


def test_refuses_parts_that_do_not_fit_and_odd_files(config: Path, tmp_path: Path) -> None:
    helper = make(FakeSystem(), config, tmp_path)
    before = config.read_bytes()
    with pytest.raises(InvalidRequestError, match="mithermometer"):
        helper.configure(
            {"changes": {"external_sensor": True, "external_sensor_type": "mithermometer"}}, []
        )
    # the whole file counts: the simulator's real MiThermometer needs it in [hardware]
    config.write_text(
        before.decode("utf-8").replace(
            "real_mithermometer = false", "real_mithermometer = true", 1
        ),
        encoding="utf-8",
    )
    with pytest.raises(InvalidRequestError, match="real_mithermometer"):
        helper.configure({"changes": {"scales": 1}}, [])
    config.write_text("hardware = { scales = 1 }\n", encoding="utf-8")
    with pytest.raises(HelperError, match="von Hand") as raised:
        helper.configure({"changes": {"scales": 2}}, [])
    assert raised.value.kind is Kind.FAILED
    assert config.read_text(encoding="utf-8") == "hardware = { scales = 1 }\n"
    config.write_bytes(before)
    assert not (tmp_path / "reifeos.toml.bak").exists()
    assert helper.status({}, []).result is None
