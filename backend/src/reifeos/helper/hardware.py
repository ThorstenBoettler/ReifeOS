# SPDX-License-Identifier: GPL-3.0-only
"""Changing the parts in the cabinet from the browser (step 4.6).

Which parts are built in is the ``[hardware]`` part of ``/etc/reifeos/reifeos.toml``,
which only root may write. Pi-Ager kept it in its database and changed it from its admin
page; ReifeOS keeps the file, so the helper changes the few keys a browser may change
(:data:`EDITABLE`) line by line: comments and everything else in the file stay as they
are. The file before the change is kept as ``reifeos.toml.bak``.

The service reads the file when it starts, so the helper answers first and then restarts
it. Does it not come up with the new parts (a sensor that is not there, say), the helper
puts the old file back and starts it again. The outcome is kept for the browser
(:meth:`HardwareConfig.status`), which reconnects after the restart.
"""

import contextlib
import json
import logging
import os
import re
import stat
import time
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from pydantic import ValidationError

from reifeos.config import DEFAULT_CONFIG_PATH, HardwareSettings, Settings
from reifeos.helper.base import Outcome, Runner, last_line, run_program
from reifeos.helper.protocol import HelperError, InvalidRequestError

logger = logging.getLogger(__name__)

EDITABLE: Final = frozenset(
    {
        "sensor_type",
        "sensor_address",
        "external_sensor",
        "external_sensor_type",
        "external_sensor_address",
        "mithermometer",
        "meat_probes",
        "current_sensor",
        "scales",
        "display",
        "camera",
        "demo",
        "backend",
    }
)
"""What the browser may change. The rest (buses, ports, relays) stays in the file."""
SWITCHES: Final = frozenset({"demo", "backend"})
"""Between the real and the simulated cabinet: not a change of the parts."""
ADDRESSES: Final = frozenset({"sensor_address", "external_sensor_address"})
"""Written in hexadecimal, as in the file and the data sheets."""
SECTION: Final = "hardware"
SERVICE_UNIT: Final = "reifeos.service"
RESTART_DELAY_S: Final = 1.0
"""The browser gets its answer before the service goes."""
RESTART_TIMEOUT_S: Final = 180.0
"""``systemctl restart`` waits until the service is ready (``Type=notify``)."""
RESULT_FILE: Final = Path("/run/reifeos-helper/hardware-change.json")

type Value = bool | int | str | None


def check_changes(value: object) -> dict[str, Value]:
    """The keys to change and their new values; ``None`` removes a key (its default)."""
    if not isinstance(value, dict) or not value:
        raise InvalidRequestError("Es ist keine Änderung angegeben.")
    changes: dict[str, Value] = {}
    for key, item in value.items():
        if key not in EDITABLE:
            raise InvalidRequestError(f"{key} lässt sich nicht im Browser ändern.")
        if item is not None and not isinstance(item, bool | int | str):
            raise InvalidRequestError(f"{key}: ungültiger Wert.")
        if isinstance(item, str) and (len(item) > 64 or not item.isprintable()):
            raise InvalidRequestError(f"{key}: ungültiger Wert.")
        changes[key] = item
    return changes


def describe(exc: ValidationError) -> str:
    """The reasons pydantic found, in one line (the parts' own checks are in German)."""
    reasons = []
    for error in exc.errors():
        message = str(error.get("msg", "")).removeprefix("Value error, ")
        where = ".".join(str(part) for part in error.get("loc", ()))
        reasons.append(f"{where}: {message}" if where else message)
    return " ".join(reasons)


def validated(current: Mapping[str, Any], changes: Mapping[str, Value]) -> dict[str, Any]:
    """``current`` with ``changes``, checked like the service checks it when it starts."""
    merged = {key: value for key, value in {**current, **changes}.items() if value is not None}
    try:
        HardwareSettings.model_validate(merged)
    except ValidationError as exc:
        raise InvalidRequestError(describe(exc)) from None
    return merged


# --- editing the file ------------------------------------------------------------------

