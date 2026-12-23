# SPDX-License-Identifier: GPL-3.0-only
"""The report of a curing run on paper: A4 pages with key figures, phases, charts and tables.

It looks like the web interface in its light theme: the same font, the same colour for each
measurement. Every line in the charts is solid (never dashed); behind temperature and
humidity a light band shows the lowest and highest value, since the lines are means.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from reifeos.control.describe import FAN_NAMES, fan_text, mode_text
from reifeos.db.programs import Phase
from reifeos.report.data import PROBES, WEIGHTS, Extent, PhaseReport, Report, Stretch, Switching
from reifeos.report.pdf import A4, MM, Align, FontName, Page, Pdf, tint

INK: Final = "#1d2a28"
INK_2: Final = "#53635f"
INK_3: Final = "#80908b"
LINE: Final = "#d2dad3"
SOFT: Final = "#eff3ee"
ACCENT: Final = "#8a2e3b"
WARN: Final = "#b36b00"
CRIT: Final = "#b3262f"
TEMPERATURE, TEMPERATURE_OUT = "#b86e12", "#008b7f"
HUMIDITY, HUMIDITY_OUT = "#1f6ea8", "#2f6419"
WEIGHT_COLORS: Final = ("#6a4ce2", "#ec4b7c")
PROBE_COLORS: Final = ("#8a2e3b", "#6684fb", "#8e9736", "#5c409a")
"""As in ``frontend/src/styles/base.css``."""

RELAY_NAMES: Final = {
    "cooling": "Kühlung",
    "heating": "Heizung",
    "humidifier": "Befeuchter",
    "dehumidifier": "Entfeuchter",
    "circulation_fan": "Umluft",
    "exhaust_fan": "Abluft",
    "light": "Licht",
    "uv": "UV-Licht",
}
WEEKDAYS: Final = ("Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So.")
DASH: Final = "\u2013"
TIMES: Final = "\u00d7"
NONE: Final = DASH

LEFT: Final = 16 * MM
WIDTH: Final = A4[0] - 2 * LEFT
RIGHT: Final = LEFT + WIDTH
TOP: Final = 24 * MM
BOTTOM: Final = A4[1] - 18 * MM
AXIS: Final = 46.0
"""Room on the left of the charts for the numbers, and for the names of the relays."""


# --- words and numbers --------------------------------------------------------------------


def number(value: float, digits: int = 1) -> str:
    """1.234,5; a minus is a dash as wide as a plus."""
    text = f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))
    if text.startswith("-"):
        text = DASH + text[1:] if text.strip("-0.,") else text[1:]
    return text


def date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y")


def clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def moment(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")


def weekday(ts: float) -> str:
    return WEEKDAYS[datetime.fromtimestamp(ts).weekday()]


def counted(count: int, one: str, many: str) -> str:
    return f"{number(count, 0)} {one if count == 1 else many}"


def duration(seconds: float) -> str:
    """How long, in the two largest units: "28 Tage 3 h", "8 h 12 min", "45 s"."""
    if seconds < 60:
        return f"{round(seconds)} s"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        hours, rest = divmod(minutes, 60)
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    days, hours = divmod(round(minutes / 60), 24)
    text = counted(days, "Tag", "Tage")
    return f"{text} {hours} h" if hours else text


def stopwatch(seconds: int) -> str:
    """8:12 or 2:08:12"""
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def on_time(seconds: float) -> str:
    """6,2 h or 12 min, for a table."""
    return f"{number(seconds / 3600)} h" if seconds >= 3600 else duration(seconds)


def spread(extent: Extent | None, digits: int) -> str:
    if extent is None:
        return NONE
    return f"{number(extent.low, digits)} bis {number(extent.high, digits)}"


def mean(extent: Extent | None, digits: int) -> str:
    return NONE if extent is None else number(extent.mean, digits)


def percent(value: float | None) -> str:
    """The loss as a change of the weight, with its sign."""
    if value is None:
        return NONE
    text = number(-value, 1)
    return f"+{text} %" if -value >= 0.05 else f"{text} %"


def grams(value: float | None) -> str:
    return NONE if value is None else number(value, 0)


_UNIT: Final = re.compile(r"(?<=\d) (?=(?:%|°C|h|min|s|g|A|Tage?)(?!\w))")


def together(text: str) -> str:
    """Keeps a number and its unit on one line."""
    return _UNIT.sub("\u00a0", text)


def phase_name(phase: Phase, index: int) -> str:
    """The first line of the comment, else "Phase 3"."""
    lines = phase.comment.strip().splitlines()
    return lines[0].strip() if lines and lines[0].strip() else f"Phase {index}"


def phase_setup(phase: Phase) -> str:
    """Mode and fans of a phase in words."""
    parts = [] if phase.mode is None else [mode_text(phase.mode)]
    for fan, on, off in (
        ("circulation", phase.circulation_duration_s, phase.circulation_period_s),
        ("exhaust", phase.exhaust_duration_s, phase.exhaust_period_s),
    ):
        if on is not None and off is not None:
            parts.append(f"{FAN_NAMES[fan]} {fan_text(on, off)}")
    return ", ".join(parts)


def outcome(report: Report) -> str:
    """How the run went, in one sentence."""
    run, current = report.run, report.current
    total = len(run.phases)
    where = f"in Phase {current.number} von {total}" if current else "vor der ersten Phase"
    if run.running:
        return f"Läuft noch, gerade {where}. Zwischenstand vom {moment(report.end)} Uhr."
    if run.end_reason == "finished":
        return "Fertig, das Programm ist bis zum Ende gelaufen."
    if run.end_reason == "failed":
        return "Abgebrochen, das Programm konnte nicht laufen."
    return f"Angehalten {where}."


# --- flowing down the page ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Column:
    title: str
    width: float
    align: Align = "right"
    gap: float = 0.0
    """Extra room on its left, to set groups of columns apart."""


@dataclass(slots=True)
class Row:
    cells: Sequence[str]
    notes: Sequence[str] = ()
    """Lines below, in smaller letters, from the second column on."""
    strong: Sequence[int] = ()
    """Cells in bold."""
    color: str = INK


@dataclass(slots=True)
class Sheet:
    """Where the next thing goes; starts a new page when it does not fit any more."""

    pdf: Pdf
    head: str
    foot: str
    page: Page = field(init=False)
    y: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        self.pdf.total_style(7.5, "regular", INK_2)
        self.new_page()

    @property
    def room(self) -> float:
        return BOTTOM - self.y

    def new_page(self) -> None:
        first = self.pdf.page_count == 0
        page = self.page = self.pdf.page()
        self.y = TOP
        base = 14.5 * MM
        if first:
            page.hook(LEFT - 5.5, base - 15.5, 22, ACCENT)
            page.text(LEFT + 13, base, "ReifeOS", 13, "wide", INK)
            page.text(RIGHT, base, "Reifeprotokoll", 10, "regular", INK_2, "right")
        else:
            page.hook(LEFT - 3.5, base - 10, 14, ACCENT)
            page.text(LEFT + 10, base, self.head, 8, "regular", INK_2)
        y = A4[1] - 11 * MM
        page.text(LEFT, y, self.foot, 7.5, "regular", INK_2)
        words = f"Seite {self.pdf.page_count} von "
        x = RIGHT - self.pdf.text_width(words + "00", 7.5)
        page.total_pages(x + page.text(x, y, words, 7.5, "regular", INK_2), y)

    def need(self, height: float) -> bool:
        """Starts a new page if less than ``height`` is left; says whether it did."""
        if self.room >= height:
            return False
        self.new_page()
        return True

    def heading(self, text: str, about: str = "", keep: float = 60.0) -> None:
        """A heading that stays with the next ``keep`` points of what follows."""
        if not self.need(34 + keep) and self.y > TOP:
            self.y += 20
        self.y += 9
        x = LEFT + self.page.text(LEFT, self.y, text, 13, "bold", INK)
        if about:
            self.page.text(x + 8, self.y, about, 8, "regular", INK_2)
        self.y += 9

    def paragraph(self, text: str, size: float = 9, color: str = INK, width: float = WIDTH) -> None:
        for line in self.pdf.wrap(text, width, size):
            self.need(size * 1.4)
            self.y += size * 1.4
            self.page.text(LEFT, self.y, line, size, "regular", color)

    def table(self, columns: Sequence[Column], rows: Sequence[Row], size: float = 8) -> None:
        """A table; its head comes again on every page."""
        lefts = []
        x = LEFT
        for column in columns:
            x += column.gap
            lefts.append(x)
            x += column.width
        line, small = size * 1.62, size - 0.75

        def cell(index: int, y: float, text: str, size: float, font: FontName, color: str) -> None:
            column = columns[index]
            text = self.pdf.fit(text, column.width - 2, size, font)
            x = lefts[index] + (column.width if column.align == "right" else 0)
            self.page.text(x, y, text, size, font, color, column.align)

        def head() -> None:
            lines = [column.title.split("\n") for column in columns]
            deep = max(len(title) for title in lines)
            for index, title in enumerate(lines):
                for at, text in enumerate(title):
                    y = self.y + (deep - len(title) + at + 1) * 9
                    cell(index, y, text, small, "regular", INK_2)
            self.y += deep * 9 + 4
            self.page.line([(LEFT, self.y), (RIGHT, self.y)], INK_3, 0.6)

        head()
        for number_, row in enumerate(rows):
            height = line + len(row.notes) * small * 1.35 + 1.5
            if self.need(height):
                head()
            elif number_:
                self.page.line([(LEFT, self.y), (RIGHT, self.y)], LINE, 0.4)
            base = self.y + line * 0.72
            for index, text in enumerate(row.cells):
                font: FontName = "bold" if index in row.strong else "regular"
                cell(index, base, text, size, font, row.color)
            for at, note in enumerate(row.notes, 1):
                y = base + at * small * 1.35
                self.page.text(lefts[1], y, note, small, "regular", INK_2)
            self.y += height


# --- charts -------------------------------------------------------------------------------


def nice_step(span: float, parts: int) -> float:
    """A round step (1, 2 or 5 times a power of ten) for about ``parts`` lines."""
    raw = span / max(parts, 1)
    power = 10.0 ** math.floor(math.log10(raw))
    return power * next(step for step in (1, 2, 5, 10) if raw <= step * power * 1.0001)


def time_ticks(start: int, end: int, count: int = 11) -> list[tuple[int, str]]:
    """Where to label the time axis: whole days, or hours for a short run."""
    hours = (end - start) / 3600
    begin = datetime.fromtimestamp(start).replace(minute=0, second=0)
    if hours <= 3 * 24:
        step = next(h for h in (1, 2, 3, 6, 12) if hours / h <= count)
        at, pace, form = begin.replace(hour=0), timedelta(hours=step), "%H:%M"
    else:
        days = next(d for d in (1, 2, 3, 7, 14, 28, 56, 112, 365, 3650) if hours / 24 / d <= count)
        at, pace, form = begin.replace(hour=0), timedelta(days=days), "%d.%m."
        if days >= 365:
            form = "%m.%Y"
        at += timedelta(days=1)
    ticks = []
    while (ts := int(at.timestamp())) <= end:
        if ts >= start:
            ticks.append((ts, at.strftime(form)))
        at += pace
    return ticks


@dataclass(frozen=True, slots=True)
class Series:
    name: str
    column: str
    color: str
    width: float = 1.1


@dataclass(frozen=True, slots=True)
class TimeAxis:
    report: Report
    left: float = LEFT + AXIS
    right: float = RIGHT

    def x(self, ts: float) -> float:
        report = self.report
        share = (ts - report.start) / (report.end - report.start)
        return self.left + min(max(share, 0.0), 1.0) * (self.right - self.left)


def _time_labels(sheet: Sheet, axis: TimeAxis, y: float) -> None:
    """The days or hours below a chart that ends at ``y``."""
    for ts, text in time_ticks(axis.report.start, axis.report.end):
        x = axis.x(ts)
        sheet.page.line([(x, y), (x, y + 2.5)], INK_3, 0.6)
        half = sheet.pdf.text_width(text, 7) / 2
        sheet.page.text(min(x, axis.right - half), y + 9.5, text, 7, "regular", INK_2, "center")


PHASE_BAR: Final = 21.0
"""Height of the bar, with the space below it."""


def _phase_bar(sheet: Sheet, axis: TimeAxis) -> None:
    """The phases with their numbers above the charts."""
    page, y = sheet.page, sheet.y + 4
    page.text(LEFT, y + 8, "Phase", 7.25, "regular", INK_2)
    places = []
    for phase in axis.report.phases:
        if phase.stretch is not None:
            left, right = axis.x(phase.stretch.start), axis.x(phase.stretch.end)
            page.rect(left, y, max(right - left - 1, 0.6), 11, tint(ACCENT, 0.13))
            places.append((phase.number, (left + right - 1) / 2))
    # with many phases only every 5th or 10th number has room
    count = len(axis.report.phases)
    widest = sheet.pdf.text_width(str(count), 7.25, "bold") + 3
    room = (axis.right - axis.left) / count
    step = next((step for step in (1, 2, 5, 10, 20) if step * room >= widest), 50)
    free = -math.inf
    for number_, middle in places:
        half = sheet.pdf.text_width(str(number_), 7.25, "bold") / 2
        middle = min(max(middle, axis.left + half), axis.right - half)
        if middle - half > free and (number_ == 1 or number_ % step == 0):
            page.text(middle, y + 8, str(number_), 7.25, "bold", ACCENT, "center")
            free = middle + half + 1
    sheet.y += PHASE_BAR


def _legend(sheet: Sheet, title: str, unit: str, series: Sequence[Series], band: str) -> None:
    page, y = sheet.page, sheet.y + 9
    x = LEFT + page.text(LEFT, y, title, 9, "bold", INK) + 4
    x += page.text(x, y, f"in {unit}", 7.5, "regular", INK_2) + 14
    for line in series if len(series) > 1 or band else ():
        page.line([(x, y - 2.5), (x + 11, y - 2.5)], line.color, 1.6)
        x += 14
        x += page.text(x, y, line.name, 7.5, "regular", INK_2) + 11
    if band:
        page.rect(x, y - 5.5, 11, 6, tint(series[0].color, 0.25))
        page.text(x + 14, y, band, 7.5, "regular", INK_2)


CHART_HEAD: Final = 15.0
CHART_FOOT: Final = 14.0


def _chart(
    sheet: Sheet,
    axis: TimeAxis,
    title: str,
    unit: str,
    series: Sequence[Series],
    height: float,
    least: float,
    band: str = "",
) -> None:
    """One chart; ``least`` is the smallest span of the axis, ``band`` the measurement whose
    lowest and highest values lie behind its line."""
    report, page = axis.report, sheet.page
    bands = [b for b in report.buckets if band and getattr(b, band) is not None]
    if all(low == high for low, high in (getattr(b, band) for b in bands)):
        bands = []  # one measurement per point
    _legend(sheet, title, unit, series, "von … bis" if bands else "")
    top = sheet.y + CHART_HEAD
    bottom = top + height
    sheet.y = bottom + CHART_FOOT

    points = {s.column: _pieces(report, s.column) for s in series}
    values = [y for pieces in points.values() for piece in pieces for _, y in piece]
    for bucket in bands:
        values += getattr(bucket, band)
    low, high = min(values), max(values)
    if high - low < least:
        middle = (low + high) / 2
        low, high = middle - least / 2, middle + least / 2
    pad = (high - low) * 0.05
    low, high = low - pad, high + pad

    def at(value: float) -> float:
        return bottom - (value - low) / (high - low) * height

    step = nice_step(high - low, max(2, round(height / 24)))
    line = math.ceil(low / step) * step
    while line <= high:
        page.line([(axis.left, at(line)), (axis.right, at(line))], LINE, 0.4)
        digits = 0 if step >= 1 else 1 if step >= 0.1 else 2
        page.text(axis.left - 5, at(line) + 2.4, number(line, digits), 7, "regular", INK_2, "right")
        line += step
    for phase in report.phases:  # where a phase begins
        if phase.stretch is not None and phase.stretch.start > report.start:
            x = axis.x(phase.stretch.start) - 0.5
            page.line([(x, top), (x, bottom)], tint(ACCENT, 0.25), 0.4)
    page.line([(axis.left, bottom), (axis.right, bottom)], INK_3, 0.6)
    _time_labels(sheet, axis, bottom)

    for piece in _runs(bands, report):
        if len(piece) < 2:
            continue
        upper = [(axis.x(b.ts), at(getattr(b, band)[1])) for b in piece]
        lower = [(axis.x(b.ts), at(getattr(b, band)[0])) for b in reversed(piece)]
        page.fill([*upper, *lower], tint(series[0].color, 0.25))
    for one in reversed(series):  # the first one on top
        for points_ in points[one.column]:
            path = [(axis.x(ts), at(value)) for ts, value in points_]
            if len(path) == 1:  # a single value between two gaps
                x, y = path[0]
                path = [(x - 0.6, y), (x + 0.6, y)]
            page.line(path, one.color, one.width)


def _runs[T](
    items: Sequence[T], report: Report, ts: Callable[[T], float] | None = None
) -> list[list[T]]:
    """``items`` cut where there is a gap."""
    when: Callable[[T], float] = ts or (lambda item: float(item.ts))  # type: ignore[attr-defined]
    pieces: list[list[T]] = []
    last = -math.inf
    for item in items:
        if when(item) - last > 2.5 * report.bucket_s:
            pieces.append([])
        pieces[-1].append(item)
        last = when(item)
    return pieces


def _pieces(report: Report, column: str) -> list[list[tuple[float, float]]]:
    points = [(b.ts, b.means[column]) for b in report.buckets if column in b.means]
    return _runs(points, report, lambda point: point[0])


def _relay_strips(sheet: Sheet, axis: TimeAxis) -> None:
    report, page = axis.report, sheet.page
    y = sheet.y + 9
    x = LEFT + page.text(LEFT, y, "Schaltungen", 9, "bold", INK) + 6
    page.text(x, y, "je dunkler, desto länger war es im Abschnitt an", 7.5, "regular", INK_2)
    left = axis.left
    scale = (axis.right - left) / (report.end - report.start)
    top = sheet.y + CHART_HEAD
    for index, (relay, duty) in enumerate(report.duty.items()):
        row = top + index * 11
        page.text(LEFT, row + 6.6, RELAY_NAMES.get(relay, relay), 7.25, "regular", INK_2)
        page.rect(left, row, axis.right - left, 8, SOFT)
        shades = [math.ceil(share * 8) for share in duty]
        begin = 0
        for bucket in range(1, len(shades) + 1):
            if bucket < len(shades) and shades[bucket] == shades[begin]:
                continue
            if shades[begin]:
                a = begin * report.bucket_s * scale
                b = min(bucket * report.bucket_s, report.end - report.start) * scale
                color = tint(INK, 0.15 + 0.85 * shades[begin] / 8)
                page.rect(left + a, row, max(b - a, 0.25), 8, color)
            begin = bucket
    bottom = top + len(report.duty) * 11
    _time_labels(sheet, axis, bottom - 1.5)
    sheet.y = bottom + CHART_FOOT


# --- the parts of the report --------------------------------------------------------------


def _title(sheet: Sheet, report: Report) -> None:
    for line in sheet.pdf.wrap(report.run.program_name, WIDTH, 24, "narrow")[:3]:
        sheet.y += 25
        sheet.page.text(LEFT, sheet.y, line, 24, "narrow", INK)
    sheet.y += 4
    sheet.paragraph(outcome(report), 10)
    if report.description.strip():
        sheet.y += 3
        sheet.paragraph(report.description, 8.5, INK_2, WIDTH * 0.85)


def _facts(report: Report) -> list[tuple[str, str, str]]:
    """The key figures: what, value, and a line below."""
    run, whole = report.run, report.whole
    planned = sum(phase.duration_hours or 0 for phase in run.phases)
    reached = sum(phase.stretch is not None for phase in report.phases)
    ended = "Stand" if run.running else "Ende"
    ends = {
        "": "läuft gerade",
        "finished": "alle geplanten",
        "stopped": "dann angehalten",
        "failed": "dann abgebrochen",
    }
    facts = [
        ("Beginn", date(report.start), f"{weekday(report.start)}, {clock(report.start)} Uhr"),
        (ended, date(report.end), f"{weekday(report.end)}, {clock(report.end)} Uhr"),
        ("Dauer", duration(whole.length_s), f"geplant {duration(planned * 3600)}"),
        ("Phasen", f"{reached} von {len(run.phases)}", ends.get(run.end_reason, NONE)),
    ]
    for name, title, unit, digits in (
        ("temperature", "Temperatur im Mittel", "°C", 1),
        ("humidity", "Luftfeuchte im Mittel", "%", 0),
    ):
        extent = whole.extents.get(name)
        value = NONE if extent is None else f"{number(extent.mean, digits)} {unit}"
        facts.append((title, value, "" if extent is None else f"{spread(extent, digits)} {unit}"))
    scales = report.scales()
    for index in scales:
        name = f"Gewicht, Waage {index + 1}" if len(scales) > 1 else "Gewicht"
        first, last = report.first_weights[index], whole.weights[index]
        loss = report.loss(index, last)
        below = "" if loss is None else f"{percent(loss)}, zu Beginn {grams(first)} g"
        facts.append((name, f"{grams(last)} g", below))
    probes = [(i, whole.extents[name]) for i, name in enumerate(PROBES) if name in whole.extents]
    for index, extent in probes:
        name = f"Fleischfühler {index + 1}" if len(probes) > 1 else "Fleischfühler"
        facts.append((f"{name} im Mittel", f"{number(extent.mean)} °C", f"{spread(extent, 1)} °C"))
    return facts


def _key_figures(sheet: Sheet, report: Report) -> None:
    across = 4
    width = WIDTH / across
    sheet.y += 14
    facts = _facts(report)
    for begin in range(0, len(facts), across):
        sheet.need(46)
        page = sheet.page
        page.line([(LEFT, sheet.y), (RIGHT, sheet.y)], LINE, 0.6)
        for index, (title, value, below) in enumerate(facts[begin : begin + across]):
            x = LEFT + index * width
            page.text(x, sheet.y + 12, title, 7.5, "regular", INK_2)
            page.text(x, sheet.y + 28, value, 15, "narrow", INK)
            page.text(x, sheet.y + 38.5, below, 7.5, "regular", INK_2)
        sheet.y += 46


PHASE_SIZE: Final = 7.75
MAX_LINES: Final = 30
"""Lines of one comment or one event: they stay together, so they must fit on a page."""


def _phase_rows(
    sheet: Sheet, report: Report, scales: Sequence[int], name_width: float
) -> list[Row]:
    rows = []
    setup_before: str | None = None
    for phase in report.phases:
        stretch = phase.stretch
        planned = duration((phase.phase.duration_hours or 0) * 3600)
        notes = []
        comment = phase.phase.comment.strip().splitlines()[1:]
        name = phase_name(phase.phase, phase.number)
        if sheet.pdf.text_width(name, PHASE_SIZE, "bold") > name_width - 2:
            comment.insert(0, name)  # the column shows only its beginning
        for line in comment:
            notes += sheet.pdf.wrap(together(line), WIDTH - 20, 7)
        if phase.state in ("current", "stopped"):
            ending = "Läuft noch" if phase.state == "current" else "Nicht zu Ende gelaufen"
            notes.append(f"{ending}, geplant {planned}")
        if stretch is not None:
            setup = phase_setup(phase.phase)
            if setup and setup != setup_before:
                notes += sheet.pdf.wrap(together(setup), WIDTH - 20, 7)
            setup_before = setup
        begin, length = _phase_time(phase, planned)
        extents = {} if stretch is None else stretch.extents
        cells = [
            str(phase.number),
            name,
            begin,
            length,
            _setpoint(phase.phase.temperature, extents.get("setpoint_temperature"), 1),
            mean(extents.get("temperature"), 1),
            spread(extents.get("temperature"), 1),
            _setpoint(phase.phase.humidity, extents.get("setpoint_humidity"), 0),
            mean(extents.get("humidity"), 0),
            spread(extents.get("humidity"), 0),
        ]
        for index in scales:
            weight = None if stretch is None else stretch.weights[index]
            cells += [grams(weight), percent(report.loss(index, weight))]
        color = INK if stretch else INK_3
        rows.append(Row(cells, notes[:MAX_LINES], strong=(0, 1), color=color))
    return rows


def _phase_time(phase: PhaseReport, planned: str) -> tuple[str, str]:
    if phase.stretch is None:
        return ("übersprungen" if phase.state == "skipped" else "nicht erreicht"), planned
    begin = datetime.fromtimestamp(phase.stretch.start).strftime("%d.%m.%y %H:%M")
    return begin, duration(phase.stretch.length_s)


def _setpoint(planned: float | None, measured: Extent | None, digits: int) -> str:
    """The setpoint of the phase; what was really set, if somebody changed it meanwhile."""
    near = 0.25 if digits else 1.0  # the first measurement can still have the one before
    if planned is not None and (measured is None or abs(measured.mean - planned) < near):
        return number(planned, digits)
    return NONE if measured is None else number(measured.mean, digits)


def _phase_table(sheet: Sheet, report: Report) -> None:
    scales = report.scales()[:1]  # the second scale is in the table of the days
    loss = [Column("Gewicht\nam Ende g", 43, gap=6), Column("Verlust\n", 34)] if scales else []
    fixed = [
        Column("Beginn", 60, "left"),
        Column("Dauer", 62, "left"),
        Column("Soll\n°C", 24),
        Column("Ist\nMittel", 27),
        Column("\nvon … bis", 51),
        Column("Soll\n%", 21, gap=4),
        Column("Ist\nMittel", 27),
        Column("\nvon … bis", 41),
        *loss,
    ]
    first = 14 if len(report.phases) < 100 else 18
    used = first + sum(column.width + column.gap for column in fixed)
    columns = [Column("", first, "left"), Column("Phase", WIDTH - used, "left"), *fixed]
    sheet.heading("Phasen", keep=70)
    sheet.table(columns, _phase_rows(sheet, report, scales, WIDTH - used), PHASE_SIZE)


def _charts(sheet: Sheet, report: Report) -> None:
    axis = TimeAxis(report)
    present = {name for bucket in report.buckets for name in bucket.means}

    def those(*series: Series) -> list[Series]:
        return [s for s in series if s.column in present]

    charts: list[tuple[str, str, list[Series], float, float, str]] = [
        (
            "Temperatur",
            "°C",
            those(
                Series("innen", "temperature", TEMPERATURE),
                Series("Soll", "setpoint_temperature", INK, 0.8),
                Series("außen", "temperature_ext", TEMPERATURE_OUT, 0.8),
            ),
            118,
            2.0,
            "temperature",
        ),
        (
            "Luftfeuchte",
            "%",
            those(
                Series("innen", "humidity", HUMIDITY),
                Series("Soll", "setpoint_humidity", INK, 0.8),
                Series("außen", "humidity_ext", HUMIDITY_OUT, 0.8),
            ),
            104,
            10.0,
            "humidity",
        ),
    ]
    weights = those(
        *(
            Series(f"Waage {index + 1}", WEIGHTS[index], WEIGHT_COLORS[index])
            for index in report.scales()
        )
    )
    probes = those(
        *(
            Series(f"Fühler {index + 1}", name, PROBE_COLORS[index])
            for index, name in enumerate(PROBES)
        )
    )
    charts += [
        ("Gewicht", "g", weights, 84, 20.0, ""),
        ("Fleischfühler", "°C", probes, 84, 2.0, ""),
    ]
    charts = [chart for chart in charts if chart[2]]
    strips = len(report.duty) * 11 + CHART_HEAD + CHART_FOOT + 10 if report.duty else 0.0
    if not charts and not strips:
        sheet.heading("Verlauf")
        sheet.paragraph("Aus dieser Zeit gibt es keine Messwerte.", 8.5, INK_2)
        return
    heights = [chart[3] + CHART_HEAD + CHART_FOOT + 10 for chart in charts]
    # below each other on one page, to compare them; but no page stays half empty for that
    everything = sum(heights) + strips + PHASE_BAR
    if sheet.room < min(everything + 54, BOTTOM - TOP) and sheet.room < 0.45 * (BOTTOM - TOP):
        sheet.new_page()
    sheet.heading("Verlauf", keep=max(heights, default=strips) + PHASE_BAR)
    _phase_bar(sheet, axis)
    for (title, unit, series, height, least, band), whole in zip(charts, heights, strict=True):
        if sheet.need(whole):
            _phase_bar(sheet, axis)
        inside = band if any(s.column == band for s in series) else ""
        _chart(sheet, axis, title, unit, series, height, least, inside)
        sheet.y += 10
    if strips:
        if sheet.need(strips):
            _phase_bar(sheet, axis)
        _relay_strips(sheet, axis)


def _relay_table(sheet: Sheet, report: Report) -> None:
    length = report.whole.length_s
    rows = []
    for relay in report.duty:
        use = report.whole.relays[relay]
        rows.append(
            Row(
                [
                    RELAY_NAMES.get(relay, relay),
                    number(use.count, 0),
                    duration(use.on_s),
                    f"{number(use.on_s / length * 100, 0)} %",
                    duration(use.on_s / use.count) if use.count else NONE,
                    duration(report.longest_s[relay]),
                ],
                strong=(0,),
            )
        )
    sheet.heading("Schaltungen insgesamt", keep=40 + 14 * min(len(rows), 8))
    if not rows:
        sheet.paragraph("In dieser Zeit war nichts eingeschaltet.", 8.5, INK_2)
        return
    sheet.table(
        [
            Column("", WIDTH - 5 * 84, "left"),
            Column("eingeschaltet", 84),
            Column("Laufzeit", 84),
            Column("Anteil an der Zeit", 84),
            Column("im Mittel je Mal", 84),
            Column("am längsten", 84),
        ],
        rows,
    )
    if report.defrosts:
        sheet.y += 4
        times = counted(report.defrosts, "Mal", "Mal")
        sheet.paragraph(f"Abgetaut: {times}.", 8, INK_2)


def _numbers(numbers: Sequence[int]) -> str:
    """3, or from the first to the last."""
    if not numbers:
        return NONE
    return str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}{DASH}{numbers[-1]}"


def _day(stretch: Stretch) -> str:
    return f"{weekday(stretch.start)} {date(stretch.start)}"


def _climate_table(sheet: Sheet, report: Report) -> None:
    scales = report.scales()
    probes = [name for name in PROBES if name in report.whole.extents]
    columns = [
        Column("Tag", 68, "left"),
        Column("Phase", 28, "left"),
        Column("Temperatur\nMittel °C", 45),
        Column("\nvon … bis", 54),
        Column("Feuchte\nMittel %", 38, gap=4),
        Column("\nvon … bis", 44),
    ]
    for name in probes:
        columns.append(Column(f"Fühler {PROBES.index(name) + 1}\n°C", 34, gap=2))
    for index in scales:
        title = f"Waage {index + 1}" if len(scales) > 1 else "Gewicht"
        columns.append(Column(f"{title}\ng", 38, gap=4))
        columns.append(Column("Verlust\n", 36))
    used = sum(column.width + column.gap for column in columns)
    if used < WIDTH:  # spread them over the page
        extra = (WIDTH - used) / (len(columns) - 1)
        columns = [
            columns[0],
            *(Column(c.title, c.width, c.align, c.gap + extra) for c in columns[1:]),
        ]
    elif used > WIDTH:  # four probes and two scales: a little closer together
        share = WIDTH / used
        columns = [Column(c.title, c.width * share, c.align, c.gap * share) for c in columns]
    rows = []
    for day in report.days:
        extents = day.stretch.extents
        cells = [
            _day(day.stretch),
            _numbers(day.phases),
            mean(extents.get("temperature"), 1),
            spread(extents.get("temperature"), 1),
            mean(extents.get("humidity"), 0),
            spread(extents.get("humidity"), 0),
            *(mean(extents.get(name), 1) for name in probes),
        ]
        for index in scales:
            weight = day.stretch.weights[index]
            cells += [grams(weight), percent(report.loss(index, weight))]
        rows.append(Row(cells))
    about = "Gewicht am Ende des Tages, Verlust seit Beginn" if scales else ""
    sheet.heading("Messwerte je Tag", about)
    sheet.table(columns, rows, 7.75 if used <= WIDTH else 7)


def _switching_table(sheet: Sheet, report: Report) -> None:
    relays = list(report.duty)
    if not relays:
        return
    width = (WIDTH - 68) / len(relays)
    columns = [Column("Tag", 68, "left"), *(Column(RELAY_NAMES[r], width) for r in relays)]
    rows = []
    for day in report.days:
        cells = [_day(day.stretch)]
        for relay in relays:
            use = day.stretch.relays.get(relay)
            if use is None or not (use.count or use.on_s):
                cells.append(NONE)
            else:  # on since the day before: just how long
                times = f"{number(use.count, 0)} {TIMES} " if use.count else ""
                cells.append(times + on_time(use.on_s))
        rows.append(Row(cells))
    sheet.heading("Schaltungen je Tag", "wie oft eingeschaltet und wie lange zusammen an")
    sheet.table(columns, rows, 7.75)


def _event_text(report: Report, text: str) -> str:
    """The text of an event, without the name of the program: it is on every page."""
    own = f"Reifeprogramm „{report.run.program_name}“: "
    return together(text.removeprefix(own))


def _event_list(sheet: Sheet, report: Report) -> None:
    sheet.heading("Ereignisse", keep=30)
    for begin, end in report.gaps:
        text = f"Keine Messwerte vom {moment(begin)} bis {moment(end)} ({duration(end - begin)})."
        sheet.paragraph(text, 8, INK_2)
    if report.gaps:
        sheet.y += 5
    if not report.notices:
        sheet.paragraph("In dieser Zeit gab es keine Ereignisse.", 8.5, INK_2)
        return
    names = {"info": "Info", "warning": "Warnung", "alarm": "Alarm"}
    marks = {"warning": WARN, "alarm": CRIT}
    left = 146.0
    for index, notice in enumerate(report.notices):
        lines = sheet.pdf.wrap(_event_text(report, notice.text), WIDTH - left, 8)[:MAX_LINES]
        height = max(len(lines), 1) * 10.5 + 4
        fresh = sheet.need(height)
        page = sheet.page
        if index and not fresh:
            page.line([(LEFT, sheet.y), (RIGHT, sheet.y)], LINE, 0.4)
        y = sheet.y + 9.5
        page.text(LEFT, y, moment(notice.ts), 8, "regular", INK_2)
        color = marks.get(notice.severity)
        font: FontName = "bold" if color else "regular"
        page.text(LEFT + 86, y, names[notice.severity], 8, font, color or INK_2)
        for at, line in enumerate(lines):
            page.text(LEFT + left, y + at * 10.5, line, 8, "regular", INK)
        sheet.y += height
    if report.more_notices:
        sheet.y += 4
        more = counted(report.more_notices, "weiteres Ereignis steht", "weitere Ereignisse stehen")
        sheet.paragraph(f"{more} in ReifeOS unter „Ereignisse“.", 8, INK_2)


def _switching_list(sheet: Sheet, report: Report) -> None:
    """Every single switching, in three columns."""
    assert report.switchings is not None
    sheet.heading("Alle Schaltungen", "von, bis und wie lange (min:s)")
    across, gap, line = 3, 16.0, 9.6
    width = (WIDTH - (across - 1) * gap) / across
    column, top, y = 0, sheet.y + 4, sheet.y + 4

    def ahead(height: float) -> None:
        """Goes on in the next column, or page, if there is no room for ``height``."""
        nonlocal column, top, y
        if y + height <= BOTTOM:
            return
        column += 1
        if column == across:
            sheet.new_page()
            column, top = 0, sheet.y
        y = top

    day = ""
    for one in report.switchings:
        if (today := date(one.start)) != day:
            day = today
            ahead(line * 3 + 5)
            y += 5 if y > top else 0
            x = LEFT + column * (width + gap)
            sheet.page.text(x, y + 7, f"{weekday(one.start)} {day}", 7.75, "bold", INK)
            y += line + 1
        ahead(line)
        _switching(sheet.page, LEFT + column * (width + gap), y + 7, width, one, report.end)
        y += line
    # what follows must not go beside a longer column
    sheet.y = BOTTOM if column else y
    if report.more_switchings:
        more = counted(report.more_switchings, "weitere fehlt", "weitere fehlen")
        sheet.paragraph(f"Hier ist Schluss, {more}.", 8, INK_2)


def _switching(page: Page, x: float, y: float, width: float, one: Switching, end: int) -> None:
    def second(ts: int) -> str:
        return datetime.fromtimestamp(ts).strftime("%H:%M:%S")

    until = "noch an" if one.end == end else second(one.end)
    page.text(x, y, f"{second(one.start)}{DASH}{until}", 7, "regular", INK_2)
    page.text(x + 72, y, RELAY_NAMES.get(one.relay, one.relay), 7, "regular", INK)
    length = one.end - one.start
    text = stopwatch(length) if length < 86_400 else duration(length)
    page.text(x + width, y, text, 7, "regular", INK, "right")


def render(report: Report, version: str, host: str = "") -> bytes:
    """The report as a PDF file."""
    name = report.run.program_name
    pdf = Pdf(
        f"Reifeprotokoll {name}, {date(report.start)}",
        datetime.fromtimestamp(report.created),
        f"ReifeOS {version}",
    )
    foot = " · ".join(
        part
        for part in (f"ReifeOS {version}", host, f"erstellt am {moment(report.created)}")
        if part
    )
    head = pdf.fit(f"Reifeprotokoll {name}, ab {date(report.start)}", WIDTH - 20, 8)
    sheet = Sheet(pdf, head, foot)
    _title(sheet, report)
    _key_figures(sheet, report)
    _phase_table(sheet, report)
    _charts(sheet, report)
    _relay_table(sheet, report)
    _climate_table(sheet, report)
    _switching_table(sheet, report)
    _event_list(sheet, report)
    if report.switchings:
        _switching_list(sheet, report)
    return pdf.finish()
