# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos camera`` (step 3.6), against a stand-in for the video devices."""

import errno
import io
from pathlib import Path

import pytest

from fakevideo import FakeKernel, FakeVideo, kernel
from reifeos import cameratest
from reifeos.cli import EXIT_FAILURE, main
from reifeos.config import HardwareSettings, Settings
from reifeos.hardware.v4l2 import complete_jpeg

DEVICES = ["/dev/video0", "/dev/video1", "/dev/video10"]


def devices() -> FakeKernel:
    return kernel(
        video0=FakeVideo(card="HD Webcam C270"),
        video1=FakeVideo(caps=0x00800000, formats=()),
        video10=FakeVideo(open_error=errno.EACCES),
    )


def run(
    settings: Settings, system: FakeKernel, output: Path | None = None, list_only: bool = False
) -> tuple[bool, str]:
    out = io.StringIO()
    ok = cameratest.run(
        settings,
        output=output,
        list_only=list_only,
        out=out,
        system=system,
        paths=lambda: list(system.devices),
    )
    return ok, out.getvalue()


def test_takes_and_saves_a_picture(tmp_path: Path) -> None:
    system = devices()
    target = tmp_path / "bild.jpg"
    ok, out = run(Settings(), system, output=target)
    assert ok
    assert out.splitlines() == [
        "  /dev/video0: HD Webcam C270 (uvcvideo) - YUYV, MJPG - JPEG, geeignet",
        "  /dev/video1: USB Camera (uvcvideo) - keine Bilder - kein JPEG",
        "  Kein Zugriff auf /dev/video10: Der Dienst braucht die Gruppe video.",
        "Nehme ein Bild (640 x 480) von die erste Webcam mit JPEG-Bildern ...",
        out.splitlines()[4],
        f"Gespeichert unter {target}",
    ]
    assert out.splitlines()[4].startswith("Bild von /dev/video0: 160 x 120, 2 kB in 0,")
    assert target.read_bytes()[:2] == b"\xff\xd8"
    assert complete_jpeg(target.read_bytes()) == target.read_bytes()
    assert system.devices["/dev/video0"].asked is not None


def test_the_configured_device_and_size() -> None:
    system = devices()
    system.devices["/dev/video2"] = FakeVideo()
    hardware = HardwareSettings(camera_device="/dev/video2", camera_width=320, camera_height=240)
    ok, out = run(Settings(hardware=hardware), system)
    assert ok
    assert "Nehme ein Bild (320 x 240) von /dev/video2 ..." in out
    assert "Bild von /dev/video2" in out
    asked = system.devices["/dev/video2"].asked
    assert asked is not None and asked[:2] == (320, 240)
    assert system.devices["/dev/video0"].asked is None


def test_only_the_list() -> None:
    system = devices()
    ok, out = run(Settings(), system, list_only=True)
    assert ok
    assert "Nehme" not in out
    assert system.devices["/dev/video0"].asked is None


def test_no_picture() -> None:
    system = kernel(video0=FakeVideo(silent=True))
    ok, out = run(Settings(), system)
    assert not ok
    assert out.splitlines()[-1] == (
        "Kein Bild: Die Webcam unter /dev/video0 liefert keine Bilder (nichts in 10 s)."
    )


def test_cannot_save(tmp_path: Path) -> None:
    ok, out = run(Settings(), devices(), output=tmp_path / "fehlt" / "bild.jpg")
    assert not ok
    assert "Nicht gespeichert:" in out


def test_command_without_webcam(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cameratest, "device_paths", list)
    config = tmp_path / "reifeos.toml"
    config.write_text(f'data_dir = "{tmp_path}"\n', encoding="utf-8")
    assert main(["--config", str(config), "camera", "--list"]) == EXIT_FAILURE
    assert capsys.readouterr().out == "Kein Gerät /dev/video*: ist eine USB-Webcam eingesteckt?\n"
    assert main(["--config", str(config), "camera"]) == EXIT_FAILURE
    assert "Kein Bild: Keine Webcam gefunden (kein Gerät /dev/video*)" in capsys.readouterr().out