_HEADER = re.compile(r"\s*\[\[?\s*(?P<name>[^\]]*?)\s*\]\]?\s*(?:#.*)?")
_BASIC_STRING = r'"(?:[^"\\]|\\.)*"'
_LOGGER_PREFIX = re.compile(r"^[\w.]+: ")


def _active(key: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?P<indent>\s*){re.escape(key)}\s*=\s*(?:{_BASIC_STRING}|[^\s#]+)(?P<rest>\s*(?:#.*)?)"
    )


def _commented(key: str) -> re.Pattern[str]:
    return re.compile(rf"\s*#\s*{re.escape(key)}\s*=.*")


def render(key: str, value: bool | int | str) -> str:
    """A TOML value: ``true``, ``3``, ``0x45``, ``"ATC_800BF3"``."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:#04x}" if key in ADDRESSES else str(value)
    return json.dumps(value)  # a TOML basic string, with the same escapes


def edit_section(text: str, changes: Mapping[str, Value], section: str = SECTION) -> str:
    """``text`` with the keys of ``section`` set as in ``changes``, comments kept.

    A key that is set gets its new value in place (a comment after it stays); one that is
    only mentioned in a comment (``# sensor_address = 0x44``) takes that line; otherwise
    it goes after the last line of the section. A key set to ``None`` is commented out.
    """
    lines = text.splitlines()
    start = next(
        (
            i
            for i, line in enumerate(lines)
            if (header := _HEADER.fullmatch(line)) and header["name"] == section
        ),
        None,
    )
    if start is None:
        lines += ["", f"[{section}]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if _HEADER.fullmatch(lines[i])), len(lines))
    for key, value in changes.items():
        active = _active(key)
        found = [i for i in range(start + 1, end) if active.fullmatch(lines[i])]
        if value is None:
            for i in found:
                lines[i] = "# " + lines[i].lstrip()
            continue
        line = f"{key} = {render(key, value)}"
        if found:
            match = active.fullmatch(lines[found[0]])
            assert match is not None
            lines[found[0]] = match["indent"] + line + match["rest"]
            continue
        hint = _commented(key)
        mentioned = [i for i in range(start + 1, end) if hint.fullmatch(lines[i])]
        if mentioned:
            lines[mentioned[0]] = line
            continue
        last = end - 1
        while last > start and not lines[last].strip():
            last -= 1
        lines.insert(last + 1, line)
        end += 1
    return "\n".join(lines) + "\n"


def replace_file(path: Path, data: bytes, like: os.stat_result) -> None:
    """Replace ``path`` with ``data`` in one step, with the owner and rights of ``like``."""
    temporary = path.with_name(f".{path.name}.neu")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
        os.fchmod(fd, stat.S_IMODE(like.st_mode))
        if (like.st_uid, like.st_gid) != (os.getuid(), os.getgid()):
            try:
                os.fchown(fd, like.st_uid, like.st_gid)
            except PermissionError:
                logger.warning("Could not give %s its owner back", path)
        os.fsync(fd)
    finally:
        os.close(fd)
    temporary.replace(path)
    with contextlib.suppress(OSError):
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


class HardwareConfig:
    """The helper's actions for the parts in the cabinet."""

    def __init__(
        self,
        run: Runner = run_program,
        *,
        config_file: Path = DEFAULT_CONFIG_PATH,
        result_file: Path = RESULT_FILE,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.run = run
        self.config_file = config_file
        self.result_file = result_file
        self.clock = clock
        self.sleep = sleep

    @property
    def backup_file(self) -> Path:
        return self.config_file.with_name(self.config_file.name + ".bak")

    def status(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        """The outcome of the last change since the Pi started, or ``None``."""
        try:
            value = json.loads(self.result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = None
        return Outcome(value if isinstance(value, dict) else None)

    def configure(self, args: dict[str, Any], fds: list[int]) -> Outcome:
        changes = check_changes(args.get("changes"))
        try:
            before = self.config_file.read_bytes()
            info = self.config_file.stat()
            document = tomllib.loads(before.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise HelperError(f"{self.config_file} ist nicht lesbar: {exc}") from None
        current = document.get(SECTION, {})
        if not isinstance(current, dict):
            raise HelperError(f"[{SECTION}] in {self.config_file} ist keine Tabelle.")
        expected = validated(current, changes)
        text = edit_section(before.decode("utf-8"), changes)
        odd = HelperError(
            f"{self.config_file} ist anders aufgebaut als erwartet und bleibt unverändert. "
            "Bitte auf dem Pi von Hand ändern."
        )
        try:
            edited = tomllib.loads(text)
        except ValueError:
            raise odd from None
        rest = {key: value for key, value in document.items() if key != SECTION}
        if (
            edited.get(SECTION) != expected
            or {key: value for key, value in edited.items() if key != SECTION} != rest
        ):
            # e.g. dotted keys or an inline table: nothing written, the file needs a person
            raise odd
        try:
            # the whole file as the service reads it, e.g. [simulator] real_mithermometer
            # needs the MiThermometer (no sources: model_validate skips the environment)
            Settings.model_validate(edited)
        except ValidationError as exc:
            raise InvalidRequestError(describe(exc)) from None
        try:
            replace_file(self.backup_file, before, info)
            replace_file(self.config_file, text.encode("utf-8"), info)
        except OSError as exc:
            raise HelperError(f"{self.config_file} ließ sich nicht schreiben: {exc}") from None
        logger.info("[%s] changed: %s", SECTION, ", ".join(sorted(changes)))

        def restart() -> None:
            self.sleep(RESTART_DELAY_S)
            self._restart(before, info, changes)

        return Outcome({"in_s": RESTART_DELAY_S}, restart)

    def _restart(self, before: bytes, info: os.stat_result, changes: Mapping[str, Value]) -> None:
        keys = sorted(changes)
        switched = not SWITCHES.isdisjoint(changes)
        started = int(self.clock())
        done = self.run(["systemctl", "restart", SERVICE_UNIT], RESTART_TIMEOUT_S)
        if done.ok:
            if not switched:
                message = "ReifeOS läuft mit den neuen Komponenten."
            elif changes.get("demo"):
                message = "Der Demo-Modus ist an."
            else:
                message = "ReifeOS arbeitet mit der echten Hardware."
            self._record(True, message, keys)
            return
        reason = self._reason(started) or done.reason()
        if not reason.endswith((".", "!", "?")):
            reason += "."
        logger.warning("The service did not start with the new parts: %s", reason)
        try:
            replace_file(self.config_file, before, info)
        except OSError as exc:
            self._record(
                False,
                f"{reason} Die alte Konfiguration ließ sich nicht zurückschreiben: {exc}",
                keys,
            )
            return
        again = self.run(["systemctl", "restart", SERVICE_UNIT], RESTART_TIMEOUT_S)
        if switched:
            as_before = (
                "ReifeOS läuft wieder wie vorher."
                if again.ok
                else "Auch so wie vorher startet ReifeOS nicht, bitte auf dem Pi nachsehen: "
                "journalctl -u reifeos"
            )
            self._record(False, f"Das Umschalten hat nicht geklappt: {reason} {as_before}", keys)
            return
        restored = (
            "Die alten Komponenten gelten wieder."
            if again.ok
            else "Auch mit den alten Komponenten startet ReifeOS nicht, bitte auf dem Pi "
            "nachsehen: journalctl -u reifeos"
        )
        self._record(
            False,
            f"ReifeOS ist mit den neuen Komponenten nicht angelaufen: {reason} {restored}",
            keys,
        )

    def _reason(self, since: int) -> str:
        """The last error the service logged since ``since``, as the reason."""
        done = self.run(
            [
                "journalctl", "--unit", SERVICE_UNIT, "--priority", "err", "--since",
                f"@{since}", "--output", "cat", "--no-pager", "--lines", "5",
            ],
            15.0,
        )  # fmt: skip
        # the journal format is "logger: message"
        return _LOGGER_PREFIX.sub("", last_line(done.stdout)) if done.ok else ""

    def _record(self, ok: bool, message: str, keys: list[str]) -> None:
        value = {"ok": ok, "message": message, "keys": keys, "at": int(self.clock())}
        try:
            self.result_file.parent.mkdir(parents=True, exist_ok=True)
            self.result_file.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not note the result: %s", exc)
