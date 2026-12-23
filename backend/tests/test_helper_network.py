# SPDX-License-Identifier: GPL-3.0-only
"""WLAN and hotspot through NetworkManager in the system helper (step 3.5)."""

import json
import stat
from pathlib import Path

import pytest

from fakesystem import FakeSystem
from reifeos.helper.network import (
    CLIENT_PROFILE,
    HOTSPOT_PROFILE,
    SETUP_PROFILE,
    Network,
    client_keyfile,
    hotspot_keyfile,
    setup_keyfile,
    split_terse,
    unescape,
)
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind

DEVICES = (
    "wlan0:wifi:connected:preconfigured\neth0:ethernet:unavailable:\nlo:loopback:connected:lo\n"
)
HOTSPOT_DEVICES = "wlan0:wifi:connected:reifeos-hotspot\neth0:ethernet:connected:Wired\n"
SETUP_DEVICES = "wlan0:wifi:connected:reifeos-setup\neth0:ethernet:unavailable:\n"
OFFLINE_DEVICES = "wlan0:wifi:disconnected:\neth0:ethernet:unavailable:\n"
STATIONS = (
    "Station 3a:01:02:03:04:05 (on wlan0)\n\tinactive time:\t40 ms\nStation 4e:aa (on wlan0)\n"
)
PROFILES = (
    "preconfigured:u-pre:802-11-wireless:yes:0:wlan0\n"
    "reifeos-hotspot:u-hot:802-11-wireless:no:0:\n"
    "Alt:u-alt:802-11-wireless:yes:0:\n"
    "Wired:u-eth:802-3-ethernet:yes:-999:\n"
)
STATUS = ("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")
LIST = ("nmcli", "-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE")
WIFI_LIST = ("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,CHAN,SECURITY", "device", "wifi", "list")
NOW = 1766400000.0


def _profile(fake: FakeSystem, profile_uuid: str, ssid: str, mode: str) -> None:
    show = ("connection", "show", "uuid", profile_uuid)
    fake.on("nmcli", "-g", "802-11-wireless.ssid", *show, stdout=ssid + "\n")
    fake.on("nmcli", "-g", "802-11-wireless.mode", *show, stdout=mode + "\n")


@pytest.fixture
def fake() -> FakeSystem:
    fake = FakeSystem()
    fake.on(*STATUS, stdout=DEVICES)
    fake.on(*LIST, "connection", "show", stdout=PROFILES)
    _profile(fake, "u-pre", "Home\\:Net", "infrastructure")
    _profile(fake, "u-hot", "ReifeOS", "ap")
    _profile(fake, "u-alt", "Alt", "")
    fake.on("nmcli", "-t", "-f", "IP4.ADDRESS", "device", "show", stdout="")
    fake.on(
        "nmcli", "-t", "-f", "IP4.ADDRESS", "device", "show", "wlan0",
        stdout="IP4.ADDRESS[1]:192.168.1.23/24\n",
    )  # fmt: skip
    fake.on(
        "nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no",
        stdout="*:Home\\:Net:78\n :Nachbar:40\n",
    )  # fmt: skip
    fake.on("raspi-config", "nonint", "get_wifi_country", stdout="DE\n")
    fake.on("nmcli", "connection", "load")
    fake.on("nmcli", "radio", "wifi", stdout="enabled\n")
    return fake


@pytest.fixture
def network(fake: FakeSystem, tmp_path: Path) -> Network:
    codes = tmp_path / "iso3166.tab"
    codes.write_text("# codes\nAT\tAustria\nDE\tGermany\n", encoding="utf-8")
    (tmp_path / "nm").mkdir()
    return Network(
        fake,
        connections_dir=tmp_path / "nm",
        result_file=tmp_path / "run" / "change.json",
        scan_file=tmp_path / "run" / "scan.json",
        country_codes=codes,
        clock=lambda: NOW,
        sleep=lambda seconds: None,
        new_uuid=lambda: "uuid-new",
    )


def test_terse_output_is_split_at_unescaped_colons() -> None:
    assert split_terse(r"*:My\:Net:78") == ["*", "My:Net", "78"]
    assert split_terse(r"a\\:b") == ["a\\", "b"]
    assert unescape(r"My\:Net \\ x") == "My:Net \\ x"


