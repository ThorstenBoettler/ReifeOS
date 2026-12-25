# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager), Commit 9caf293,
# Dateien var/sudowebscript.sh (nm_set_pw_ssid) und usr/local/bin/setup_pi-ager-ap.sh.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""WLAN and hotspot through NetworkManager (step 3.5).

Like Pi-Ager, ReifeOS keeps its own connection profiles in NetworkManager and leaves the
others alone (the one Raspberry Pi Imager set up, for example):

* ``reifeos-wlan``: the WLAN chosen in ReifeOS, preferred over the others
  (``autoconnect-priority`` 10). Choosing another WLAN replaces it.
* ``reifeos-hotspot``: the Pi's own WLAN (access point) with address 10.42.0.1, only on
  request. It does not start by itself, so a restart always brings back the normal WLAN.
* ``reifeos-setup``: an open hotspot "ReifeOS-Einrichtung" for the first start (step 5.1),
  started by the service when the Pi has no network and no password is set yet. Later
  the service starts ``reifeos-hotspot`` instead, if one is set up (emergency hotspot).
  NetworkManager can not search for WLANs while a hotspot runs, so the last search is
  kept in a file and shown in the meantime.

The profiles are written as NetworkManager key files (``/etc/NetworkManager/
system-connections``, mode 0600) and loaded with ``nmcli``: that way no password shows
up on a command line.

Differences to Pi-Ager: Pi-Ager runs its hotspot all the time on a second, virtual
interface ``wlan1`` beside the WLAN, which needs scripts at boot and a watchdog because
the chip only manages both on one channel. ReifeOS uses ``wlan0`` for one or the other:
while the hotspot runs, the Pi is not in the normal WLAN. Switching answers first and
switches a second later; if the new WLAN or the hotspot does not come up within 45 s,
the one before comes back (Pi-Ager deleted the new profile and stayed offline). The
result shows up in the status (``last_change``). The WLAN password may also be the
64-digit key; the country is checked against the ISO list.
"""

import contextlib
import json
import logging
import os
import re
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from reifeos.helper import checks
from reifeos.helper.base import Completed, MissingProgramError, Outcome, Runner, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError, Kind

logger = logging.getLogger(__name__)

WLAN_DEVICE: Final = "wlan0"
CLIENT_PROFILE: Final = "reifeos-wlan"
HOTSPOT_PROFILE: Final = "reifeos-hotspot"
SETUP_PROFILE: Final = "reifeos-setup"
SETUP_SSID: Final = "ReifeOS-Einrichtung"
HOTSPOTS: Final = (HOTSPOT_PROFILE, SETUP_PROFILE)
DEFAULT_COUNTRY: Final = "DE"
"""For the first start: without a country, Raspberry Pi OS keeps the WLAN switched off."""
CLIENT_PRIORITY: Final = 10
HOTSPOT_ADDRESS: Final = "10.42.0.1"
"""NetworkManager's address for a shared connection."""
HOTSPOT_CHANNEL: Final = 6
"""2.4 GHz, as in Pi-Ager: the Zero 2 W has no 5 GHz."""
CONNECTIONS_DIR: Final = Path("/etc/NetworkManager/system-connections")
RESULT_FILE: Final = Path("/run/reifeos-helper/network-change.json")
SCAN_FILE: Final = Path("/run/reifeos-helper/wifi-scan.json")
CONNECT_WAIT_S: Final = 45
SWITCH_DELAY_S: Final = 1.0
"""Time for the answer to reach the browser before the WLAN switches."""
RESCAN_DELAY_S: Final = 3.0
"""After the hotspot, NetworkManager needs a moment before it can search."""
RADIO_WAIT_S: Final = 20
"""After the WLAN is switched on, wlan0 needs a few seconds before it takes a connection."""


def unescape(value: str) -> str:
    r"""A value of ``nmcli -g`` with ``\:`` and ``\\`` back as ``:`` and ``\``."""
    return re.sub(r"\\([\\:])", r"\1", value)


