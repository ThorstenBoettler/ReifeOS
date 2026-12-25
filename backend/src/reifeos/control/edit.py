# SPDX-License-Identifier: GPL-3.0-only
"""Show and change the control settings as JSON (``reifeos settings``, the API).

A change is a JSON object per settings key that is merged into the effective settings
(the stored ones or those mapped from a Pi-Ager import), checked like every other change
and stored under ReifeOS' own key. :func:`update_many` stores several keys in one
transaction: all of them or none. The API (step 3.2) hands the result to the running
service at once; after ``reifeos settings set`` the service takes it over when it starts.
"""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from reifeos.control.describe import changes_text as phase_changes_text
from reifeos.control.describe import values_text
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    MonitoringSettings,
    NotificationSettings,
    SwitchSettings,
    SystemSettings,
)
from reifeos.control.program import phase_values
from reifeos.control.settings import (
    BUZZER_KEY,
    CLIMATE_KEY,
    COMPRESSOR_CHECK_KEY,
    DEFROST_KEY,
    MITHERMOMETER_KEY,
    MONITORING_KEY,
    NOTIFICATIONS_KEY,
    SWITCH_KEY,
    SYSTEM_KEY,
    TIMERS_KEY,
    ClimateSettings,
    CompressorCheckSettings,
    ControlSetup,
    DefrostSettings,
    TimerSettings,
    load,
)
from reifeos.db import settings
from reifeos.db._common import JsonValue

EDITABLE: dict[str, type[BaseModel]] = {
    CLIMATE_KEY: ClimateSettings,
    TIMERS_KEY: TimerSettings,
    DEFROST_KEY: DefrostSettings,
    COMPRESSOR_CHECK_KEY: CompressorCheckSettings,
    MONITORING_KEY: MonitoringSettings,
    MITHERMOMETER_KEY: MiThermometerSettings,
    SWITCH_KEY: SwitchSettings,
    BUZZER_KEY: BuzzerSettings,
    NOTIFICATIONS_KEY: NotificationSettings,
    SYSTEM_KEY: SystemSettings,
}
DEFAULTS: frozenset[str] = frozenset(
    {MONITORING_KEY, MITHERMOMETER_KEY, SWITCH_KEY, BUZZER_KEY, NOTIFICATIONS_KEY, SYSTEM_KEY}
)
"""Settings that apply with their defaults when nothing is stored."""


EXAMPLE = '{"exhaust": {"on_s": 60}}'


class EditError(ValueError):
    """The change cannot be applied; the message says why, in German."""


@dataclass(frozen=True, slots=True)
class Change:
    """One settings key before and after a change."""

    key: str
    before: BaseModel | None
    """``None``: there were none (no climate settings yet, for example)."""
    after: BaseModel


def _effective(setup: ControlSetup, key: str) -> BaseModel | None:
    models: dict[str, BaseModel | None] = {
        CLIMATE_KEY: setup.climate,
        TIMERS_KEY: setup.timers,
        DEFROST_KEY: setup.defrost,
        COMPRESSOR_CHECK_KEY: setup.compressor_check,
        MONITORING_KEY: setup.monitoring,
        MITHERMOMETER_KEY: setup.mithermometer,
        SWITCH_KEY: setup.switch,
        BUZZER_KEY: setup.buzzer,
        NOTIFICATIONS_KEY: setup.notifications,
        SYSTEM_KEY: setup.system,
    }
    model = models[key]
    if model is None and key in DEFAULTS:
        return EDITABLE[key]()
    return model


def effective(setup: ControlSetup) -> dict[str, BaseModel | None]:
    """Every editable key with the settings the control uses (``None`` where none)."""
    return {key: _effective(setup, key) for key in EDITABLE}


def show(conn: sqlite3.Connection, key: str | None = None) -> str:
    """The effective settings as JSON (``null`` where there are none)."""
    models = effective(load(conn))
    values: dict[str, JsonValue] = {
        name: model.model_dump(mode="json") if model is not None else None
        for name, model in models.items()
    }
    return json.dumps(values if key is None else values[key], indent=2, ensure_ascii=False)


def merge(base: JsonValue, change: JsonValue) -> JsonValue:
    """``change`` on top of ``base`` as a JSON merge patch (RFC 7396): objects are merged
    key by key, ``null`` removes a key (its default applies), the rest is replaced."""
    if not isinstance(change, dict):
        return change
    merged = dict(base) if isinstance(base, dict) else {}
    for name, value in change.items():
        if value is None:
            merged.pop(name, None)
        else:
            merged[name] = merge(merged.get(name), value)
    return merged


def _problems(key: str, exc: ValidationError) -> str:
    """Like :func:`validation_message`, each field named with its key in front."""
    parts = []
    for error in exc.errors():
        where = ".".join([key, *(str(part) for part in error["loc"])])
        parts.append(f"{where}: {error['msg']}")
    return "; ".join(parts)


