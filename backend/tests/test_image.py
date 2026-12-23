# SPDX-License-Identifier: GPL-3.0-only
"""The files in ``image/`` that build the SD card image (step 5.1)."""

import hashlib
import importlib.util
import io
import json
import lzma
import re
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from reifeos.hardware.gpio import RELAY_PINS

REPO = Path(__file__).parents[2]
IMAGE = REPO / "image"
DEPLOY = REPO / "backend" / "deploy"

BASE_URL = (
    "https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-11-30/"
    "2026-11-30-raspios-trixie-arm64-lite.img.xz"
)


def _manifest_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("imager_manifest", IMAGE / "imager-manifest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


manifest = _manifest_module()


def _official() -> dict[str, Any]:
    """A cut-down copy of the Raspberry Pi Imager's list, with the base image in a sub-list."""
    return {
        "imager": {
            "latest_version": "2.0.12",
            "devices": [
                {"name": "Raspberry Pi 4", "tags": ["pi4-64bit", "pi4-32bit"]},
                {"name": "Raspberry Pi Zero 2 W", "tags": ["pi3-64bit", "pi3-32bit"]},
                {"name": "Raspberry Pi 1", "tags": ["pi1-32bit"]},
                {"name": "No filtering", "tags": []},
            ],
        },
        "os_list": [
            {"name": "Raspberry Pi OS (64-bit)", "url": "https://example.org/desktop.img.xz"},
            {
                "name": "Raspberry Pi OS (other)",
                "subitems": [
                    {
                        "name": "Raspberry Pi OS Lite (64-bit)",
                        "url": BASE_URL,
                        "icon": "https://downloads.raspberrypi.com/raspios.png",
                        "devices": ["pi5-64bit", "pi4-64bit", "pi3-64bit"],
                        "init_format": "cloudinit-rpi",
                        "architecture": "armv8",
                        "capabilities": ["i2c", "spi", "serial", "rpi_connect", "usb_otg"],
                    },
                ],
            },
        ],
    }


@pytest.fixture
def image(tmp_path: Path) -> Path:
    path = tmp_path / "reifeos-0.7.0-raspios-arm64.img.xz"
    path.write_bytes(lzma.compress(b"image" * 1000, format=lzma.FORMAT_XZ))
    return path


def test_manifest_takes_devices_and_customisation_from_the_base_image(image: Path) -> None:
    data = manifest.create_manifest(_official(), BASE_URL, image, "0.7.0", "2026-12-23")

    [entry] = data["os_list"]
    assert entry["name"] == "ReifeOS 0.7.0"
    assert entry["url"] == image.name
    assert entry["init_format"] == "cloudinit-rpi"
    assert entry["devices"] == ["pi5-64bit", "pi4-64bit", "pi3-64bit"]
    assert entry["architecture"] == "armv8"
    assert entry["release_date"] == "2026-12-23"
    # i2c_arm would take GPIO 3 (heater), the buses come from config.txt
    assert entry["capabilities"] == ["rpi_connect"]
    names = [device["name"] for device in data["imager"]["devices"]]
    assert names == ["Raspberry Pi 4", "Raspberry Pi Zero 2 W", "No filtering"]


def test_manifest_checksums_match_the_image(image: Path) -> None:
    data = manifest.create_manifest(_official(), BASE_URL, image, "0.7.0", "2026-12-23")

    [entry] = data["os_list"]
    raw = b"image" * 1000
    assert entry["extract_size"] == len(raw)
    assert entry["extract_sha256"] == hashlib.sha256(raw).hexdigest()
    assert entry["image_download_size"] == image.stat().st_size
    assert entry["image_download_sha256"] == hashlib.sha256(image.read_bytes()).hexdigest()


def test_unknown_base_image_is_an_error(image: Path) -> None:
    with pytest.raises(LookupError, match=r"old-lite\.img\.xz"):
        manifest.create_manifest(
            _official(), "https://example.org/old-lite.img.xz", image, "0.7.0", "2026-12-23"
        )


def test_localize_points_imager_at_the_unpacked_image(image: Path) -> None:
    data = manifest.create_manifest(_official(), BASE_URL, image, "0.7.0", "2026-12-23")
    path = image.with_name("reifeos-0.7.0-raspios-arm64.rpi-imager-manifest")
    manifest.write_json(path, data)

    assert manifest.run_localize(image.parent) == 0
    [entry] = json.loads(path.read_text("utf-8"))["os_list"]
    assert entry["url"] == image.resolve().as_uri()
    # a second run (folder moved, script run again) keeps working
    assert manifest.run_localize(image.parent) == 0
    assert json.loads(path.read_text("utf-8"))["os_list"][0]["url"] == image.resolve().as_uri()


def test_localize_reports_a_missing_image(image: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = manifest.create_manifest(_official(), BASE_URL, image, "0.7.0", "2026-12-23")
    path = image.with_name("reifeos-0.7.0-raspios-arm64.rpi-imager-manifest")
    manifest.write_json(path, data)
    image.unlink()

    assert manifest.run_localize(image.parent) == 1
    assert image.name in capsys.readouterr().err
    assert json.loads(path.read_text("utf-8"))["os_list"][0]["url"] == image.name


def test_localize_without_manifest(tmp_path: Path) -> None:
    assert manifest.run_localize(tmp_path) == 1


def test_publish_points_imager_at_the_release(image: Path) -> None:
    """In a GitHub release the manifest alone is enough (step 5.2)."""
    data = manifest.create_manifest(_official(), BASE_URL, image, "0.7.0", "2026-12-23")
    path = image.with_name("reifeos-0.7.0-raspios-arm64.rpi-imager-manifest")
    manifest.write_json(path, data)
    base = "https://github.com/ThorstenBoettler/ReifeOS/releases/download/v0.7.0/"

    assert manifest.run_publish(image.parent, base) == 0
    [entry] = json.loads(path.read_text("utf-8"))["os_list"]
    assert entry["url"] == base + image.name
    # the downloaded manifest can still be pointed at an image on the PC
    assert manifest.run_localize(image.parent) == 0
    assert json.loads(path.read_text("utf-8"))["os_list"][0]["url"] == image.resolve().as_uri()


def test_publish_wants_https(image: Path) -> None:
    assert manifest.run_publish(image.parent, "http://example.org/") == 1


def _config_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def test_config_txt_matches_the_documented_setup() -> None:
    """The image gets the same buses as the test Pi and the cabinet (docs/einrichtung.md)."""
    image = _config_lines((IMAGE / "config.txt").read_text("utf-8"))
    setup = (REPO / "docs" / "einrichtung.md").read_text("utf-8")
    block = setup[setup.index("dtoverlay=i2c-gpio") : setup.index("EOF", setup.index("[all]"))]
    documented = [line for line in _config_lines(block) if not line.startswith("total_mem")]
    assert image == ["[all]", *documented]
    assert not any("i2c_arm" in line for line in image)  # GPIO 3 is the heater


def test_config_txt_keeps_every_relay_off_from_power_on() -> None:
    config = (IMAGE / "config.txt").read_text("utf-8")
    match = re.search(r"^gpio=([\d,]+)=op,dh$", config, re.MULTILINE)
    assert match is not None
    assert sorted(int(pin) for pin in match[1].split(",")) == sorted(RELAY_PINS.values())


def test_build_installs_in_image_mode() -> None:
    build = (IMAGE / "build.sh").read_text("utf-8")
    assert 'install.sh" --image' in build
    assert '"$repo"/backend/deploy/*' in build


def test_install_starts_nothing_in_image_mode() -> None:
    """In the chroot of the build machine nothing may start and no module may load."""
    install = (DEPLOY / "install.sh").read_text("utf-8")
    assert install.count("--now") == 1
    assert "now=(--now)" in install
    assert re.search(r"if \[\[ \$image -eq 0 \]\]; then\n\s+modprobe", install)
    assert re.search(r"--image\) image=1; start=0 ;;", install)


def test_create_without_the_official_list_fails_cleanly(
    image: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unreachable(*args: object, **kwargs: object) -> None:
        raise OSError("Tunnel connection failed: 403 Forbidden")

    monkeypatch.setattr(manifest.urllib.request, "urlopen", unreachable)
    args = ["--create", str(image), "--base-url", BASE_URL, "--version", "0.7.0"]
    assert manifest.main([*args, "--release-date", "2026-12-23"]) == 1
    assert "403 Forbidden" in capsys.readouterr().err
    assert not list(image.parent.glob("*.rpi-imager-manifest"))


def test_create_writes_the_manifest_beside_the_image(
    image: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response(io.BytesIO):
        def __enter__(self) -> "Response":
            return self

    official = json.dumps(_official()).encode()
    monkeypatch.setattr(manifest.urllib.request, "urlopen", lambda *a, **k: Response(official))
    args = ["--create", str(image), "--base-url", BASE_URL, "--version", "0.7.0"]
    assert manifest.main([*args, "--release-date", "2026-12-23"]) == 0
    path = image.with_name("reifeos-0.7.0-raspios-arm64.rpi-imager-manifest")
    assert json.loads(path.read_text("utf-8"))["os_list"][0]["url"] == image.name


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            "console=serial0,115200 console=tty1 root=PARTUUID=1-02",
            "console=tty1 root=PARTUUID=1-02",
        ),
        ("console=tty1 console=serial0,115200 rootwait", "console=tty1 rootwait"),
        ("console=tty1 root=PARTUUID=1-02", "console=tty1 root=PARTUUID=1-02"),
    ],
)
def test_build_switches_off_the_serial_console(before: str, after: str) -> None:
    """The display needs the UART; the kernel must not write its messages there."""
    build = (IMAGE / "build.sh").read_text("utf-8")
    match = re.search(r"sed -i -E '(s/.+/)' \"\$root/boot/firmware/cmdline.txt\"", build)
    assert match is not None
    done = subprocess.run(
        ["sed", "-E", match[1]], input=before, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == after
