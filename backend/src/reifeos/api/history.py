# SPDX-License-Identifier: GPL-3.0-only
"""History for charts, and the events (step 3.2).

Charts get at most ``points`` values per series: the Pi averages the measurements over
equal stretches of time and says per relay how much of each stretch it was on. A phone
can then show 30 days without loading 40,000 measurements. The series are columns
(``ts``, ``temperature``, ...), as chart libraries take them.
"""

import csv
import functools
import io
import math
import sqlite3
from collections.abc import AsyncIterator, Iterable
from datetime import datetime
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Path, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.cabinet import Cabinet
from reifeos.db import history
from reifeos.db.history import Event, Measurement
from reifeos.hardware import Relay
from reifeos.translate import event_text

router = APIRouter(prefix="/api", tags=["Verlauf"], responses=RESPONSES)

DEFAULT_SPAN_S = 86_400
DEFAULT_POINTS = 500
MAX_POINTS = 2000


class MeasurementSeries(BaseModel):
    start: int
    end: int
    bucket_s: int
    """Each value is the mean over this many seconds."""
    ts: list[int]
    """Mean time of the measurements in each value; a stretch without any is left out."""
    temperature: list[float | None]
    humidity: list[float | None]
    temperature_ext: list[float | None]
    humidity_ext: list[float | None]
    meat_1: list[float | None]
    meat_2: list[float | None]
    meat_3: list[float | None]
    meat_4: list[float | None]
    weight_1: list[float | None]
    weight_2: list[float | None]
    compressor_current: list[float | None]
    setpoint_temperature: list[float | None]
    setpoint_humidity: list[float | None]
    defrosting: list[float | None]
    """Share of each stretch spent defrosting, 0 to 1."""


class RelaySeries(BaseModel):
    start: int
    end: int
    """Up to now at most."""
    bucket_s: int
    ts: list[int]
    """Start of each stretch."""
    relays: dict[str, list[float]]
    """Per relay the share of each stretch it was on, 0 to 1."""


Start = Annotated[
    int | None, Query(ge=0, description="Unix-Sekunden; ohne: 24 Stunden vor dem Ende")
]
End = Annotated[int | None, Query(ge=1, description="Unix-Sekunden, ausschließlich; ohne: jetzt")]
Points = Annotated[
    int, Query(ge=10, le=MAX_POINTS, description="Höchstens so viele Werte je Reihe")
]


def _span(cabinet: Cabinet, start: int | None, end: int | None) -> tuple[int, int]:
    end = end if end is not None else math.ceil(cabinet.wall_clock())
    start = start if start is not None else end - DEFAULT_SPAN_S
    if start >= end:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, "Der Anfang muss vor dem Ende liegen.")
    return start, end


def _bucket_s(start: int, end: int, points: int) -> int:
    return max(math.ceil((end - start) / points), 1)


@router.get("/history/measurements", summary="Messwerte für Diagramme, ausgedünnt")
async def get_measurements(
    cabinet: CabinetDep, start: Start = None, end: End = None, points: Points = DEFAULT_POINTS
) -> MeasurementSeries:
    start, end = _span(cabinet, start, end)
    bucket_s = _bucket_s(start, end, points)
    rows = await cabinet.db.read(lambda c: history.measurement_means(c, start, end, bucket_s))
    columns: dict[str, list[Any]] = {name: [] for name in Measurement.__dataclass_fields__}
    for row in rows:
        for name, values in columns.items():
            values.append(getattr(row, name))
    return MeasurementSeries(start=start, end=end, bucket_s=bucket_s, **columns)


@router.get("/history/relays", summary="Relais für Diagramme: Anteil eingeschaltet")
async def get_relays(
    cabinet: CabinetDep, start: Start = None, end: End = None, points: Points = DEFAULT_POINTS
) -> RelaySeries:
    start, end = _span(cabinet, start, end)
    end = min(end, max(math.ceil(cabinet.wall_clock()), start + 1))
    bucket_s = _bucket_s(start, end, points)
    names = [str(relay) for relay in Relay]
    duty = await cabinet.db.read(lambda c: history.relay_duty(c, names, start, end, bucket_s))
    return RelaySeries(
        start=start,
        end=end,
        bucket_s=bucket_s,
        ts=list(range(start, end, bucket_s)),
        relays=duty,
    )


# --- events -------------------------------------------------------------------------------


class EventOut(BaseModel):
    id: int
    ts: int
    kind: str
    """What happened, e.g. ``sensor_failed``, ``program_phase``, ``settings_changed``."""
    severity: str
    """``info``, ``warning`` or ``alarm``."""
    message: str
    """What the service stored, in German; empty for some kinds."""
    message_en: str
    """The same in English; German where there is no translation."""
    data: dict[str, Any]
    acknowledged_at: int | None
    """When it was marked as seen; ``null``: not yet."""