def test_client_profile_hides_nothing_on_a_command_line() -> None:
    text = client_keyfile("u-1", "Ab", r"pass word\x", hidden=True)
    assert "id=reifeos-wlan\n" in text
    assert "autoconnect-priority=10\n" in text
    assert "ssid=65;98;\n" in text  # "Ab" as bytes: no character is misread
    assert "hidden=true\n" in text
    assert "psk=pass\\sword\\\\x\n" in text
    assert "[ipv4]\nmethod=auto\n" in text


def test_hotspot_profile_is_like_nmcli_hotspot_on_channel_6() -> None:
    text = hotspot_keyfile("u-2", "ReifeOS", "geheim123")
    assert "mode=ap\n" in text
    assert "band=bg\nchannel=6\n" in text
    assert "autoconnect=false\n" in text
    assert "proto=rsn;\n" in text
    assert "[ipv4]\nmethod=shared\n" in text


def test_status(network: Network) -> None:
    status = network.status({}, []).result
    assert status["wifi"] == {
        "device": "wlan0",
        "state": "connected",
        "connection": "preconfigured",
        "ssid": "Home:Net",
        "signal": 78,
        "addresses": ["192.168.1.23/24"],
        "country": "DE",
    }
    assert status["hotspot"] == {
        "configured": True,
        "active": False,
        "ssid": "ReifeOS",
        "address": "10.42.0.1",
        "open": False,
        "clients": 0,
    }
    assert status["ethernet"] == [{"device": "eth0", "state": "unavailable", "addresses": []}]
    assert status["saved"] == [
        {
            "name": "preconfigured",
            "ssid": "Home:Net",
            "autoconnect": True,
            "priority": 0,
            "active": True,
            "reifeos": False,
        },
        {
            "name": "Alt",
            "ssid": "Alt",
            "autoconnect": True,
            "priority": 0,
            "active": False,
            "reifeos": False,
        },
    ]
    assert status["last_change"] is None


