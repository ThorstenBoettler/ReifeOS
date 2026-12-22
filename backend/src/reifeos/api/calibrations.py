# SPDX-License-Identifier: GPL-3.0-only
"""Calibrations: humidity offsets, probe types, scales with tare (step 3.2).

Every change is stored and used by the running service at once. Calibrating a scale
takes two steps, as in Pi-Ager's wizard: tare it empty, then put a known weight on it
and send that weight.
"""

import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.cabinet import Cabinet, CalibrationError, NotPossibleError
from reifeos.control import settings as control_settings
from reifeos.db import calibrations
from reifeos.db._common import JsonValue
from reifeos.hardware.hx711 import ScaleCalibration, scale_calibration
from reifeos.hardware.interfaces import SensorError
from reifeos.hardware.mcp3204 import CHANNELS, CURRENT_CHANNEL, PROBE_TYPES, CurrentType

router = APIRouter(prefix="/api/calibrations", tags=["Kalibrierung"], responses=RESPONSES)

SCALES = 2
"""Scales Pi-Ager knows."""
MAX_HUMIDITY_OFFSET = 30.0


class ProbeOut(BaseModel):
    channel: int
    type: int | None
    """Number of the probe type (``GET /api/calibrations/probe-types``), ``null``: none."""
    name: str | None


class ScaleOut(BaseModel):
    number: int
    reference_unit: float | None
    """``null``: not calibrated, the scale shows raw values."""
    offset: float | None
    """Zero point in grams."""
    present: bool
    """The service reads this scale."""


class CalibrationsOut(BaseModel):
    humidity_offsets: dict[str, float]
    """Percent RH added to ``climate`` and ``climate_external``."""
    meat_probes: list[ProbeOut]
    scales: list[ScaleOut]


class ProbeType(BaseModel):
    number: int
    name: str
    kind: Literal["ntc", "current"]
    """``current``: a current transducer, only on channel 4."""


class HumidityOffset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    humidity_offset: float = Field(ge=-MAX_HUMIDITY_OFFSET, le=MAX_HUMIDITY_OFFSET)


class ProbeTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: int | None = Field(ge=1)
    """``null`` removes the type: the channel shows nothing."""


class ScaleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_unit: float
    offset: float


