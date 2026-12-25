# SPDX-License-Identifier: GPL-3.0-only
"""A running system helper in front of a fake system, for the tests of the API (3.5)."""

import contextlib
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from fakesystem import FakeSystem
from reifeos.helper.backup import BackupStore
from reifeos.helper.client import HelperClient
from reifeos.helper.hardware import HardwareConfig
from reifeos.helper.journal import Journal
from reifeos.helper.network import Network
from reifeos.helper.restore import Restorer
from reifeos.helper.server import Helper, actions
from reifeos.helper.timedate import Clock
from reifeos.helper.update import Updater
from reifeos.update.layout import Layout

NOW = 1766400000.0
DEVICES = "wlan0:wifi:connected:preconfigured\neth0:ethernet:connected:Wired\n"
HOTSPOT_DEVICES = "wlan0:wifi:connected:reifeos-hotspot\neth0:ethernet:connected:Wired\n"
PROFILES = (
    "preconfigured:u-pre:802-11-wireless:yes:0:wlan0\n"
    "reifeos-hotspot:u-hot:802-11-wireless:no:0:\n"
    "Wired:u-eth:802-3-ethernet:yes:-999:eth0\n"
)
STATUS = ("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")
TIMEDATE = "Timezone=Europe/Berlin\nNTP=yes\nNTPSynchronized=no\n"
CONFIG = """\
data_dir = "/var/lib/reifeos"

[hardware]
backend = "raspberry_pi"
sensor_type = "sht3x"             # Sensor im Schrank
# sensor_address = 0x44
external_sensor_type = "sht3x"    # zweiter Sensor
external_sensor = false   # zweiter Klimasensor
meat_probes = 0           # Fleischfühler an Kanal 1 bis N

[api]
port = 8080
"""


def networkmanager(fake: FakeSystem) -> FakeSystem:
    """NetworkManager with the Pi in its WLAN ``Home`` and a hotspot set up."""
    fake.on(*STATUS, stdout=DEVICES)
    fake.on(
        "nmcli", "-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE",
        "connection", "show", stdout=PROFILES,
    )  # fmt: skip
    for profile_uuid, ssid, mode in (
        ("u-pre", "Home", "infrastructure"),
        ("u-hot", "ReifeOS", "ap"),
    ):
        show = ("connection", "show", "uuid", profile_uuid)
        fake.on("nmcli", "-g", "802-11-wireless.ssid", *show, stdout=ssid + "\n")
        fake.on("nmcli", "-g", "802-11-wireless.mode", *show, stdout=mode + "\n")
    fake.on(
        "nmcli", "-t", "-f", "IP4.ADDRESS", "device", "show", stdout="IP4.ADDRESS[1]:10.0.0.9/24"
    )
    fake.on(
        "nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL", "device", "wifi", "list",
        stdout="*:Home:66\n",
    )  # fmt: skip
    fake.on(
        "nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,CHAN,SECURITY", "device", "wifi", "list",
        stdout="*:Home:66:6:WPA2\n :Werkstatt:51:11:WPA2\n",
    )  # fmt: skip
    fake.on("nmcli", "connection", "load")
    fake.on("nmcli", "--wait")
    fake.on("nmcli", "radio", "wifi", stdout="enabled\n")
    fake.on("raspi-config", "nonint", "get_wifi_country", stdout="DE\n")
    fake.on("timedatectl", "show", stdout=TIMEDATE)
    fake.on("timedatectl", "set-ntp").on("timedatectl", "set-time")
    fake.on("timedatectl", "set-timezone")
    fake.on("systemctl").on("journalctl")
    fake.on("mount").on("umount")
    fake.on("systemctl", "is-active", returncode=3)  # no update running
    fake.on("systemd-run")
    return fake


def installed(prefix: Path, *versions: str) -> Layout:
    """``/opt/reifeos`` with these versions, the last one current."""
    layout = Layout(prefix)
    for version in versions:
        program = layout.version_dir(version) / "bin" / "reifeos"
        program.parent.mkdir(parents=True)
        program.write_text("#!/bin/sh\n", encoding="utf-8")
    if versions:
        layout.switch(versions[-1])
    return layout


@dataclass
class RunningHelper:
    helper: Helper
    client: HelperClient
    fake: FakeSystem
    share: Path
    """Stands in for the mounted share."""
    smb_mounts: list[tuple[str, bytes]]
    """Source and options of each SMB share mounted."""
    connections: Path
    config: Path
    """Stands in for /etc/reifeos/reifeos.toml."""


@contextlib.contextmanager
def running_helper(socket_dir: Path, tmp_path: Path) -> Iterator[RunningHelper]:
    fake = networkmanager(FakeSystem())
    share = tmp_path / "share"
    smb_mounts: list[tuple[str, bytes]] = []
    connections = tmp_path / "system-connections"
    zones = tmp_path / "zoneinfo"
    for path in (share, connections, zones / "Europe"):
        path.mkdir(parents=True)
    (zones / "Europe" / "Berlin").write_bytes(b"TZif")
    config = tmp_path / "etc" / "reifeos.toml"
    config.parent.mkdir()
    config.write_text(CONFIG, encoding="utf-8")
    codes = tmp_path / "iso3166.tab"
    codes.write_text("DE\tGermany\nAT\tAustria\n", encoding="utf-8")
    layout = installed(tmp_path / "opt", "0.8.0")
    table = actions(
        Network(
            fake,
            connections_dir=connections,
            result_file=tmp_path / "network-change.json",
            scan_file=tmp_path / "wifi-scan.json",
            country_codes=codes,
            clock=lambda: NOW,
            sleep=lambda seconds: None,
        ),
        Clock(fake, zoneinfo_dir=zones, clock=lambda: NOW, sleep=lambda seconds: None),
        BackupStore(
            fake,
            mount_dir=share,
            smb_mount=lambda source, target, flags, data: smb_mounts.append((source, data)),
            smb_resolve=lambda host: ["192.168.1.10"],
        ),
        HardwareConfig(
            fake,
            config_file=config,
            result_file=tmp_path / "hardware-change.json",
            clock=lambda: NOW,
            sleep=lambda seconds: None,
        ),
        Journal(fake),
        Updater(fake, layout=layout, prefix=layout.version_dir("0.8.0"), config_file=config),
        Restorer(fake, prefix=layout.version_dir("0.8.0"), config_file=config),
    )
    helper = Helper(table, allowed_uids=None, idle_s=60.0, change_wait_s=0.5, poll_s=0.02)
    path = socket_dir / "helper.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(8)
    thread = threading.Thread(target=helper.serve, args=(listener,), daemon=True)
    thread.start()
    try:
        yield RunningHelper(
            helper,
            HelperClient(str(path), timeout_s=10.0),
            fake,
            share,
            smb_mounts,
            connections,
            config,
        )
    finally:
        helper.stop()
        thread.join(timeout=10)
        listener.close()
