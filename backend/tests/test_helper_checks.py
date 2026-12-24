# SPDX-License-Identifier: GPL-3.0-only
"""The argument checks of the system helper (step 3.5)."""

from pathlib import Path

import pytest

from reifeos.helper import checks
from reifeos.helper.protocol import InvalidRequestError


@pytest.mark.parametrize(
    "share",
    ["192.168.1.10:/volume1/backup", "nas.fritz.box:/srv/nfs/Reife Schrank", "[fd00::1]:/b"],
)
def test_good_shares(share: str) -> None:
    assert checks.share(share) == share


@pytest.mark.parametrize(
    "share",
    ["192.168.1.10", "nas:backup", "-o:/x", ":/x", "nas:/a,b", "nas:/a\nb", 5, "nas.:/x"],
)
def test_bad_shares(share: object) -> None:
    with pytest.raises(InvalidRequestError):
        checks.share(share)


def test_mount_options_come_from_a_fixed_list() -> None:
    assert checks.mount_options("soft, nosuid,nodev,,vers=4.1,timeo=50") == [
        "soft",
        "nosuid",
        "nodev",
        "vers=4.1",
        "timeo=50",
    ]
    assert checks.mount_options("") == []
    for bad, message in [
        ("exec", "nicht erlaubt"),
        ("suid", "nicht erlaubt"),
        ("loop", "nicht erlaubt"),
        ("vers=2", "kann sein"),
        ("timeo=0", "Zahl von 1"),
        ("port=x", "Zahl"),
        ("uid=0", "nicht erlaubt"),
    ]:
        with pytest.raises(InvalidRequestError, match=message):
            checks.mount_options(bad)


@pytest.mark.parametrize(
    ("share", "stored"),
    [
        ("//192.168.1.10/backup", "//192.168.1.10/backup"),
        ("//fritz.box/fritz.nas/Reife Schrank/", "//fritz.box/fritz.nas/Reife Schrank"),
        (r"\\NAS\Backup$\Käse", "//NAS/Backup$/Käse"),
        (" smb://nas.local/backup ", "//nas.local/backup"),
    ],
)
def test_good_smb_shares(share: str, stored: str) -> None:
    assert checks.smb_share(share) == stored


@pytest.mark.parametrize(
    "share",
    [
        "nas:/volume1/backup",
        "nas/backup",
        "//nas",
        "//nas/",
        "///backup",
        "//-o/backup",
        "//nas/a,uid=0",
        "//nas/a/../b",
        "//nas//b",
        "//nas/a\nb",
        "//me:pw@nas/backup",
        "http://nas/backup",
        5,
    ],
)
def test_bad_smb_shares(share: object) -> None:
    with pytest.raises(InvalidRequestError, match=r"SMB-Freigabe"):
        checks.smb_share(share)


def test_smb_login() -> None:
    assert checks.smb_user(" reifeos ") == "reifeos"
    assert checks.smb_user("FIRMA\\reifeos") == "FIRMA\\reifeos"
    for bad in ("", "a,vers=1.0", "a\nb", "\\x", "x\\", "a\\b\\c", "x" * 129, None):
        with pytest.raises(InvalidRequestError, match="Benutzer"):
            checks.smb_user(bad)
    assert checks.smb_password(' a,b"=ü ') == ' a,b"=ü '
    assert checks.smb_password("") == ""
    for bad in ("a\nb", "a\x00", "x" * 257, None):
        with pytest.raises(InvalidRequestError, match="Passwort"):
            checks.smb_password(bad)


def test_smb_options_come_from_a_list_of_their_own() -> None:
    assert checks.smb_options("soft, vers=3.0,noserverino") == ["soft", "vers=3.0", "noserverino"]
    for bad in ("nolock", "vers=1.0", "guest", "credentials=/etc/x", "ip=1.2.3.4", "sec=none"):
        with pytest.raises(InvalidRequestError):
            checks.smb_options(bad)
    assert [checks.protocol(name) for name in ("nfs", "smb")] == ["nfs", "smb"]
    with pytest.raises(InvalidRequestError, match="nfs oder smb"):
        checks.protocol("ftp")


@pytest.mark.parametrize("name", ["ReifeOS", "reifeos-test", "Pi.Ager_2"])
def test_good_backup_names(name: str) -> None:
    assert checks.backup_name(name) == name


@pytest.mark.parametrize("name", ["", ".hidden", "a/b", "../x", "x" * 65, "Schrank ä"])
def test_bad_backup_names(name: str) -> None:
    with pytest.raises(InvalidRequestError):
        checks.backup_name(name)


def test_keep() -> None:
    assert checks.keep(3) == 3
    for bad in (0, 101, True, "3", 2.0):
        with pytest.raises(InvalidRequestError, match="1 bis 100"):
            checks.keep(bad)


def test_wifi_password_may_be_the_key_itself() -> None:
    key = "0123456789abcdef" * 4
    assert checks.wifi_password(key) == key
    with pytest.raises(InvalidRequestError, match="8 bis 63"):
        checks.wifi_password("x" * 64)


def test_ssid_without_control_characters() -> None:
    assert checks.ssid("Fritz!Box 7590 ÄÖ") == "Fritz!Box 7590 ÄÖ"
    with pytest.raises(InvalidRequestError, match="Steuerzeichen"):
        checks.ssid("a\tb")
    with pytest.raises(InvalidRequestError, match="1 bis 32"):
        checks.ssid("ä" * 17)  # 34 bytes


def test_country_without_a_list() -> None:
    assert checks.country("ZZ", Path("/nonexistent/iso3166.tab")) == "ZZ"