def test_status_while_the_hotspot_runs(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    fake.on(*LIST, "connection", "show", stdout=PROFILES.replace("no:0:\n", "no:0:wlan0\n", 1))
    fake.on("iw", "dev", "wlan0", "station", "dump", stdout="")
    status = network.status({}, []).result
    assert status["hotspot"]["active"] is True
    assert status["hotspot"]["open"] is False
    assert status["hotspot"]["clients"] == 0
    assert status["wifi"]["connection"] == ""
    assert status["wifi"]["ssid"] == ""  # not asked: the Pi is the access point
    assert not fake.ran("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL")


def test_country_from_the_kernel_without_raspi_config(network: Network, fake: FakeSystem) -> None:
    fake.on("raspi-config", missing=True)
    fake.on("iw", "reg", "get", stdout="global\ncountry AT: DFS-ETSI\n")
    assert network.country() == "AT"
    fake.on("iw", missing=True)
    assert network.country() is None


def test_scan_lists_each_network_once_strongest_first(network: Network, fake: FakeSystem) -> None:
    fake.on(
        *WIFI_LIST, "--rescan", "yes",
        stdout=" :Nachbar:40:1:WPA2\n*:Home:70:6:WPA2\n :Home:80:11:WPA2\n :::3:\n :Offen:55:6:\n",
    )  # fmt: skip
    networks = network.scan({}, []).result
    assert networks == [
        {"ssid": "Home", "signal": 80, "channel": 11, "security": "WPA2", "in_use": True},
        {"ssid": "Offen", "signal": 55, "channel": 6, "security": None, "in_use": False},
        {"ssid": "Nachbar", "signal": 40, "channel": 1, "security": "WPA2", "in_use": False},
    ]


def test_a_wlan_named_with_emojis(network: Network, fake: FakeSystem, tmp_path: Path) -> None:
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :🏡🍺🥃:64:6:WPA2\n")
    assert [n["ssid"] for n in network.scan({}, []).result] == ["🏡🍺🥃"]
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", CLIENT_PROFILE)
    network.connect({"ssid": "🏡🍺🥃", "password": "geheim123", "country": "DE"}, [])
    text = (tmp_path / "nm" / "reifeos-wlan.nmconnection").read_text(encoding="utf-8")
    assert "ssid=240;159;143;161;240;159;141;186;240;159;165;131;\n" in text


def test_scan_takes_the_last_results_if_a_new_scan_is_refused(
    network: Network, fake: FakeSystem
) -> None:
    fake.on(*WIFI_LIST, "--rescan", "yes", returncode=1, stderr="Error: Scanning not allowed")
    fake.on(*WIFI_LIST, "--rescan", "no", stdout=" :Home:70:6:WPA2\n")
    assert [n["ssid"] for n in network.scan({}, []).result] == ["Home"]


def test_no_scan_while_the_hotspot_runs(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    with pytest.raises(HelperError, match="Hotspot") as error:
        network.scan({}, [])
    assert error.value.kind is Kind.CONFLICT


def test_without_wlan(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout="eth0:ethernet:connected:Wired\n")
    assert network.status({}, []).result["wifi"] is None
    with pytest.raises(HelperError, match="kein WLAN"):
        network.scan({}, [])


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"ssid": "", "password": "geheim123", "country": "DE"}, "1 bis 32"),
        ({"ssid": "x" * 33, "password": "geheim123", "country": "DE"}, "1 bis 32"),
        ({"ssid": "Home", "password": "kurz", "country": "DE"}, "8 bis 63"),
        ({"ssid": "Home", "password": "Grüße123", "country": "DE"}, "Umlaute"),
        ({"ssid": "Home", "password": "geheim123", "country": "de"}, "zwei Großbuchstaben"),
        ({"ssid": "Home", "password": "geheim123", "country": "XX"}, "kein Ländercode"),
        ({"ssid": "Home", "password": "geheim123", "country": "DE", "hidden": 1}, "true oder"),
        ({"password": "geheim123", "country": "DE"}, "WLAN-Name fehlt"),
    ],
)
def test_connect_checks_everything_first(
    network: Network, fake: FakeSystem, args: dict[str, object], message: str
) -> None:
    with pytest.raises(InvalidRequestError, match=message):
        network.connect(args, [])
    assert not fake.ran("nmcli", "connection", "load")


def test_connect_writes_the_profile_then_switches(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", CLIENT_PROFILE)
    outcome = network.connect({"ssid": "Werkstatt", "password": "geheim 123", "country": "DE"}, [])
    assert outcome.result == {"profile": CLIENT_PROFILE, "switching": True}
    path = tmp_path / "nm" / "reifeos-wlan.nmconnection"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = path.read_text(encoding="utf-8")
    assert "uuid=uuid-new\n" in text
    assert "psk=geheim\\s123\n" in text
    assert fake.ran("nmcli", "connection", "load") == [["nmcli", "connection", "load", str(path)]]
    assert not fake.ran("raspi-config", "nonint", "do_wifi_country")  # already DE
    assert not fake.ran("nmcli", "--wait")  # not before the answer
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "--wait", "45", "connection", "up") == [
        ["nmcli", "--wait", "45", "connection", "up", "id", CLIENT_PROFILE, "ifname", "wlan0"]
    ]
    change = json.loads((tmp_path / "run" / "change.json").read_text(encoding="utf-8"))
    assert change == {
        "action": "wifi",
        "target": "Werkstatt",
        "ok": True,
        "message": "Verbunden mit „Werkstatt“.",
        "at": int(NOW),
    }
    assert network.status({}, []).result["last_change"] == change


def test_connect_sets_the_country_first(network: Network, fake: FakeSystem) -> None:
    fake.on("raspi-config", "nonint", "do_wifi_country", "AT")
    network.connect({"ssid": "Home", "password": "geheim123", "country": "AT"}, [])
    assert fake.ran("raspi-config", "nonint", "do_wifi_country") == [
        ["raspi-config", "nonint", "do_wifi_country", "AT"]
    ]


