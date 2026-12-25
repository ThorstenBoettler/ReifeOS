# SPDX-License-Identifier: GPL-3.0-only
"""The settings of the control: read and change them (step 3.2).

A change names the settings it changes, each as an object that is merged into what is
stored: only the values in it change (``{"climate": {"setpoint_temperature": 14}}``),
lists such as the offset tables are replaced as a whole. Every value is checked; then
all of them are stored in one transaction, or none. Only then does the running service
use them, and an event names the old and new values. If the check or the database
fails, the caller gets the error and nothing changed.
"""

import sqlite3
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos import translate
from reifeos.api import permissions
from reifeos.api.auth import CurrentSession, forbidden
from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.api.page_language import translated
from reifeos.control import edit, program_commands
from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    MonitoringSettings,
    NotificationSettings,
    SwitchSettings,
    SystemSettings,
)
from reifeos.control.settings import (
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    TimerSettings,
)
from reifeos.db.users import Role

router = APIRouter(prefix="/api/settings", tags=["Einstellungen"], responses=RESPONSES)


class SettingsValues(BaseModel):
    climate: ClimateSettings | None
    """Mode, setpoints, switching points; ``null``: none yet, the relays stay off."""
    timers: TimerSettings | None
    """Circulation and exhaust fan, UV light, light; ``null``: no timers."""
    defrost: DefrostSettings | None
    """``null``: the cabinet does not defrost."""
    compressor_check: CompressorCheckSettings | None
    """``null``: the compressor is not checked."""
    monitoring: MonitoringSettings
    mithermometer: MiThermometerSettings
    """When a silent MiThermometer (outside sensor over Bluetooth) is reported."""
    switch: SwitchSettings
    buzzer: BuzzerSettings
    notifications: NotificationSettings
    """Which events go to which channels; their access data: ``/api/notifications``."""
    system: SystemSettings
    """The system language: of the messages and of the service's log."""


class SettingsOut(BaseModel):
    values: SettingsValues
    source: str
    """Where the climate settings come from: ``ReifeOS`` or ``Pi-Ager-Import``."""
    problems: list[str]
    """Stored settings that are not usable, and why (then the defaults apply)."""
    problems_en: list[str]
    """``problems`` in English."""
    program: str | None
    """A note while an aging program runs: its next phase sets some values again."""


class SettingsChanged(SettingsOut):
    changed: str
    """What changed, in words; empty if every value stayed the same."""


class SettingsChange(BaseModel):
    """Each object is merged into the stored settings of its name."""

    model_config = ConfigDict(extra="forbid")

    climate: dict[str, Any] | None = Field(
        default=None, examples=[{"setpoint_temperature": 14, "setpoint_humidity": 80}]
    )
    timers: dict[str, Any] | None = Field(
        default=None, examples=[{"exhaust": {"on_s": 900, "off_s": 2700}}]
    )
    defrost: dict[str, Any] | None = None
    compressor_check: dict[str, Any] | None = None
    monitoring: dict[str, Any] | None = None
    mithermometer: dict[str, Any] | None = Field(default=None, examples=[{"warn_after_min": 30}])
    switch: dict[str, Any] | None = None
    buzzer: dict[str, Any] | None = None
    notifications: dict[str, Any] | None = Field(
        default=None, examples=[{"events": {"power_failed": ["email", "pushover"]}}]
    )
    system: dict[str, Any] | None = Field(default=None, examples=[{"language": "en"}])
    program_phase: bool = False
    """Also store the changed mode, setpoints and fan times in the running phase of the
    aging program, so that it keeps them (also after a restart). Only while one runs."""


def _read(conn: sqlite3.Connection) -> SettingsOut:
    setup = control_settings.load(conn)
    models = edit.effective(setup)
    problems = [
        problem
        for problem in (
            setup.problem if setup.climate is None else "",
            setup.timers_problem,
            setup.defrost_problem,
            setup.compressor_check_problem,
            setup.monitoring_problem,
            setup.mithermometer_problem,
            setup.switch_problem,
            setup.buzzer_problem,
            setup.notifications_problem,
            setup.system_problem,
        )
        if problem
    ]
    return SettingsOut(
        values=SettingsValues.model_validate(models),
        source=setup.source,
        problems=problems,
        problems_en=[translated(problem) for problem in problems],
        program=program_commands.running_note(conn),
    )


@router.get("", summary="Alle Einstellungen der Regelung, wie sie gelten")
async def get_settings(cabinet: CabinetDep) -> SettingsOut:
    return await cabinet.db.read(_read)


@router.patch(
    "",
    summary="Einstellungen ändern",
    description=(
        "Nur die angegebenen Werte ändern sich. Alles wird geprüft und in einer "
        "Transaktion gespeichert, sonst nichts; der Dienst nimmt es sofort. "
        "`mithermometer`, `switch`, `buzzer`, `notifications` und `system` darf nur ein Admin "
        "ändern."
    ),
    responses={
        403: {"description": "Die Rolle reicht für diese Einstellungen nicht."},
        422: {"description": "Ein Wert ist ungültig; nichts wurde gespeichert."},
    },
)
async def change_settings(
    body: SettingsChange, session: CurrentSession, cabinet: CabinetDep
) -> SettingsChanged:
    changes = body.model_dump(exclude_none=True, exclude={"program_phase"})
    if changes.keys() & permissions.ADMIN_SETTINGS and not session.user.role.includes(Role.ADMIN):
        raise forbidden(Role.ADMIN)
    language = (body.system or {}).get("language")
    if isinstance(language, str) and not translate.exists(language):
        raise problem(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Die Sprache „{language}“ gibt es nicht."
        )
    try:
        result = await cabinet.change_settings(changes, program_phase=body.program_phase)
    except edit.EditError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    current = await cabinet.db.read(_read)
    return SettingsChanged(
        values=current.values,
        source=current.source,
        problems=current.problems,
        problems_en=current.problems_en,
        program=current.program,
        changed=result.text,
    )
