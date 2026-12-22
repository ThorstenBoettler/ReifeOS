# SPDX-License-Identifier: GPL-3.0-only
"""What the service is, and the Pi's clock, restart and power off (step 3.5)."""

import asyncio
import time
import zoneinfo
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from reifeos.api.auth import NOT_LOGGED_IN, Context
from reifeos.api.common import HELPER_RESPONSES, HelperDep, ask, checked
from reifeos.config import SENSOR_ADDRESSES
from reifeos.helper import checks

router = APIRouter(prefix="/api/system", tags=["System"])


class SystemInfo(BaseModel):
    version: str
    hardware: str
    """``simulator`` or ``raspberry_pi``."""
    started_at: int
    """When the service started, unix seconds."""


@router.get(
    "",
    summary="Version, Hardware und Start des Dienstes",
    responses={401: {"description": NOT_LOGGED_IN}},
)
async def get_system(ctx: Context) -> SystemInfo:
    return SystemInfo(version=ctx.version, hardware=ctx.hardware, started_at=ctx.started_at)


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