def test_a_failed_connection_brings_the_one_before_back(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    path = tmp_path / "nm" / "reifeos-wlan.nmconnection"
    before = client_keyfile("uuid-old", "Alt", "altes-passwort", hidden=False)
    path.write_text(before, encoding="utf-8")
    fake.on(
        "nmcli", "--wait", "45", "connection", "up", "id", CLIENT_PROFILE,
        returncode=4,
        stderr="Error: Connection activation failed: Secrets were required, but not provided.",
    )  # fmt: skip
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", "preconfigured")
    outcome = network.connect({"ssid": "Neu", "password": "falsch123", "country": "DE"}, [])
    assert "uuid=uuid-old\n" in path.read_text(encoding="utf-8")  # the profile keeps its id
    assert outcome.after is not None
    outcome.after()
    assert path.read_text(encoding="utf-8") == before
    change = network.last_change()
    assert change is not None
    assert change["ok"] is False
    assert change["message"] == "Das WLAN-Passwort stimmt nicht. Zurück auf „preconfigured“."


def test_a_failed_first_connection_removes_the_profile(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    fake.on(
        "nmcli", "--wait", "45", "connection", "up", "id", CLIENT_PROFILE,
        returncode=10, stderr="Error: No network with SSID 'Fern' found.",
    )  # fmt: skip
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", "preconfigured", returncode=4)
    fake.on("nmcli", "connection", "delete", "id", CLIENT_PROFILE)
    outcome = network.connect({"ssid": "Fern", "password": "geheim123", "country": "DE"}, [])
    assert outcome.after is not None
    outcome.after()
    assert not (tmp_path / "nm" / "reifeos-wlan.nmconnection").exists()
    change = network.last_change()
    assert change is not None
    assert change["message"] == "Das WLAN „Fern“ ist nicht in Reichweite."


def test_forget_a_saved_wlan(network: Network, fake: FakeSystem) -> None:
    fake.on("nmcli", "connection", "delete", "uuid", "u-alt")
    assert network.forget({"name": "Alt"}, []).result == {"name": "Alt"}
    assert fake.ran("nmcli", "connection", "delete") == [
        ["nmcli", "connection", "delete", "uuid", "u-alt"]
    ]


def test_forget_refuses_the_wlan_in_use_and_the_hotspot(network: Network) -> None:
    with pytest.raises(HelperError, match="gerade verbunden") as error:
        network.forget({"name": "preconfigured"}, [])
    assert error.value.kind is Kind.CONFLICT
    with pytest.raises(InvalidRequestError, match="nicht gespeichert"):
        network.forget({"name": HOTSPOT_PROFILE}, [])


def test_configure_the_hotspot(network: Network, fake: FakeSystem, tmp_path: Path) -> None:
    outcome = network.configure_hotspot({"ssid": "Reifeschrank", "password": "geheim123"}, [])
    assert outcome.result == {"ssid": "Reifeschrank", "active": False}
    assert outcome.after is None
    text = (tmp_path / "nm" / "reifeos-hotspot.nmconnection").read_text(encoding="utf-8")
    assert "mode=ap\n" in text


def test_a_running_hotspot_takes_the_new_password_at_once(
    network: Network, fake: FakeSystem
) -> None:
    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)
    outcome = network.configure_hotspot({"ssid": "Reifeschrank", "password": "geheim123"}, [])
    assert outcome.result["active"] is True
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)


def test_start_and_stop_the_hotspot(network: Network, fake: FakeSystem) -> None:
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)
    outcome = network.start_hotspot({}, [])
    assert outcome.result == {"switching": True, "address": "10.42.0.1"}
    assert outcome.after is not None
    outcome.after()
    change = network.last_change()
    assert change is not None
    assert change["message"] == "Hotspot läuft, Adresse 10.42.0.1."
    assert network.stop_hotspot({}, []).result == {"switching": False}  # it does not run

    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    assert network.start_hotspot({}, []).result == {"switching": False, "address": "10.42.0.1"}
    fake.on("nmcli", "connection", "down", "id", HOTSPOT_PROFILE)
    stop = network.stop_hotspot({}, [])
    assert stop.result == {"switching": True}
    assert stop.after is not None
    stop.after()
    assert fake.ran("nmcli", "connection", "down")


