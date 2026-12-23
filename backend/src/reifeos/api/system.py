# SPDX-License-Identifier: GPL-3.0-only
"""What the service is, its parts, and the Pi's clock, restart and power off (3.5, 4.6)."""

import asyncio
import socket
import time
import zoneinfo
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos.api.auth import NOT_LOGGED_IN, Context
from reifeos.api.common import HELPER_RESPONSES, HelperDep, ask, checked, problem
from reifeos.config import (
    DEFAULT_CONFIG_PATH,
    SENSOR_ADDRESSES,
    ClimateSensorType,
    ExternalSensorType,
)
from reifeos.helper import checks
from reifeos.helper.hardware import validated
from reifeos.helper.journal import MAX_LINES

router = APIRouter(prefix="/api/system", tags=["System"])


class SystemInfo(BaseModel):
    version: str
    hardware: str
    """``simulator`` or ``raspberry_pi``."""
    started_at: int
    """When the service started, unix seconds."""
    hostname: str
    """The Pi's name in the network, e.g. ``reifeos`` (then ``reifeos.local``)."""


@router.get(
    "",
    summary="Version, Hardware und Start des Dienstes",
    responses={401: {"description": NOT_LOGGED_IN}},
)
async def get_system(ctx: Context) -> SystemInfo:
    return SystemInfo(
        version=ctx.version,
        hardware=ctx.hardware,
        started_at=ctx.started_at,
        hostname=socket.gethostname(),
    )


class SensorType(BaseModel):
    value: str
    label: str
    """As printed on the sensor, e.g. ``SHT3x``."""
    addresses: list[int]
    """The I2C addresses it can have, the usual one first."""


class HardwareOut(BaseModel):
    settings: dict[str, Any]
    """The ``[hardware]`` part of the configuration the service runs with: every key, with
    its default where the file has none."""
    config_file: str | None
    """Where it comes from, e.g. ``/etc/reifeos/reifeos.toml``."""
    sensor_types: list[SensorType]
    """The I2C climate sensors (the external one can also be ``mithermometer``)."""


@router.get(
    "/hardware",
    summary="Welche Hardware der Dienst nutzt (Abschnitt [hardware] der Konfiguration)",
    responses={401: {"description": NOT_LOGGED_IN}},
)
async def get_hardware(ctx: Context) -> HardwareOut:
    return HardwareOut(
        settings=ctx.hardware_settings.model_dump(mode="json"),
        config_file=None if ctx.config_file is None else str(ctx.config_file),
        sensor_types=[
            SensorType(value=kind.value, label=kind.label, addresses=list(addresses))
            for kind, addresses in SENSOR_ADDRESSES.items()
        ],
    )


class HardwareIn(BaseModel):
    """The parts that can change in the browser; what is left out stays."""

    model_config = ConfigDict(extra="forbid")

    sensor_type: ClimateSensorType | None = None
    sensor_address: int | None = None
    """``null``: the usual address of the type."""
    external_sensor: bool | None = None
    external_sensor_type: ExternalSensorType | None = None
    external_sensor_address: int | None = None
    mithermometer: str | None = Field(default=None, max_length=64)
    meat_probes: int | None = Field(default=None, ge=0, le=4)
    current_sensor: bool | None = None
    scales: int | None = Field(default=None, ge=0, le=2)
    display: bool | None = None
    camera: bool | None = None


NULLABLE = frozenset({"sensor_address", "external_sensor_address", "mithermometer"})


class HardwareChangeOut(BaseModel):
    restarting: bool
    """``false``: nothing differed, nothing was written."""
    in_s: float
    """The service restarts after this many seconds."""


class HardwareChangeResult(BaseModel):
    ok: bool
    """The service runs with the new parts; ``false``: the old ones are back."""
    message: str
    keys: list[str]
    at: int


@router.put(
    "/hardware",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Verbaute Komponenten ändern; ReifeOS startet danach neu",
    description=(
        "Der Systemhelfer schreibt die Werte in den Abschnitt [hardware] von "
        f"{DEFAULT_CONFIG_PATH} (die alte Datei bleibt als reifeos.toml.bak) und startet "
        "den Dienst neu. Läuft er mit den neuen Komponenten nicht an, gilt die alte Datei wieder; "
        "das Ergebnis steht danach in GET /api/system/hardware/change."
    ),
    responses={
        **HELPER_RESPONSES,
        409: {"description": f"Der Dienst läuft nicht mit {DEFAULT_CONFIG_PATH}."},
        422: {"description": "Die Komponenten passen so nicht zusammen, der Grund steht dabei."},
    },
)
async def put_hardware(body: HardwareIn, helper: HelperDep, ctx: Context) -> HardwareChangeOut:
    changes = body.model_dump(mode="json", exclude_unset=True)
    for key, value in changes.items():
        if value is None and key not in NULLABLE:
            raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} braucht einen Wert.")
    current = ctx.hardware_settings.model_dump(mode="json")
    differs = {key: value for key, value in changes.items() if current.get(key) != value}
    if not differs:
        return HardwareChangeOut(restarting=False, in_s=0)
    checked(lambda _: validated(current, differs), None)
    config = ctx.config_file
    if config is None or config.resolve() != DEFAULT_CONFIG_PATH.resolve():
        raise problem(
            status.HTTP_409_CONFLICT,
            f"Im Browser geht das nur, wenn ReifeOS mit {DEFAULT_CONFIG_PATH} läuft "
            f"(hier: {config or 'ohne Datei'}). Bitte die Datei von Hand ändern.",
        )
    answer = await ask(helper, "hardware.configure", {"changes": differs})
    await ctx.events.emit(
        "hardware_changed",
        "info",
        f"Verbaute Komponenten geändert (im Browser): {', '.join(sorted(differs))}. "
        "ReifeOS startet neu.",
    )
    return HardwareChangeOut(restarting=True, in_s=float(answer["in_s"]))