class Acknowledged(BaseModel):
    acknowledged: int


EVENT_NOT_FOUND = "Ein Ereignis {id} gibt es nicht."


@router.get("/events", summary="Ereignisse, die neuesten zuerst")
async def get_events(
    cabinet: CabinetDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: Annotated[
        int | None, Query(ge=1, description="Nächste Seite: die Ereignisse vor dieser Nummer")
    ] = None,
    open_only: Annotated[
        bool, Query(alias="open", description="Nur die noch nicht gesehenen")
    ] = False,
) -> list[EventOut]:
    events = await cabinet.db.read(
        lambda c: history.event_page(c, limit, before, unacknowledged_only=open_only)
    )
    return [
        EventOut(
            id=e.id,
            ts=e.ts,
            kind=e.kind,
            severity=e.severity,
            message=e.message,
            message_en=event_text(e.kind, e.message),
            data=e.data,
            acknowledged_at=e.acknowledged_at,
        )
        for e in events
    ]


EXPORT_PAGE: Final = 500
"""Events read from the database at a time while the file goes out."""
type Language = Literal["de", "en"]
EXPORT_HEADER: Final[dict[Language, list[str]]] = {
    "de": ["Zeit", "Schwere", "Art", "Meldung", "Gesehen"],
    "en": ["Time", "Severity", "Kind", "Message", "Seen"],
}
SEVERITY_NAMES: Final[dict[Language, dict[str, str]]] = {
    "de": {"info": "Info", "warning": "Warnung", "alarm": "Alarm"},
    "en": {"info": "Info", "warning": "Warning", "alarm": "Alarm"},
}
EXPORT_NAMES: Final[dict[Language, str]] = {"de": "ereignisse", "en": "events"}
_FORMULA_START: Final = ("=", "+", "-", "@", "\t", "\r")


def _local(ts: int | None) -> str:
    """The Pi's local time, as a spreadsheet reads it."""
    return "" if ts is None else datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _cell(text: str) -> str:
    """A text that a spreadsheet does not take for a formula (program names come from people)."""
    return f"'{text}" if text.startswith(_FORMULA_START) else text


def _export_page(conn: sqlite3.Connection, before: int | None) -> list[Event]:
    return history.event_page(conn, EXPORT_PAGE, before)


def events_csv(events: Iterable[Event], header: bool = False, language: Language = "de") -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if header:
        writer.writerow(EXPORT_HEADER[language])
    names = SEVERITY_NAMES[language]
    for event in events:
        message = event.message if language == "de" else event_text(event.kind, event.message)
        writer.writerow(
            [
                _local(event.ts),
                names.get(event.severity, event.severity),
                event.kind,
                _cell(message),
                _local(event.acknowledged_at),
            ]
        )
    return buffer.getvalue()


@router.get(
    "/events/export",
    summary="Alle Ereignisse als CSV-Datei, die neuesten zuerst",
    description="Wie Pi-Agers „Logdateien speichern“. Zeiten in der Zeitzone des Pi.",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "Die Datei"}},
)
async def export_events(
    cabinet: CabinetDep,
    language: Annotated[
        Language, Query(alias="lang", description="Sprache der Überschriften und Meldungen")
    ] = "de",
) -> StreamingResponse:
    async def pages() -> AsyncIterator[str]:
        # the byte order mark tells spreadsheets that the file is UTF-8 (Umlaute, °C)
        yield "\ufeff" + events_csv([], header=True, language=language)
        before: int | None = None
        while True:
            page = await cabinet.db.read(functools.partial(_export_page, before=before))
            if page:
                yield events_csv(page, language=language)
            if len(page) < EXPORT_PAGE:
                return
            before = page[-1].id

    day = datetime.fromtimestamp(cabinet.wall_clock()).strftime("%Y-%m-%d")
    name = f"reifeos-{EXPORT_NAMES[language]}-{day}.csv"
    return StreamingResponse(
        pages(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post(
    "/events/{event_id}/acknowledge",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Ereignis als gesehen markieren",
    responses={404: {"description": EVENT_NOT_FOUND}},
)
async def acknowledge_event(event_id: Annotated[int, Path(ge=1)], cabinet: CabinetDep) -> Response:
    def acknowledge(conn: sqlite3.Connection) -> bool:
        if history.acknowledge_event(conn, event_id):
            return True
        return conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone() is not None

    if not await cabinet.db.write(acknowledge):
        raise problem(status.HTTP_404_NOT_FOUND, EVENT_NOT_FOUND.format(id=event_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/events/acknowledge", summary="Alle Ereignisse als gesehen markieren")
async def acknowledge_all(cabinet: CabinetDep) -> Acknowledged:
    return Acknowledged(acknowledged=await cabinet.db.write(history.acknowledge_all))