def test_a_hotspot_that_does_not_start_gives_the_wlan_back(
    network: Network, fake: FakeSystem
) -> None:
    failed = "Error: Connection activation failed: IP configuration could not be reserved"
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE, returncode=4,
            stderr=failed)  # fmt: skip
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", "preconfigured")
    outcome = network.start_hotspot({}, [])
    assert outcome.after is not None
    outcome.after()
    change = network.last_change()
    assert change is not None
    assert change["ok"] is False
    assert change["message"] == (
        "NetworkManager meldet: Connection activation failed: IP configuration could not be "
        "reserved. Zurück auf „preconfigured“."
    )


def test_no_hotspot_without_its_profile(network: Network, fake: FakeSystem) -> None:
    fake.on(*LIST, "connection", "show", stdout="preconfigured:u-pre:802-11-wireless:yes:0:wlan0\n")
    with pytest.raises(HelperError, match="nicht eingerichtet") as error:
        network.start_hotspot({}, [])
    assert error.value.kind is Kind.CONFLICT


def test_without_networkmanager(network: Network, fake: FakeSystem) -> None:
    fake.on("nmcli", missing=True)
    with pytest.raises(HelperError, match="NetworkManager installiert"):
        network.status({}, [])


def test_setup_profile_is_an_open_hotspot() -> None:
    text = setup_keyfile("u-1")
    assert "id=reifeos-setup\n" in text
    assert "mode=ap\n" in text
    assert "autoconnect=false\n" in text
    assert "method=shared\n" in text
    assert "wifi-security" not in text and "psk" not in text
    ssid = "".join(f"{byte};" for byte in b"ReifeOS-Einrichtung")
    assert f"ssid={ssid}\n" in text


def test_status_with_the_setup_hotspot(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=SETUP_DEVICES)
    fake.on("iw", "dev", "wlan0", "station", "dump", stdout=STATIONS)
    hotspot = network.status({}, []).result["hotspot"]
    assert hotspot["active"] is True
    assert hotspot["open"] is True
    assert hotspot["clients"] == 2
    assert hotspot["ssid"] == "ReifeOS"  # the one set up for later stays as it is


def test_status_counts_no_clients_without_hotspot(network: Network, fake: FakeSystem) -> None:
    hotspot = network.status({}, []).result["hotspot"]
    assert hotspot == hotspot | {"active": False, "open": False, "clients": 0}
    assert not fake.ran("iw")


def test_clients_unknown_without_iw(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    fake.on("iw", missing=True)
    assert network.status({}, []).result["hotspot"]["clients"] is None


def test_in_the_hotspot_the_last_search_stands_in(network: Network, fake: FakeSystem) -> None:
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout="*:Home:70:6:WPA2\n :Nachbar:40:1:WPA2\n")
    before = network.scan({}, []).result
    assert before[0] == {"ssid": "Home", "signal": 70, "channel": 6, "security": "WPA2",
                         "in_use": True}  # fmt: skip
    fake.on(*STATUS, stdout=SETUP_DEVICES)
    fake.on(*WIFI_LIST, "--rescan", "yes", returncode=1, stderr="Error: not allowed in AP mode")
    during = network.scan({}, []).result
    assert [n["ssid"] for n in during] == ["Home", "Nachbar"]
    assert not any(n["in_use"] for n in during)  # the Pi is not in any of them now


def test_fallback_opens_the_setup_hotspot(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on("raspi-config", "nonint", "get_wifi_country", stdout="")
    fake.on("iw", "reg", "get", stdout="global\ncountry 00: DFS-UNSET\n")
    fake.on("raspi-config", "nonint", "do_wifi_country", "DE")
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :Home:70:6:WPA2\n")
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", SETUP_PROFILE)

    outcome = network.fallback_hotspot({"open": True}, [])

    assert outcome.result == {"switching": True, "address": "10.42.0.1",
                              "ssid": "ReifeOS-Einrichtung"}  # fmt: skip
    assert fake.ran("raspi-config", "nonint", "do_wifi_country", "DE")  # switches WLAN on
    path = tmp_path / "nm" / "reifeos-setup.nmconnection"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text(encoding="utf-8") == setup_keyfile("uuid-new")
    assert not fake.ran("nmcli", "--wait")  # switched only after the answer
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "--wait", "45", "connection", "up", "id", SETUP_PROFILE)
    change = network.last_change()
    assert change is not None
    assert change["ok"] is True
    # the search from before the switch is what the hotspot can show
    fake.on(*STATUS, stdout=SETUP_DEVICES)
    assert [n["ssid"] for n in network.scan({}, []).result] == ["Home"]