@router.get(
    "/hardware/change",
    summary="Ergebnis der letzten Änderung der Komponenten seit dem Start des Pi",
    responses=HELPER_RESPONSES,
)
async def get_hardware_change(helper: HelperDep) -> HardwareChangeResult | None:
    value = await ask(helper, "hardware.status")
    return None if value is None else HardwareChangeResult.model_validate(value)


class LogOut(BaseModel):
    unit: Literal["reifeos", "helper"]
    lines: list[str]
    """Oldest first, as journalctl writes them: time, program, message."""
    truncated: bool
    """Older lines were left out, because an answer of the helper is at most 64 KiB."""


@router.get(
    "/log",
    summary="Die neuesten Zeilen aus dem Protokoll des Dienstes oder des Systemhelfers",
    description=(
        "Was ReifeOS zur Fehlersuche ins Journal schreibt (journalctl -u reifeos), gelesen "
        "vom Systemhelfer. Die Meldungen für Menschen stehen unter GET /api/events."
    ),
    responses=HELPER_RESPONSES,
)
async def get_log(
    helper: HelperDep,
    unit: Literal["reifeos", "helper"] = "reifeos",
    lines: Annotated[int, Query(ge=1, le=MAX_LINES)] = 200,
    warnings: Annotated[bool, Query(description="Nur Warnungen und Fehler")] = False,
) -> LogOut:
    answer = await ask(helper, "log.read", {"unit": unit, "lines": lines, "warnings": warnings})
    return LogOut.model_validate(answer)


class TimeStatus(BaseModel):
    time: int
    """The Pi's clock, unix seconds."""
    timezone: str
    ntp: bool
    """The clock is set from the internet when there is one."""
    synchronized: bool
    """It is set from the internet right now; then it cannot be set by hand."""


class TimeIn(BaseModel):
    time: int
    """Unix seconds, usually the browser's ``Math.round(Date.now() / 1000)``."""


class ZoneIn(BaseModel):
    zone: str
    """For example ``Europe/Berlin``, see ``GET /api/system/time/zones``."""


class PowerOut(BaseModel):
    in_s: float
    """The Pi goes after this many seconds."""


@router.get("/time", summary="Uhrzeit und Zeitzone des Pi", responses=HELPER_RESPONSES)
async def get_time(helper: HelperDep) -> TimeStatus:
    return TimeStatus.model_validate(await ask(helper, "time.status"))


@router.put(
    "/time",
    summary="Uhr stellen",
    description=(
        "Für den Pi ohne Internet (im Hotspot): Er hat keine Uhr mit Batterie. Solange die "
        "Uhr über das Internet gestellt wird, geht es nicht (409)."
    ),
    responses=HELPER_RESPONSES,
)
async def put_time(body: TimeIn, helper: HelperDep, ctx: Context) -> TimeStatus:
    timestamp = checked(checks.timestamp, body.time)
    await ask(helper, "time.set", {"time": timestamp})
    shown = time.strftime("%d.%m.%Y %H:%M", time.localtime(timestamp))
    await ctx.events.emit("clock_set", "info", f"Uhr auf {shown} gestellt (im Browser).")
    return TimeStatus.model_validate(await ask(helper, "time.status"))


@router.get("/time/zones", summary="Die Zeitzonen, die der Pi kennt")
async def get_zones() -> list[str]:
    zones = await asyncio.to_thread(zoneinfo.available_timezones)
    return sorted(zone for zone in zones if "/" in zone or zone == "UTC")


@router.put("/time/zone", summary="Zeitzone einstellen", responses=HELPER_RESPONSES)
async def put_zone(body: ZoneIn, helper: HelperDep, ctx: Context) -> TimeStatus:
    zone = checked(checks.zone, body.zone)
    await ask(helper, "time.zone", {"zone": zone})
    time.tzset()  # local times of the service (messages, logs) follow at once
    await ctx.events.emit("clock_set", "info", f"Zeitzone {zone} eingestellt (im Browser).")
    return TimeStatus.model_validate(await ask(helper, "time.status"))


@router.post(
    "/reboot",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Pi neu starten",
    description="Antwortet sofort; zwei Sekunden später startet der Pi neu.",
    responses=HELPER_RESPONSES,
)
async def reboot(helper: HelperDep, ctx: Context) -> PowerOut:
    await ctx.events.emit("system_reboot", "info", "Neustart des Pi (im Browser).")
    return PowerOut.model_validate(await ask(helper, "system.reboot"))


@router.post(
    "/poweroff",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Pi herunterfahren",
    description=(
        "Antwortet sofort; zwei Sekunden später fährt der Pi herunter. Danach regelt nichts "
        "mehr, bis jemand den Strom aus- und wieder einschaltet."
    ),
    responses=HELPER_RESPONSES,
)
async def poweroff(helper: HelperDep, ctx: Context) -> PowerOut:
    await ctx.events.emit("system_poweroff", "warning", "Pi heruntergefahren (im Browser).")
    return PowerOut.model_validate(await ask(helper, "system.poweroff"))