def update_many(
    conn: sqlite3.Connection, changes: Mapping[str, JsonValue], ts: int | None = None
) -> list[Change]:
    """Merge each object of ``changes`` into the settings of its key and store them all.

    Meant to run inside one write transaction: every key is checked first, then all of
    them are stored; with :class:`EditError` nothing is.
    """
    if not changes:
        raise EditError("Keine Änderung angegeben.")
    setup = load(conn)
    result = []
    for key, change in changes.items():
        model_type = EDITABLE.get(key)
        if model_type is None:
            raise EditError(f"Eine Einstellung „{key}“ gibt es nicht, nur: {', '.join(EDITABLE)}.")
        if not isinstance(change, dict):
            raise EditError(f"{key}: erwartet wird ein JSON-Objekt, z. B. {EXAMPLE}.")
        current = _effective(setup, key)
        base = current.model_dump(mode="json") if current is not None else {}
        try:
            new = model_type.model_validate(merge(base, change))
        except ValidationError as exc:
            raise EditError(_problems(key, exc)) from None
        result.append(Change(key, current, new))
    settings.save(conn, {change.key: change.after.model_dump(mode="json") for change in result}, ts)
    return result


def update(
    conn: sqlite3.Connection, key: str, change_json: str, ts: int | None = None
) -> BaseModel:
    """Merge the JSON object ``change_json`` into the settings ``key`` and store them."""
    try:
        change = json.loads(change_json)
    except json.JSONDecodeError as exc:
        raise EditError(f"Kein gültiges JSON: {exc.msg} (Zeichen {exc.pos + 1})") from None
    return update_many(conn, {key: change}, ts)[0].after


# --- what changed, for the event ---------------------------------------------------------

PHASE_PATHS: frozenset[str] = frozenset(
    {
        f"{CLIMATE_KEY}.mode",
        f"{CLIMATE_KEY}.setpoint_temperature",
        f"{CLIMATE_KEY}.setpoint_humidity",
        f"{TIMERS_KEY}.circulation.on_s",
        f"{TIMERS_KEY}.circulation.off_s",
        f"{TIMERS_KEY}.exhaust.on_s",
        f"{TIMERS_KEY}.exhaust.off_s",
    }
)
"""The values an aging program sets, as paths of :func:`changed_paths`."""
MAX_NAMED = 8
"""Further changed values named in the event text at most; ``data`` has all of them."""


def _flat(value: JsonValue, prefix: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        return {prefix: value}
    flat: dict[str, JsonValue] = {}
    for name, item in value.items():
        flat.update(_flat(item, f"{prefix}.{name}"))
    return flat


def changed_paths(
    before: Mapping[str, BaseModel | None], after: Mapping[str, BaseModel | None]
) -> dict[str, JsonValue]:
    """``{"climate.setpoint_temperature": {"from": 12.0, "to": 14.0}, ...}``.

    Every value that differs, by its path; a table (a list) counts as one value.
    """
    old: dict[str, JsonValue] = {}
    new: dict[str, JsonValue] = {}
    for values, models in ((old, before), (new, after)):
        for key, model in models.items():
            if model is not None:
                values.update(_flat(model.model_dump(mode="json"), key))
    return {
        path: {"from": old.get(path), "to": new.get(path)}
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path)
    }


def changes_text(
    before: Mapping[str, BaseModel | None], after: Mapping[str, BaseModel | None]
) -> str:
    """What changed, in words: mode, setpoints and fan timers like the display and the
    aging programs say it, other values by their path. Empty if nothing changed."""
    paths = changed_paths(before, after)
    parts = []
    old_climate, new_climate = before.get(CLIMATE_KEY), after.get(CLIMATE_KEY)
    old_timers, new_timers = before.get(TIMERS_KEY), after.get(TIMERS_KEY)
    assert old_timers is None or isinstance(old_timers, TimerSettings)
    assert new_timers is None or isinstance(new_timers, TimerSettings)
    described = isinstance(new_climate, ClimateSettings)
    added = [
        key
        for key, model in after.items()
        if key != CLIMATE_KEY and model is not None and before.get(key) is None
    ]
    others = [
        path
        for path in paths
        if not (described and path in PHASE_PATHS) and path.split(".")[0] not in added
    ]
    if isinstance(new_climate, ClimateSettings):
        new_values = phase_values(new_climate, new_timers)
        if isinstance(old_climate, ClimateSettings):
            text = phase_changes_text(phase_values(old_climate, old_timers), new_values)
        else:
            text = f"Regelung eingerichtet mit {values_text(new_values)}"
            others = [path for path in others if not path.startswith(f"{CLIMATE_KEY}.")]
        if text:
            parts.append(text)
    others = [f"{key} eingerichtet" for key in added] + others
    if others:
        named = ", ".join(others[:MAX_NAMED])
        more = len(others) - MAX_NAMED
        if more > 0:
            named += f" und {more} weitere"
        parts.append(f"außerdem {named}" if parts else named)
    return "; ".join(parts)