def test_fallback_keeps_a_country_that_is_set(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout="")
    network.fallback_hotspot({"open": True}, [])
    assert not fake.ran("raspi-config", "nonint", "do_wifi_country")


UNAVAILABLE_DEVICES = "wlan0:wifi:unavailable:\neth0:ethernet:unavailable:\n"


def _wifi_off(fake: FakeSystem, *, comes_on: bool = True) -> None:
    """The WLAN of a fresh card written without WLAN: rfkill, "WIFI disabled"."""
    fake.on(*STATUS, stdout=UNAVAILABLE_DEVICES)
    fake.on("nmcli", "radio", "wifi", stdout="disabled\n")

    def switch_on(command: list[str]) -> None:
        fake.on("nmcli", "radio", "wifi", stdout="enabled\n")
        if comes_on:
            fake.on(*STATUS, stdout=OFFLINE_DEVICES)

    fake.on("nmcli", "radio", "wifi", "on", effect=switch_on)


def test_fallback_switches_on_a_wlan_that_is_off(network: Network, fake: FakeSystem) -> None:
    # the country is set (Raspberry Pi Imager), the WLAN is off all the same
    _wifi_off(fake)
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :Home:70:6:WPA2\n")
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", SETUP_PROFILE)

    outcome = network.fallback_hotspot({"open": True}, [])

    assert not fake.ran("raspi-config", "nonint", "do_wifi_country")
    on = fake.calls.index(["nmcli", "radio", "wifi", "on"])
    search = next(i for i, call in enumerate(fake.calls) if call[:5] == list(WIFI_LIST[:5]))
    assert on < search  # searched with the WLAN on
    assert outcome.after is not None
    outcome.after()
    change = network.last_change()
    assert change is not None
    assert change["ok"] is True
    assert len(fake.ran("nmcli", "radio", "wifi", "on")) == 1  # once is enough


