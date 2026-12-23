# SPDX-License-Identifier: GPL-3.0-only
"""The files in ``deploy/`` that the scripts install on the Pi."""

import configparser
import re
from pathlib import Path

DEPLOY = Path(__file__).parents[1] / "deploy"
SCRIPTS = {"deploy.sh", "install.sh"}

WATCHDOG_MAX_S = 15
"""The longest timeout the watchdog of the Raspberry Pi takes (bcm2835_wdt)."""


def _shipped() -> list[str]:
    return sorted(path.name for path in DEPLOY.iterdir() if path.name not in SCRIPTS)


def _systemd_file(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string((DEPLOY / name).read_text("utf-8"))
    return parser


def _seconds(value: str) -> float:
    units = {"": 1, "s": 1, "min": 60}
    match = re.fullmatch(r"(\d+)(s|min|)", value)
    assert match is not None, value
    return int(match[1]) * units[match[2]]


def test_deploy_copies_every_file_and_install_checks_it() -> None:
    """A file that deploy.sh forgets is missing on the Pi, and install.sh stops."""
    deploy = (DEPLOY / "deploy.sh").read_text("utf-8")
    install = (DEPLOY / "install.sh").read_text("utf-8")
    for name in _shipped():
        assert f"$backend/deploy/{name}" in deploy, name
        assert name in install, name


def test_the_journal_survives_a_restart_and_stays_small() -> None:
    """Raspberry Pi OS keeps the journal in memory only (cabinet, 23.12.2026)."""
    journal = _systemd_file("reifeos-journald.conf")["Journal"]
    assert journal["Storage"] == "persistent"
    assert journal["SystemMaxUse"] == "64M"
    install = (DEPLOY / "install.sh").read_text("utf-8")
    # sorts after the system's own drop-ins, so its Storage= wins
    assert "/etc/systemd/journald.conf.d/90-reifeos.conf" in install
    # without the flush journald keeps writing to memory until the next restart, and this
    # boot's journal is lost (cabinet, 23.12.2026)
    assert re.search(r"systemctl restart systemd-journald && journalctl --flush", install)


def test_the_watchdog_restarts_a_hanging_pi() -> None:
    manager = _systemd_file("reifeos-watchdog.conf")["Manager"]
    runtime = _seconds(manager["RuntimeWatchdogSec"])
    assert 0 < runtime <= WATCHDOG_MAX_S
    assert _seconds(manager["RebootWatchdogSec"]) > runtime
    install = (DEPLOY / "install.sh").read_text("utf-8")
    assert "/etc/systemd/system.conf.d/90-reifeos-watchdog.conf" in install


def test_the_portal_points_to_the_hotspot_and_the_service() -> None:
    """In the hotspot every name is the Pi, and port 80 is the service (step 5.1)."""
    from reifeos.config import ApiSettings
    from reifeos.helper.network import HOTSPOT_ADDRESS

    dnsmasq = (DEPLOY / "reifeos-portal-dnsmasq.conf").read_text("utf-8")
    assert f"address=/#/{HOTSPOT_ADDRESS}\n" in dnsmasq
    rule = (DEPLOY / "reifeos-portal.nft").read_text("utf-8")
    port = ApiSettings().port
    assert f"ip daddr {HOTSPOT_ADDRESS} tcp dport 80 redirect to :{port}\n" in rule
    assert f"port = {port}\n" in (DEPLOY / "reifeos.toml").read_text("utf-8")
    unit = _systemd_file("reifeos-portal.service")
    assert unit["Service"]["ExecStart"] == "/usr/sbin/nft -f /etc/reifeos/portal.nft"
    install = (DEPLOY / "install.sh").read_text("utf-8")
    assert '"$CONFIG_DIR/portal.nft"' in install


def test_the_units_start_the_current_version() -> None:
    """The update switches /opt/reifeos/current; the units follow it (step 5.2)."""
    service = (DEPLOY / "reifeos.service").read_text("utf-8")  # keys repeat in both
    assert "\nExecStart=/opt/reifeos/current/bin/reifeos --config " in service
    helper = (DEPLOY / "reifeos-helper.service").read_text("utf-8")
    assert "\nExecStart=/opt/reifeos/current/bin/reifeos-helper --user reifeos\n" in helper
    install = (DEPLOY / "install.sh").read_text("utf-8")
    assert 'ln -sfn "$PREFIX/current/bin/reifeos" /usr/local/bin/reifeos' in install
    assert "/opt/reifeos/venv" not in install.replace("/opt/reifeos/venv der Versionen", "")


def test_install_comes_in_two_parts_for_the_update() -> None:
    install = (DEPLOY / "install.sh").read_text("utf-8")
    assert "--prepare) mode=prepare; start=0 ;;" in install
    assert "--activate) mode=activate; start=0 ;;" in install
    assert 'VENV="$PREFIX/versions/$version"' in install
    # the new environment is complete before anything else changes
    prepared = install.index('info "ReifeOS $version liegt bereit in $VENV (noch nicht aktiv)"')
    assert prepared < install.index("useradd") < install.index("layout switch")
    assert install.index("layout switch") < install.index('install -m 0644 "$here/reifeos.service"')