def split_terse(line: str) -> list[str]:
    """The fields of a line of ``nmcli -t``: split at ``:``, escaped ``\\:`` kept."""
    fields: list[str] = []
    current: list[str] = []
    escaped = False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    fields.append("".join(current))
    return fields


def _keyfile_text(value: str) -> str:
    r"""A string value of a key file: backslash and spaces escaped (GLib ``\\``, ``\s``)."""
    return value.replace("\\", "\\\\").replace(" ", "\\s")


def _ssid_bytes(ssid: str) -> str:
    """The SSID as list of byte values, which a key file never misreads."""
    return "".join(f"{byte};" for byte in ssid.encode())


def keyfile(sections: dict[str, dict[str, str]]) -> str:
    return "\n".join(
        f"[{section}]\n" + "".join(f"{key}={value}\n" for key, value in entries.items())
        for section, entries in sections.items()
    )


def client_keyfile(profile_uuid: str, ssid: str, password: str, hidden: bool) -> str:
    wifi = {"mode": "infrastructure", "ssid": _ssid_bytes(ssid)}
    if hidden:
        wifi["hidden"] = "true"
    return keyfile(
        {
            "connection": {
                "id": CLIENT_PROFILE,
                "uuid": profile_uuid,
                "type": "wifi",
                "interface-name": WLAN_DEVICE,
                "autoconnect": "true",
                "autoconnect-priority": str(CLIENT_PRIORITY),
            },
            "wifi": wifi,
            "wifi-security": {"key-mgmt": "wpa-psk", "psk": _keyfile_text(password)},
            "ipv4": {"method": "auto"},
            "ipv6": {"addr-gen-mode": "default", "method": "auto"},
        }
    )


def hotspot_keyfile(profile_uuid: str, ssid: str, password: str) -> str:
    """As ``nmcli device wifi hotspot`` makes it, on channel 6 like Pi-Ager."""
    return keyfile(
        {
            "connection": {
                "id": HOTSPOT_PROFILE,
                "uuid": profile_uuid,
                "type": "wifi",
                "interface-name": WLAN_DEVICE,
                "autoconnect": "false",
            },
            "wifi": {
                "band": "bg",
                "channel": str(HOTSPOT_CHANNEL),
                "mode": "ap",
                "ssid": _ssid_bytes(ssid),
            },
            "wifi-security": {
                "group": "ccmp;",
                "key-mgmt": "wpa-psk",
                "pairwise": "ccmp;",
                "proto": "rsn;",
                "psk": _keyfile_text(password),
            },
            "ipv4": {"method": "shared"},
            "ipv6": {"method": "ignore"},
        }
    )


def setup_keyfile(profile_uuid: str) -> str:
    """The open hotspot of the first start: no password, same channel and address."""
    return keyfile(
        {
            "connection": {
                "id": SETUP_PROFILE,
                "uuid": profile_uuid,
                "type": "wifi",
                "interface-name": WLAN_DEVICE,
                "autoconnect": "false",
            },
            "wifi": {
                "band": "bg",
                "channel": str(HOTSPOT_CHANNEL),
                "mode": "ap",
                "ssid": _ssid_bytes(SETUP_SSID),
            },
            "ipv4": {"method": "shared"},
            "ipv6": {"method": "ignore"},
        }
    )


def _nmcli_reason(done: Completed, ssid: str) -> str:
    text = done.stderr + done.stdout
    if "Secrets were required" in text or "802-11-wireless-security.psk" in text:
        return "Das WLAN-Passwort stimmt nicht."
    if "No network with SSID" in text or "not found" in text.lower():
        return f"Das WLAN „{ssid}“ ist nicht in Reichweite."
    if "Timeout" in text or "timed out" in text:
        return f"Keine Verbindung binnen {CONNECT_WAIT_S} s."
    return "NetworkManager meldet: " + done.reason().removeprefix("Error: ").rstrip(".") + "."