def test_a_wlan_that_stays_unavailable_is_tried_all_the_same(
    network: Network, fake: FakeSystem
) -> None:
    _wifi_off(fake, comes_on=False)
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE, returncode=10,
            stderr="Error: Connection activation failed: device is not available")  # fmt: skip
    outcome = network.start_hotspot({}, [])
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "radio", "wifi", "on")
    assert fake.ran("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)
    change = network.last_change()
    assert change is not None
    assert change["ok"] is False


def test_a_wlan_that_cannot_be_switched_on_is_reported(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    _wifi_off(fake)
    fake.on("nmcli", "radio", "wifi", "on", returncode=1, stderr="Error: not authorized")
    fake.on("nmcli", "connection", "delete", "id", CLIENT_PROFILE)
    outcome = network.connect({"ssid": "Home", "password": "geheim123", "country": "DE"}, [])
    assert outcome.after is not None
    outcome.after()
    assert not fake.ran("nmcli", "--wait")
    change = network.last_change()
    assert change is not None
    assert change["ok"] is False
    assert change["message"].startswith("Das WLAN lässt sich nicht einschalten")
    assert not (tmp_path / "nm" / "reifeos-wlan.nmconnection").exists()  # undone


def test_emergency_hotspot_needs_one_set_up(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on(*LIST, "connection", "show", stdout="preconfigured:u-pre:802-11-wireless:yes:0:\n")
    with pytest.raises(HelperError, match="nicht eingerichtet") as error:
        network.fallback_hotspot({"open": False}, [])
    assert error.value.kind is Kind.CONFLICT


def test_emergency_hotspot_is_the_one_set_up(
    network: Network, fake: FakeSystem, tmp_path: Path
) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout="")
    fake.on("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)
    outcome = network.fallback_hotspot({}, [])
    assert outcome.result["ssid"] == "ReifeOS"
    assert not (tmp_path / "nm" / "reifeos-setup.nmconnection").exists()
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "--wait", "45", "connection", "up", "id", HOTSPOT_PROFILE)


def test_no_fallback_while_a_hotspot_runs(network: Network, fake: FakeSystem) -> None:
    for devices in (HOTSPOT_DEVICES, SETUP_DEVICES):
        fake.on(*STATUS, stdout=devices)
        outcome = network.fallback_hotspot({"open": True}, [])
        assert outcome.result == {"switching": False, "address": "10.42.0.1"}
        assert outcome.after is None


def test_fallback_checks_its_argument(network: Network) -> None:
    with pytest.raises(InvalidRequestError):
        network.fallback_hotspot({"open": "ja"}, [])


def test_stop_also_ends_the_setup_hotspot(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=SETUP_DEVICES)
    fake.on("nmcli", "connection", "down", "id", SETUP_PROFILE)
    stop = network.stop_hotspot({}, [])
    assert stop.result == {"switching": True}
    assert stop.after is not None
    stop.after()
    assert fake.ran("nmcli", "connection", "down", "id", SETUP_PROFILE)


def test_retry_leaves_the_hotspot_for_a_known_wlan_in_reach(
    network: Network, fake: FakeSystem
) -> None:
    fake.on(*STATUS, stdout=HOTSPOT_DEVICES)
    outcome = network.retry_wifi({}, [])
    assert outcome.result == {"switching": True}
    assert not fake.ran("nmcli", "connection", "down")  # only after the answer

    def down(command: list[str]) -> None:
        fake.on(*STATUS, stdout=OFFLINE_DEVICES)

    fake.on("nmcli", "connection", "down", "id", HOTSPOT_PROFILE, effect=down)
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :Alt:60:1:WPA2\n :Fremd:90:6:WPA2\n")
    fake.on("nmcli", "--wait", "45", "connection", "up", "uuid", "u-alt")
    assert outcome.after is not None
    outcome.after()
    assert fake.ran("nmcli", "connection", "down", "id", HOTSPOT_PROFILE)
    assert fake.ran("nmcli", "--wait", "45", "connection", "up", "uuid", "u-alt")
    assert not fake.ran(
        "nmcli", "--wait", "45", "connection", "up", "uuid", "u-pre"
    )  # not in reach
    change = network.last_change()
    assert change is not None
    assert change["ok"] is True
    assert change["message"] == "Verbunden mit „Alt“."


def test_retry_tries_the_known_wlans_by_priority(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on(
        *LIST, "connection", "show",
        stdout="preconfigured:u-pre:802-11-wireless:yes:0:\nAlt:u-alt:802-11-wireless:yes:5:\n",
    )  # fmt: skip
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :Alt:60:1:WPA2\n :Home\\:Net:50:6:WPA2\n")
    fake.on("nmcli", "--wait", "45", "connection", "up", "uuid", "u-alt", returncode=4,
            stderr="Error: Secrets were required")  # fmt: skip
    fake.on("nmcli", "--wait", "45", "connection", "up", "uuid", "u-pre")
    outcome = network.retry_wifi({}, [])
    assert outcome.after is not None
    outcome.after()
    ups = [c[-3] for c in fake.ran("nmcli", "--wait", "45", "connection", "up", "uuid")]
    assert ups == ["u-alt", "u-pre"]
    assert not fake.ran("nmcli", "connection", "down")  # there was no hotspot
    change = network.last_change()
    assert change is not None
    assert change["message"] == "Verbunden mit „Home:Net“."


def test_retry_without_a_known_wlan_in_reach(network: Network, fake: FakeSystem) -> None:
    fake.on(*STATUS, stdout=OFFLINE_DEVICES)
    fake.on(*WIFI_LIST, "--rescan", "yes", stdout=" :Fremd:90:6:WPA2\n")
    outcome = network.retry_wifi({}, [])
    assert outcome.after is not None
    outcome.after()
    assert not fake.ran("nmcli", "--wait")
    change = network.last_change()
    assert change is not None
    assert change == change | {"ok": False, "message": "Kein bekanntes WLAN in Reichweite."}
