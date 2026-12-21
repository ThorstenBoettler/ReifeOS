# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos settings``: show and change the control settings as JSON.

Until the API (step 3.2) and the user interface (phase 4) exist, this is the way to
change single values, e.g. to try a timer on the test Pi. A change is a JSON object
that is merged into the effective settings (the stored ones or those mapped from a
Pi-Ager import), checked like every other change and stored under ReifeOS' own key.
The service reads the settings when it starts.
"""

import json
import sqlite3

from pydantic import BaseModel, ValidationError

from reifeos.control.monitoring_settings import BuzzerSettings, MonitoringSettings, SwitchSettings
from reifeos.control.settings import (
    BUZZER_KEY,
    CLIMATE_KEY,
    COMPRESSOR_CHECK_KEY,
    DEFROST_KEY,
    MONITORING_KEY,
    SWITCH_KEY,
    TIMERS_KEY,
    ClimateSettings,
    CompressorCheckSettings,
    ControlSetup,
    DefrostSettings,
    TimerSettings,
    load,
    validation_message,
)
from reifeos.db import settings
from reifeos.db._common import JsonValue

EDITABLE: dict[str, type[BaseModel]] = {
    CLIMATE_KEY: ClimateSettings,
    TIMERS_KEY: TimerSettings,
    DEFROST_KEY: DefrostSettings,
    COMPRESSOR_CHECK_KEY: CompressorCheckSettings,
    MONITORING_KEY: MonitoringSettings,
    SWITCH_KEY: SwitchSettings,
    BUZZER_KEY: BuzzerSettings,
}
DEFAULTS: frozenset[str] = frozenset({MONITORING_KEY, SWITCH_KEY, BUZZER_KEY})
"""Settings that apply with their defaults when nothing is stored."""


class EditError(ValueError):
    """The change cannot be applied; the message says why, in German."""


def _effective(setup: ControlSetup, key: str) -> BaseModel | None:
    models: dict[str, BaseModel | None] = {
        CLIMATE_KEY: setup.climate,
        TIMERS_KEY: setup.timers,
        DEFROST_KEY: setup.defrost,
        COMPRESSOR_CHECK_KEY: setup.compressor_check,
        MONITORING_KEY: setup.monitoring,
        SWITCH_KEY: setup.switch,
        BUZZER_KEY: setup.buzzer,
    }
    model = models[key]
    if model is None and key in DEFAULTS:
        return EDITABLE[key]()
    return model


def show(conn: sqlite3.Connection, key: str | None = None) -> str:
    """The effective settings as JSON (``null`` where there are none)."""
    setup = load(conn)
    keys = [key] if key is not None else list(EDITABLE)
    values: dict[str, JsonValue] = {}
    for name in keys:
        model = _effective(setup, name)
        values[name] = model.model_dump(mode="json") if model is not None else None
    return json.dumps(values if key is None else values[key], indent=2, ensure_ascii=False)


def merge(base: JsonValue, change: JsonValue) -> JsonValue:
    """``change`` on top of ``base``: objects are merged key by key, the rest replaced."""
    if not isinstance(base, dict) or not isinstance(change, dict):
        return change
    merged = dict(base)
    for name, value in change.items():
        merged[name] = merge(base.get(name), value)
    return merged


def update(
    conn: sqlite3.Connection, key: str, change_json: str, ts: int | None = None
) -> BaseModel:
    """Merge the JSON object ``change_json`` into the settings ``key`` and store them."""
    model_type = EDITABLE[key]
    try:
        change = json.loads(change_json)
    except json.JSONDecodeError as exc:
        raise EditError(f"Kein gültiges JSON: {exc.msg} (Zeichen {exc.pos + 1})") from None
    if not isinstance(change, dict):
        raise EditError('Erwartet wird ein JSON-Objekt, z. B. \'{"exhaust": {"on_s": 60}}\'.')
    current = _effective(load(conn), key) or model_type()
    try:
        new = model_type.model_validate(merge(current.model_dump(mode="json"), change))
    except ValidationError as exc:
        raise EditError(validation_message(exc)) from None
    settings.save(conn, {key: new.model_dump(mode="json")}, ts)
    return new