class Weight(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weight_g: float = Field(gt=0, le=1_000_000)


def _type_id(value: dict[str, JsonValue] | None) -> int | None:
    item = value.get("type_id") if value else None
    return item if isinstance(item, int) and not isinstance(item, bool) else None


def _read(conn: sqlite3.Connection, present_scales: int) -> CalibrationsOut:
    stored = calibrations.get_all(conn)
    offsets = control_settings.load(conn).humidity_offsets
    probes = []
    for channel in range(1, CHANNELS + 1):
        value = stored.get(f"meat_probe_{channel}")
        name = value.get("name") if value else None
        probes.append(
            ProbeOut(
                channel=channel,
                type=_type_id(value),
                name=str(name) if name is not None else None,
            )
        )
    scales = []
    for number in range(1, SCALES + 1):
        calibration, missing = scale_calibration(number, stored)
        scales.append(
            ScaleOut(
                number=number,
                reference_unit=None if missing else calibration.reference_unit,
                offset=None if missing else calibration.offset,
                present=number <= present_scales,
            )
        )
    return CalibrationsOut(
        humidity_offsets={
            sensor: offsets.get(sensor, 0.0) for sensor in control_settings.CLIMATE_SENSORS
        },
        meat_probes=probes,
        scales=scales,
    )


async def _current(cabinet: Cabinet) -> CalibrationsOut:
    present = len(cabinet.core.hardware.scales)
    return await cabinet.db.read(lambda conn: _read(conn, present))


def _failed(exc: Exception) -> Exception:
    if isinstance(exc, NotPossibleError):
        return problem(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, CalibrationError):
        return problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    if isinstance(exc, SensorError):
        return problem(status.HTTP_503_SERVICE_UNAVAILABLE, f"{exc} Nichts geändert.")
    return exc


@router.get("", summary="Alle Kalibrierungen")
async def get_calibrations(cabinet: CabinetDep) -> CalibrationsOut:
    return await _current(cabinet)


@router.get("/probe-types", summary="Die Fühlertypen (wie Pi-Ager)")
async def get_probe_types() -> list[ProbeType]:
    return [
        ProbeType(
            number=number,
            name=probe.name,
            kind="current" if isinstance(probe, CurrentType) else "ntc",
        )
        for number, probe in PROBE_TYPES.items()
    ]


Sensor = Annotated[
    Literal["climate", "climate_external"],
    Path(description="`climate` (Schrank) oder `climate_external` (außen)"),
]


@router.put("/humidity/{sensor}", summary="Feuchte eines Klimasensors korrigieren")
async def set_humidity_offset(
    sensor: Sensor, body: HumidityOffset, cabinet: CabinetDep
) -> CalibrationsOut:
    await cabinet.set_humidity_offset(sensor, body.humidity_offset)
    return await _current(cabinet)


Channel = Annotated[int, Path(ge=1, le=CHANNELS, description="Kanal des Fühlers, 1 bis 4")]


@router.put(
    "/probes/{channel}",
    summary="Fühlertyp eines Kanals einstellen",
    description=f"Einen Stromsensor gibt es nur an Kanal {CURRENT_CHANNEL}.",
    responses={422: {"description": "Den Typ gibt es nicht, oder nicht an diesem Kanal."}},
)
async def set_probe_type(
    channel: Channel, body: ProbeTypeIn, cabinet: CabinetDep
) -> CalibrationsOut:
    try:
        await cabinet.set_probe_type(channel, body.type)
    except CalibrationError as exc:
        raise _failed(exc) from None
    return await _current(cabinet)


Number = Annotated[int, Path(ge=1, le=SCALES, description="Waage 1 oder 2")]
SCALE_RESPONSES: dict[int | str, dict[str, str]] = {
    409: {"description": "Die Waage gibt es nicht, oder sie ist nicht tariert."},
    503: {"description": "Die Waage antwortet nicht."},
}


@router.put(
    "/scales/{number}",
    summary="Referenzwert und Nullpunkt einer Waage eintragen",
    responses=SCALE_RESPONSES,
)
async def set_scale(number: Number, body: ScaleIn, cabinet: CabinetDep) -> CalibrationsOut:
    try:
        await cabinet.set_scale_calibration(
            number, ScaleCalibration(body.reference_unit, body.offset)
        )
    except (CalibrationError, SensorError) as exc:
        raise _failed(exc) from None
    return await _current(cabinet)


@router.post(
    "/scales/{number}/tare",
    summary="Waage tarieren: was jetzt draufliegt, gilt als 0 g",
    description="Auch der erste Schritt einer Kalibrierung, dann mit leerer Waage.",
    responses=SCALE_RESPONSES,
)
async def tare_scale(number: Number, cabinet: CabinetDep) -> CalibrationsOut:
    try:
        await cabinet.tare_scale(number)
    except (CalibrationError, SensorError) as exc:
        raise _failed(exc) from None
    return await _current(cabinet)


@router.post(
    "/scales/{number}/calibrate",
    summary="Waage kalibrieren, zweiter Schritt: mit bekanntem Gewicht",
    description=(
        "Vorher die leere Waage tarieren (höchstens 15 Minuten vorher), dann das Gewicht "
        "auflegen und es hier angeben."
    ),
    responses=SCALE_RESPONSES,
)
async def calibrate_scale(number: Number, body: Weight, cabinet: CabinetDep) -> CalibrationsOut:
    try:
        await cabinet.calibrate_scale(number, body.weight_g)
    except (CalibrationError, SensorError) as exc:
        raise _failed(exc) from None
    return await _current(cabinet)