class Network:
    """The network actions of the helper."""

    def __init__(
        self,
        run: Runner = run_program,
        *,
        connections_dir: Path = CONNECTIONS_DIR,
        result_file: Path = RESULT_FILE,
        scan_file: Path = SCAN_FILE,
        country_codes: Path = checks.COUNTRY_CODES_FILE,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        new_uuid: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        self.run = run
        self.connections_dir = connections_dir
        self.result_file = result_file
        self.scan_file = scan_file
        self.country_codes = country_codes
        self.clock = clock
        self.sleep = sleep
        self.new_uuid = new_uuid

    # --- reading --------------------------------------------------------------------

    def _nmcli(self, *args: str, timeout: float = 30.0) -> Completed:
        try:
            return self.run(["nmcli", *args], timeout)
        except MissingProgramError:
            raise HelperError("nmcli fehlt: Ist NetworkManager installiert?") from None

    def _checked(self, *args: str, timeout: float = 30.0) -> str:
        done = self._nmcli(*args, timeout=timeout)
        if not done.ok:
            raise HelperError("NetworkManager meldet: " + done.reason().removeprefix("Error: "))
        return done.stdout

    def devices(self) -> list[dict[str, str]]:
        out = self._checked("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status")
        devices = []
        for line in out.splitlines():
            fields = split_terse(line)
            if len(fields) == 4:
                name, kind, state, connection = fields
                devices.append(
                    {"device": name, "type": kind, "state": state, "connection": connection}
                )
        return devices

    def addresses(self, device: str) -> list[str]:
        done = self._nmcli("-t", "-f", "IP4.ADDRESS", "device", "show", device)
        found = []
        for line in done.stdout.splitlines():
            field, _, value = line.partition(":")
            if field.startswith("IP4.ADDRESS") and value:
                found.append(unescape(value))
        return found

    def profiles(self) -> list[dict[str, Any]]:
        """The saved WLAN profiles (client and access point)."""
        out = self._checked(
            "-t",
            "-f",
            "NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE",
            "connection",
            "show",
        )
        found = []
        for line in out.splitlines():
            fields = split_terse(line)
            if len(fields) != 6 or fields[2] != "802-11-wireless":
                continue
            name, profile_uuid, _, autoconnect, priority, device = fields
            ssid = unescape(
                self._checked(
                    "-g", "802-11-wireless.ssid", "connection", "show", "uuid", profile_uuid
                )
            ).strip()
            mode = self._checked(
                "-g", "802-11-wireless.mode", "connection", "show", "uuid", profile_uuid
            ).strip()
            found.append(
                {
                    "name": name,
                    "uuid": profile_uuid,
                    "ssid": ssid,
                    "mode": mode or "infrastructure",
                    "autoconnect": autoconnect == "yes",
                    "priority": int(priority) if priority.lstrip("-").isdigit() else 0,
                    "active": device == WLAN_DEVICE,
                }
            )
        return found

    def _wlan(self) -> dict[str, str] | None:
        return next((d for d in self.devices() if d["device"] == WLAN_DEVICE), None)

    def _require_wlan(self) -> dict[str, str]:
        wlan = self._wlan()
        if wlan is None:
            raise HelperError(f"Der Pi hat kein WLAN ({WLAN_DEVICE}).")
        return wlan

    def country(self) -> str | None:
        """The WLAN country as Raspberry Pi OS keeps it, else as the kernel has it."""
        with contextlib.suppress(MissingProgramError):
            done = self.run(["raspi-config", "nonint", "get_wifi_country"], 30.0)
            if done.ok and done.stdout.strip():
                return done.stdout.strip()
        with contextlib.suppress(MissingProgramError):
            done = self.run(["iw", "reg", "get"], 10.0)
            match = re.search(r"^country ([A-Z]{2}):", done.stdout, re.MULTILINE)
            if match:
                return match.group(1)
        return None

    def clients(self) -> int | None:
        """How many phones or PCs are in the hotspot; ``None`` if ``iw`` cannot tell."""
        try:
            done = self.run(["iw", "dev", WLAN_DEVICE, "station", "dump"], 10.0)
        except MissingProgramError:
            return None
        if not done.ok:
            return None
        return sum(1 for line in done.stdout.splitlines() if line.startswith("Station "))

    def _current_wifi(self) -> tuple[str, int | None]:
        """SSID and signal (0 to 100) of the WLAN the Pi is in."""
        done = self._nmcli(
            "-t", "-f", "IN-USE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no",
            "ifname", WLAN_DEVICE,
        )  # fmt: skip
        for line in done.stdout.splitlines():
            fields = split_terse(line)
            if len(fields) == 3 and fields[0] == "*":
                return fields[1], int(fields[2]) if fields[2].isdigit() else None
        return "", None

    def last_change(self) -> dict[str, Any] | None:
        try:
            value = json.loads(self.result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def status(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        devices = self.devices()
        profiles = self.profiles()
        wlan = next((d for d in devices if d["device"] == WLAN_DEVICE), None)
        hotspot = next((p for p in profiles if p["name"] == HOTSPOT_PROFILE), None)
        wifi = None
        hotspot_active = False
        if wlan is not None:
            hotspot_active = wlan["connection"] in HOTSPOTS
            connected = wlan["state"] == "connected"
            ssid, signal = ("", None)
            if connected and not hotspot_active:
                ssid, signal = self._current_wifi()
            wifi = {
                "device": WLAN_DEVICE,
                "state": wlan["state"],
                "connection": wlan["connection"] if not hotspot_active else "",
                "ssid": ssid,
                "signal": signal,
                "addresses": self.addresses(WLAN_DEVICE) if connected else [],
                "country": self.country(),
            }
        ethernet = [
            {
                "device": d["device"],
                "state": d["state"],
                "addresses": self.addresses(d["device"]) if d["state"] == "connected" else [],
            }
            for d in devices
            if d["type"] == "ethernet"
        ]
        saved = [
            {key: p[key] for key in ("name", "ssid", "autoconnect", "priority")}
            | {"active": p["active"], "reifeos": p["name"] == CLIENT_PROFILE}
            for p in profiles
            if p["mode"] != "ap"
        ]
        return Outcome(
            {
                "wifi": wifi,
                "hotspot": {
                    "configured": hotspot is not None,
                    "active": hotspot_active,
                    "ssid": hotspot["ssid"] if hotspot is not None else None,
                    "address": HOTSPOT_ADDRESS,
                    "open": wlan is not None and wlan["connection"] == SETUP_PROFILE,
                    "clients": self.clients() if hotspot_active else 0,
                },
                "ethernet": ethernet,
                "saved": saved,
                "last_change": self.last_change(),
            }
        )

    def _last_scan(self) -> list[dict[str, Any]] | None:
        try:
            value = json.loads(self.scan_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, list) else None

    def scan(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        wlan = self._require_wlan()
        if wlan["connection"] in HOTSPOTS:
            last = self._last_scan()
            if last is None:
                raise HelperError(
                    "Während der Hotspot läuft, kann der Pi nicht nach WLANs suchen.",
                    Kind.CONFLICT,
                )
            return Outcome([network | {"in_use": False} for network in last])
        fields = ("-t", "-f", "IN-USE,SSID,SIGNAL,CHAN,SECURITY", "device", "wifi", "list")
        done = self._nmcli(*fields, "--rescan", "yes", "ifname", WLAN_DEVICE)
        if not done.ok:  # "Scanning not allowed immediately following previous scan"
            done = self._nmcli(*fields, "--rescan", "no", "ifname", WLAN_DEVICE)
            if not done.ok:
                raise HelperError("Die Suche nach WLANs ging nicht: " + done.reason())
        networks: dict[str, dict[str, Any]] = {}
        for line in done.stdout.splitlines():
            parts = split_terse(line)
            if len(parts) != 5 or not parts[1]:
                continue  # hidden networks have no name
            in_use, ssid, signal, channel, security = parts
            found = {
                "ssid": ssid,
                "signal": int(signal) if signal.isdigit() else 0,
                "channel": int(channel) if channel.isdigit() else None,
                "security": security.strip() or None,
                "in_use": in_use == "*",
            }
            known = networks.get(ssid)
            if known is None or found["signal"] > known["signal"]:
                found["in_use"] = found["in_use"] or bool(known and known["in_use"])
                networks[ssid] = found
            elif found["in_use"]:
                known["in_use"] = True
        result = sorted(networks.values(), key=lambda n: (-n["signal"], n["ssid"]))
        try:
            self.scan_file.parent.mkdir(parents=True, exist_ok=True)
            self.scan_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not keep the WLAN search: %s", exc)
        return Outcome(result)

    # --- changing -------------------------------------------------------------------

    def _profile_path(self, name: str) -> Path:
        return self.connections_dir / f"{name}.nmconnection"

    def _stored_uuid(self, path: Path) -> str | None:
        with contextlib.suppress(OSError):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("uuid="):
                    return line.removeprefix("uuid=").strip()
        return None

    def _write_profile(self, name: str, content: str) -> None:
        """Write the key file (0600, atomically) and let NetworkManager load it."""
        path = self._profile_path(name)
        temporary = path.with_name(f".{path.name}.new")
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(path)
        except BaseException:
            with contextlib.suppress(OSError):
                temporary.unlink()
            raise
        done = self._nmcli("connection", "load", str(path))
        if not done.ok:
            raise HelperError("NetworkManager nimmt das Profil nicht: " + done.reason())

    def _remove_profile(self, name: str) -> None:
        self._nmcli("connection", "delete", "id", name)
        with contextlib.suppress(FileNotFoundError):
            self._profile_path(name).unlink()

    def _wifi_on(self) -> None:
        """Switch the WLAN on if it is off, and wait until wlan0 can be used.

        Raspberry Pi OS keeps the WLAN off (rfkill, NetworkManager "WIFI disabled") until a
        WLAN is set up with Raspberry Pi Imager. Setting the country switches it on, but
        only when the country changes: a card with the country already set (Imager, or an
        earlier start) and no WLAN stays off without this.
        """
        done = self._nmcli("radio", "wifi")
        if done.ok and done.stdout.strip() == "enabled":
            return
        logger.info("Switching the WLAN on")
        done = self._nmcli("radio", "wifi", "on")
        if not done.ok:
            raise HelperError("Das WLAN lässt sich nicht einschalten: " + done.reason())
        for _ in range(RADIO_WAIT_S):
            wlan = self._wlan()
            if wlan is not None and wlan["state"] != "unavailable":
                return
            self.sleep(1.0)
        logger.warning("%s is still unavailable after switching the WLAN on", WLAN_DEVICE)

    def _set_country(self, code: str) -> None:
        if self.country() == code:
            return
        logger.info("Setting the WLAN country to %s", code)
        try:
            done = self.run(["raspi-config", "nonint", "do_wifi_country", code], 60.0)
        except MissingProgramError:
            try:
                done = self.run(["iw", "reg", "set", code], 10.0)
            except MissingProgramError:
                raise HelperError("Das WLAN-Land lässt sich hier nicht setzen.") from None
        if not done.ok:
            raise HelperError(f"Das WLAN-Land ließ sich nicht setzen: {done.reason()}")

    def _record(self, action: str, target: str, ok: bool, message: str) -> None:
        if ok:
            logger.info("Network (%s): %s", action, message)
        else:
            logger.warning("%s: %s failed: %s", action, target, message)
        value = {"action": action, "target": target, "ok": ok, "message": message}
        value["at"] = int(self.clock())
        try:
            self.result_file.parent.mkdir(parents=True, exist_ok=True)
            self.result_file.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not note the result: %s", exc)

    def _switch(
        self,
        action: str,
        profile: str,
        label: str,
        previous: str,
        undo: Callable[[], None] | None = None,
    ) -> None:
        """Bring ``profile`` up; if it fails, ``undo`` and bring ``previous`` back."""
        self.sleep(SWITCH_DELAY_S)
        try:
            self._wifi_on()
        except HelperError as exc:
            if undo is not None:
                with contextlib.suppress(HelperError):
                    undo()
            self._record(action, label, False, str(exc))
            return
        done = self._nmcli(
            "--wait", str(CONNECT_WAIT_S), "connection", "up", "id", profile, "ifname", WLAN_DEVICE,
            timeout=CONNECT_WAIT_S + 15,
        )  # fmt: skip
        if done.ok:
            message = (
                f"Hotspot läuft, Adresse {HOTSPOT_ADDRESS}."
                if profile in HOTSPOTS
                else f"Verbunden mit „{label}“."
            )
            self._record(action, label, True, message)
            return
        message = _nmcli_reason(done, label)
        if undo is not None:
            try:
                undo()
            except HelperError as exc:
                logger.warning("Could not restore the profile before: %s", exc)
        if previous and previous != profile:
            back = self._nmcli(
                "--wait", str(CONNECT_WAIT_S), "connection", "up", "id", previous,
                timeout=CONNECT_WAIT_S + 15,
            )  # fmt: skip
            message += f" Zurück auf „{previous}“." if back.ok else ""
        self._record(action, label, False, message)

    def connect(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        ssid = checks.ssid(args.get("ssid"))
        password = checks.wifi_password(args.get("password"))
        code = checks.country(args.get("country"), self.country_codes)
        hidden = checks.flag(args.get("hidden", False), "hidden")
        wlan = self._require_wlan()
        self._set_country(code)
        path = self._profile_path(CLIENT_PROFILE)
        try:
            before: str | None = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            before = None
        profile_uuid = self._stored_uuid(path) or self.new_uuid()
        self._write_profile(CLIENT_PROFILE, client_keyfile(profile_uuid, ssid, password, hidden))
        logger.info("WLAN profile written for %r", ssid)

        def undo() -> None:
            if before is None:
                self._remove_profile(CLIENT_PROFILE)
            else:
                self._write_profile(CLIENT_PROFILE, before)

        previous = wlan["connection"]
        return Outcome(
            {"profile": CLIENT_PROFILE, "switching": True},
            lambda: self._switch("wifi", CLIENT_PROFILE, ssid, previous, undo),
        )

    def forget(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        name = checks.connection_name(args.get("name"))
        profile = next(
            (p for p in self.profiles() if p["name"] == name and p["mode"] != "ap"), None
        )
        if profile is None:
            raise InvalidRequestError(f"Ein WLAN „{name}“ ist nicht gespeichert.")
        if profile["active"]:
            raise HelperError(
                f"Über „{name}“ ist der Pi gerade verbunden. Erst ein anderes WLAN verbinden.",
                Kind.CONFLICT,
            )
        done = self._nmcli("connection", "delete", "uuid", profile["uuid"])
        if not done.ok:
            raise HelperError("NetworkManager meldet: " + done.reason().removeprefix("Error: "))
        logger.info("WLAN profile %r deleted", name)
        return Outcome({"name": name})

    def configure_hotspot(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        ssid = checks.ssid(args.get("ssid"))
        password = checks.wifi_password(args.get("password"))
        wlan = self._require_wlan()
        path = self._profile_path(HOTSPOT_PROFILE)
        profile_uuid = self._stored_uuid(path) or self.new_uuid()
        self._write_profile(HOTSPOT_PROFILE, hotspot_keyfile(profile_uuid, ssid, password))
        logger.info("Hotspot profile written for %r", ssid)
        active = wlan["connection"] == HOTSPOT_PROFILE
        after = None
        if active:  # the new name and password apply at once
            after = lambda: self._switch("hotspot", HOTSPOT_PROFILE, ssid, "")  # noqa: E731
        return Outcome({"ssid": ssid, "active": active}, after)

    def start_hotspot(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        wlan = self._require_wlan()
        hotspot = next((p for p in self.profiles() if p["name"] == HOTSPOT_PROFILE), None)
        if hotspot is None:
            raise HelperError("Der Hotspot ist noch nicht eingerichtet.", Kind.CONFLICT)
        if wlan["connection"] == HOTSPOT_PROFILE:
            return Outcome({"switching": False, "address": HOTSPOT_ADDRESS})
        previous = wlan["connection"]
        return Outcome(
            {"switching": True, "address": HOTSPOT_ADDRESS},
            lambda: self._switch("hotspot", HOTSPOT_PROFILE, hotspot["ssid"], previous),
        )

    def stop_hotspot(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        wlan = self._require_wlan()
        profile = wlan["connection"]
        if profile not in HOTSPOTS:
            return Outcome({"switching": False})

        def stop() -> None:
            self.sleep(SWITCH_DELAY_S)
            done = self._nmcli("connection", "down", "id", profile)
            if done.ok:
                self._record("hotspot", profile, True, "Hotspot aus.")
            else:
                self._record("hotspot", profile, False, _nmcli_reason(done, ""))

        return Outcome({"switching": True}, stop)

    def retry_wifi(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        """Leave the hotspot and try the WLANs the Pi knows (step 5.1).

        NetworkManager gives up on a WLAN after a few failed tries, and it can not search
        while the hotspot runs. So the helper ends the hotspot, searches, and brings up the
        known WLAN in reach with the highest priority. If none comes, the Pi stays without
        network: the service then starts the hotspot again.
        """
        wlan = self._require_wlan()
        profile = wlan["connection"]

        def retry() -> None:
            self.sleep(SWITCH_DELAY_S)
            if profile in HOTSPOTS:
                self._nmcli("connection", "down", "id", profile)
                self.sleep(RESCAN_DELAY_S)
            try:
                self._wifi_on()
                visible = {network["ssid"] for network in self.scan({}, []).result}
            except HelperError as exc:
                self._record("wifi", WLAN_DEVICE, False, f"Keine WLAN-Suche möglich: {exc}")
                return
            known = sorted(
                (p for p in self.profiles() if p["mode"] != "ap" and p["ssid"] in visible),
                key=lambda p: (-p["priority"], p["name"] != CLIENT_PROFILE),
            )
            for candidate in known:
                done = self._nmcli(
                    "--wait", str(CONNECT_WAIT_S), "connection", "up", "uuid", candidate["uuid"],
                    "ifname", WLAN_DEVICE, timeout=CONNECT_WAIT_S + 15,
                )  # fmt: skip
                if done.ok:
                    self._record(
                        "wifi", candidate["ssid"], True, f"Verbunden mit „{candidate['ssid']}“."
                    )
                    return
                logger.info("%s did not come: %s", candidate["name"], done.reason())
            self._record("wifi", WLAN_DEVICE, False, "Kein bekanntes WLAN in Reichweite.")

        return Outcome({"switching": True}, retry)

    def fallback_hotspot(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        """The hotspot for a Pi without network, started by the service (step 5.1).

        ``open``: the hotspot of the first start without password, else the one set up in
        ReifeOS. Without a WLAN country (a fresh Raspberry Pi OS) the country becomes
        :data:`DEFAULT_COUNTRY`; a WLAN that is switched off is switched on. Before the
        switch the Pi searches for WLANs once: in the hotspot, that list is all it can show.
        """
        open_ = checks.flag(args.get("open", False), "open")
        wlan = self._require_wlan()
        if wlan["connection"] in HOTSPOTS:
            return Outcome({"switching": False, "address": HOTSPOT_ADDRESS})
        if open_:
            profile, ssid = SETUP_PROFILE, SETUP_SSID
        else:
            hotspot = next((p for p in self.profiles() if p["name"] == HOTSPOT_PROFILE), None)
            if hotspot is None:
                raise HelperError("Der Hotspot ist noch nicht eingerichtet.", Kind.CONFLICT)
            profile, ssid = HOTSPOT_PROFILE, hotspot["ssid"]
        if self.country() is None:
            self._set_country(DEFAULT_COUNTRY)
        self._wifi_on()
        try:
            self.scan({}, [])
        except HelperError as exc:
            logger.info("No WLAN search before the hotspot: %s", exc)
        if open_:
            path = self._profile_path(SETUP_PROFILE)
            self._write_profile(
                SETUP_PROFILE, setup_keyfile(self._stored_uuid(path) or self.new_uuid())
            )
        previous = wlan["connection"]
        return Outcome(
            {"switching": True, "address": HOTSPOT_ADDRESS, "ssid": ssid},
            lambda: self._switch("hotspot", profile, ssid, previous),
        )
