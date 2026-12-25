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
from reifeos.report.data import PROBES, WEIGHTS, Extent, PhaseReport, Report, Switching
from reifeos.report.pdf import A4, MM, Align, FontName, Page, Pdf, tint
from reifeos.report.words import DASH, NONE, Words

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
TIMES: Final = "\u00d7"

LEFT: Final = 16 * MM
WIDTH: Final = A4[0] - 2 * LEFT
RIGHT: Final = LEFT + WIDTH
TOP: Final = 24 * MM
BOTTOM: Final = A4[1] - 18 * MM
AXIS: Final = 46.0
"""Room on the left of the charts for the numbers, and for the names of the relays."""


# --- words and numbers --------------------------------------------------------------------


def spread(words: Words, extent: Extent | None, digits: int) -> str:
    if extent is None:
        return NONE
    low, high = words.number(extent.low, digits), words.number(extent.high, digits)
    return words("{low} bis {high}", low=low, high=high)


def mean(words: Words, extent: Extent | None, digits: int) -> str:
    return NONE if extent is None else words.number(extent.mean, digits)


def stopwatch(seconds: int) -> str:
    """8:12 or 2:08:12"""
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


_UNIT: Final = re.compile(r"(?<=\d) (?=(?:%|°C|h|min|s|g|A|Tage?|days?)(?!\w))")


def together(text: str) -> str:
    """Keeps a number and its unit on one line."""
    return _UNIT.sub("\u00a0", text)


def phase_name(words: Words, phase: Phase, index: int) -> str:
    """The first line of the comment, else "Phase 3"."""
    lines = phase.comment.strip().splitlines()
    return lines[0].strip() if lines and lines[0].strip() else words("Phase {number}", number=index)


def phase_setup(words: Words, phase: Phase) -> str:
    """Mode and fans of a phase in words."""
    parts = [] if phase.mode is None else [mode_text(phase.mode)]
    for fan, on, off in (
        ("circulation", phase.circulation_duration_s, phase.circulation_period_s),
        ("exhaust", phase.exhaust_duration_s, phase.exhaust_period_s),
    ):
        if on is not None and off is not None:
            parts.append(f"{FAN_NAMES[fan]} {fan_text(on, off)}")
    return words.values(", ".join(parts))


def outcome(report: Report) -> str:
    """How the run went, in one sentence."""
    run, current, words = report.run, report.current, report.words
    if current is None:
        where = words("vor der ersten Phase")
    else:
        where = words("in Phase {phase} von {phases}", phase=current.number, phases=len(run.phases))
    if run.running:
        return words(
            "Läuft noch, gerade {where}. Zwischenstand vom {moment} Uhr.",
            where=where,
            moment=words.moment(report.end),
        )
    if run.end_reason == "finished":
        return words("Fertig, das Programm ist bis zum Ende gelaufen.")
    if run.end_reason == "failed":
        return words("Abgebrochen, das Programm konnte nicht laufen.")
    return words("Angehalten {where}.", where=where)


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
    words: Words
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
            page.text(RIGHT, base, self.words("Reifeprotokoll"), 10, "regular", INK_2, "right")
        else:
            page.hook(LEFT - 3.5, base - 10, 14, ACCENT)
            page.text(LEFT + 10, base, self.head, 8, "regular", INK_2)
        y = A4[1] - 11 * MM
        page.text(LEFT, y, self.foot, 7.5, "regular", INK_2)
        words = self.words("Seite {page} von ", page=self.pdf.page_count)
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


def time_ticks(words: Words, start: int, end: int, count: int = 11) -> list[tuple[int, str]]:
    """Where to label the time axis: whole days, or hours for a short run."""
    hours = (end - start) / 3600
    form: Callable[[float], str]
    begin = datetime.fromtimestamp(start).replace(minute=0, second=0)
    if hours <= 3 * 24:
        step = next(h for h in (1, 2, 3, 6, 12) if hours / h <= count)
        at, pace, form = begin.replace(hour=0), timedelta(hours=step), words.clock
    else:
        days = next(d for d in (1, 2, 3, 7, 14, 28, 56, 112, 365, 3650) if hours / 24 / d <= count)
        at, pace, form = begin.replace(hour=0), timedelta(days=days), words.day_month
        if days >= 365:
            form = words.month_year
        at += timedelta(days=1)
    ticks = []
    while (ts := int(at.timestamp())) <= end:
        if ts >= start:
            ticks.append((ts, form(ts)))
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
    for ts, text in time_ticks(sheet.words, axis.report.start, axis.report.end):
        x = axis.x(ts)
        sheet.page.line([(x, y), (x, y + 2.5)], INK_3, 0.6)
        half = sheet.pdf.text_width(text, 7) / 2
        sheet.page.text(min(x, axis.right - half), y + 9.5, text, 7, "regular", INK_2, "center")


PHASE_BAR: Final = 21.0
"""Height of the bar, with the space below it."""


def _phase_bar(sheet: Sheet, axis: TimeAxis) -> None:
    """The phases with their numbers above the charts."""
    page, y = sheet.page, sheet.y + 4
    page.text(LEFT, y + 8, sheet.words("Phase"), 7.25, "regular", INK_2)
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
    x += page.text(x, y, sheet.words("in {unit}", unit=unit), 7.5, "regular", INK_2) + 14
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
    _legend(sheet, title, unit, series, sheet.words("von … bis") if bands else "")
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
        page.text(
            axis.left - 5,
            at(line) + 2.4,
            sheet.words.number(line, digits),
            7,
            "regular",
            INK_2,
            "right",
        )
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
    report, page, words = axis.report, sheet.page, sheet.words
    y = sheet.y + 9
    x = LEFT + page.text(LEFT, y, words("Schaltungen"), 9, "bold", INK) + 6
    about = words("je dunkler, desto länger war es im Abschnitt an")
    page.text(x, y, about, 7.5, "regular", INK_2)
    left = axis.left
    scale = (axis.right - left) / (report.end - report.start)
    top = sheet.y + CHART_HEAD
    for index, (relay, duty) in enumerate(report.duty.items()):
        row = top + index * 11
        page.text(LEFT, row + 6.6, words(RELAY_NAMES.get(relay, relay)), 7.25, "regular", INK_2)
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
    run, whole, words = report.run, report.whole, report.words
    planned = sum(phase.duration_hours or 0 for phase in run.phases)
    reached = sum(phase.stretch is not None for phase in report.phases)
    ends = {
        "": "läuft gerade",
        "finished": "alle geplanten",
        "stopped": "dann angehalten",
        "failed": "dann abgebrochen",
    }

    def at(ts: int) -> str:
        return words("{day}, {time} Uhr", day=words.weekday(ts), time=words.clock(ts))

    facts = [
        (words("Beginn"), words.date(report.start), at(report.start)),
        (words("Stand" if run.running else "Ende"), words.date(report.end), at(report.end)),
        (
            words("Dauer"),
            words.duration(whole.length_s),
            words("geplant {length}", length=words.duration(planned * 3600)),
        ),
        (
            words("Phasen"),
            words("{count} von {all}", count=reached, all=len(run.phases)),
            words(ends.get(run.end_reason, NONE)),
        ),
    ]
    for name, title, unit, digits in (
        ("temperature", "Temperatur im Mittel", "°C", 1),
        ("humidity", "Luftfeuchte im Mittel", "%", 0),
    ):
        extent = whole.extents.get(name)
        value = NONE if extent is None else f"{words.number(extent.mean, digits)} {unit}"
        below = "" if extent is None else f"{spread(words, extent, digits)} {unit}"
        facts.append((words(title), value, below))
    scales = report.scales()
    for index in scales:
        title = "Gewicht, Waage {number}" if len(scales) > 1 else "Gewicht"
        first, last = report.first_weights[index], whole.weights[index]
        loss = report.loss(index, last)
        below = ""
        if loss is not None:
            change = words.percent(loss)
            below = words("{loss}, zu Beginn {weight} g", loss=change, weight=words.grams(first))
        facts.append((words(title, number=index + 1), f"{words.grams(last)} g", below))
    probes = [(i, whole.extents[name]) for i, name in enumerate(PROBES) if name in whole.extents]
    for index, extent in probes:
        title = "Fleischfühler {number} im Mittel" if len(probes) > 1 else "Fleischfühler im Mittel"
        value = f"{words.number(extent.mean)} °C"
        facts.append((words(title, number=index + 1), value, f"{spread(words, extent, 1)} °C"))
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
    words = report.words
    rows = []
    setup_before: str | None = None
    for phase in report.phases:
        stretch = phase.stretch
        planned = words.duration((phase.phase.duration_hours or 0) * 3600)
        notes = []
        comment = phase.phase.comment.strip().splitlines()[1:]
        name = phase_name(words, phase.phase, phase.number)
        if sheet.pdf.text_width(name, PHASE_SIZE, "bold") > name_width - 2:
            comment.insert(0, name)  # the column shows only its beginning
        for line in comment:
            notes += sheet.pdf.wrap(together(line), WIDTH - 20, 7)
        if phase.state in ("current", "stopped"):
            running = phase.state == "current"
            note = (
                "Läuft noch, geplant {length}"
                if running
                else "Nicht zu Ende gelaufen, geplant {length}"
            )
            notes.append(words(note, length=planned))
        if stretch is not None:
            setup = phase_setup(words, phase.phase)
            if setup and setup != setup_before:
                notes += sheet.pdf.wrap(together(setup), WIDTH - 20, 7)
            setup_before = setup
        begin, length = _phase_time(words, phase, planned)
        extents = {} if stretch is None else stretch.extents
        cells = [
            str(phase.number),
            name,
            begin,
            length,
            _setpoint(words, phase.phase.temperature, extents.get("setpoint_temperature"), 1),
            mean(words, extents.get("temperature"), 1),
            spread(words, extents.get("temperature"), 1),
            _setpoint(words, phase.phase.humidity, extents.get("setpoint_humidity"), 0),
            mean(words, extents.get("humidity"), 0),
            spread(words, extents.get("humidity"), 0),
        ]
        for index in scales:
            weight = None if stretch is None else stretch.weights[index]
            cells += [words.grams(weight), words.percent(report.loss(index, weight))]
        color = INK if stretch else INK_3
        rows.append(Row(cells, notes[:MAX_LINES], strong=(0, 1), color=color))
    return rows


def _phase_time(words: Words, phase: PhaseReport, planned: str) -> tuple[str, str]:
    if phase.stretch is None:
        return words("übersprungen" if phase.state == "skipped" else "nicht erreicht"), planned
    begin = words.short_moment(phase.stretch.start)
    return begin, words.duration(phase.stretch.length_s)


def _setpoint(words: Words, planned: float | None, measured: Extent | None, digits: int) -> str:
    """The setpoint of the phase; what was really set, if somebody changed it meanwhile."""
    near = 0.25 if digits else 1.0  # the first measurement can still have the one before
    if planned is not None and (measured is None or abs(measured.mean - planned) < near):
        return words.number(planned, digits)
    return mean(words, measured, digits)


def _phase_table(sheet: Sheet, report: Report) -> None:
    words = sheet.words
    scales = report.scales()[:1]  # the second scale is in the table of the days
    loss = []
    if scales:
        loss = [Column(words("Gewicht\nam Ende g"), 43, gap=6), Column(words("Verlust\n"), 34)]
    fixed = [
        Column(words("Beginn"), 60, "left"),
        Column(words("Dauer"), 62, "left"),
        Column(words("Soll\n°C"), 24),
        Column(words("Ist\nMittel"), 27),
        Column(words("\nvon … bis"), 51),
        Column(words("Soll\n%"), 21, gap=4),
        Column(words("Ist\nMittel"), 27),
        Column(words("\nvon … bis"), 41),
        *loss,
    ]
    first = 14 if len(report.phases) < 100 else 18
    used = first + sum(column.width + column.gap for column in fixed)
    columns = [Column("", first, "left"), Column(words("Phase"), WIDTH - used, "left"), *fixed]
    sheet.heading(words("Phasen"), keep=70)
    sheet.table(columns, _phase_rows(sheet, report, scales, WIDTH - used), PHASE_SIZE)


def _charts(sheet: Sheet, report: Report) -> None:
    words = sheet.words
    axis = TimeAxis(report)
    present = {name for bucket in report.buckets for name in bucket.means}

    def those(*series: Series) -> list[Series]:
        return [s for s in series if s.column in present]

    charts: list[tuple[str, str, list[Series], float, float, str]] = [
        (
            words("Temperatur"),
            "°C",
            those(
                Series(words("innen"), "temperature", TEMPERATURE),
                Series(words("Soll"), "setpoint_temperature", INK, 0.8),
                Series(words("außen"), "temperature_ext", TEMPERATURE_OUT, 0.8),
            ),
            118,
            2.0,
            "temperature",
        ),
        (
            words("Luftfeuchte"),
            "%",
            those(
                Series(words("innen"), "humidity", HUMIDITY),
                Series(words("Soll"), "setpoint_humidity", INK, 0.8),
                Series(words("außen"), "humidity_ext", HUMIDITY_OUT, 0.8),
            ),
            104,
            10.0,
            "humidity",
        ),
    ]
    weights = those(
        *(
            Series(words("Waage {number}", number=index + 1), WEIGHTS[index], WEIGHT_COLORS[index])
            for index in report.scales()
        )
    )
    probes = those(
        *(
            Series(words("Fühler {number}", number=index + 1), name, PROBE_COLORS[index])
            for index, name in enumerate(PROBES)
        )
    )
    charts += [
        (words("Gewicht"), "g", weights, 84, 20.0, ""),
        (words("Fleischfühler"), "°C", probes, 84, 2.0, ""),
    ]
    charts = [chart for chart in charts if chart[2]]
    strips = len(report.duty) * 11 + CHART_HEAD + CHART_FOOT + 10 if report.duty else 0.0
    if not charts and not strips:
        sheet.heading(words("Verlauf"))
        sheet.paragraph(words("Aus dieser Zeit gibt es keine Messwerte."), 8.5, INK_2)
        return
    heights = [chart[3] + CHART_HEAD + CHART_FOOT + 10 for chart in charts]
    # below each other on one page, to compare them; but no page stays half empty for that
    everything = sum(heights) + strips + PHASE_BAR
    if sheet.room < min(everything + 54, BOTTOM - TOP) and sheet.room < 0.45 * (BOTTOM - TOP):
        sheet.new_page()
    sheet.heading(words("Verlauf"), keep=max(heights, default=strips) + PHASE_BAR)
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
    words = sheet.words
    length = report.whole.length_s
    rows = []
    for relay in report.duty:
        use = report.whole.relays[relay]
        rows.append(
            Row(
                [
                    words(RELAY_NAMES.get(relay, relay)),
                    words.number(use.count, 0),
                    words.duration(use.on_s),
                    f"{words.number(use.on_s / length * 100, 0)} %",
                    words.duration(use.on_s / use.count) if use.count else NONE,
                    words.duration(report.longest_s[relay]),
                ],
                strong=(0,),
            )
        )
    sheet.heading(words("Schaltungen insgesamt"), keep=40 + 14 * min(len(rows), 8))
    if not rows:
        sheet.paragraph(words("In dieser Zeit war nichts eingeschaltet."), 8.5, INK_2)
        return
    sheet.table(
        [
            Column("", WIDTH - 5 * 84, "left"),
            Column(words("eingeschaltet"), 84),
            Column(words("Laufzeit"), 84),
            Column(words("Anteil an der Zeit"), 84),
            Column(words("im Mittel je Mal"), 84),
            Column(words("am längsten"), 84),
        ],
        rows,
    )
    if report.defrosts:
        sheet.y += 4
        count = words.number(report.defrosts, 0)
        sheet.paragraph(words("Abgetaut: {count} Mal.", count=count), 8, INK_2)


def _numbers(numbers: Sequence[int]) -> str:
    """3, or from the first to the last."""
    if not numbers:
        return NONE
    return str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}{DASH}{numbers[-1]}"


def _climate_table(sheet: Sheet, report: Report) -> None:
    words = sheet.words
    scales = report.scales()
    probes = [name for name in PROBES if name in report.whole.extents]
    columns = [
        Column(words("Tag"), 68, "left"),
        Column(words("Phase"), 28, "left"),
        Column(words("Temperatur\nMittel °C"), 45),
        Column(words("\nvon … bis"), 54),
        Column(words("Feuchte\nMittel %"), 38, gap=4),
        Column(words("\nvon … bis"), 44),
    ]
    for name in probes:
        columns.append(
            Column(words("Fühler {number}\n°C", number=PROBES.index(name) + 1), 34, gap=2)
        )
    for index in scales:
        title = "Waage {number}\ng" if len(scales) > 1 else "Gewicht\ng"
        columns.append(Column(words(title, number=index + 1), 38, gap=4))
        columns.append(Column(words("Verlust\n"), 36))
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
            words.day(day.stretch.start),
            _numbers(day.phases),
            mean(words, extents.get("temperature"), 1),
            spread(words, extents.get("temperature"), 1),
            mean(words, extents.get("humidity"), 0),
            spread(words, extents.get("humidity"), 0),
            *(mean(words, extents.get(name), 1) for name in probes),
        ]
        for index in scales:
            weight = day.stretch.weights[index]
            cells += [words.grams(weight), words.percent(report.loss(index, weight))]
        rows.append(Row(cells))
    about = words("Gewicht am Ende des Tages, Verlust seit Beginn") if scales else ""
    sheet.heading(words("Messwerte je Tag"), about)
    sheet.table(columns, rows, 7.75 if used <= WIDTH else 7)


def _switching_table(sheet: Sheet, report: Report) -> None:
    words = sheet.words
    relays = list(report.duty)
    if not relays:
        return
    width = (WIDTH - 68) / len(relays)
    columns = [
        Column(words("Tag"), 68, "left"),
        *(Column(words(RELAY_NAMES[r]), width) for r in relays),
    ]
    rows = []
    for day in report.days:
        cells = [words.day(day.stretch.start)]
        for relay in relays:
            use = day.stretch.relays.get(relay)
            if use is None or not (use.count or use.on_s):
                cells.append(NONE)
            else:  # on since the day before: just how long
                times = f"{words.number(use.count, 0)} {TIMES} " if use.count else ""
                cells.append(times + words.on_time(use.on_s))
        rows.append(Row(cells))
    sheet.heading(
        words("Schaltungen je Tag"), words("wie oft eingeschaltet und wie lange zusammen an")
    )
    sheet.table(columns, rows, 7.75)


def _event_text(report: Report, text: str) -> str:
    """The text of an event, without the name of the program: it is on every page."""
    own = report.words("Reifeprogramm „{name}“: ", name=report.run.program_name)
    if text.startswith(own):  # "phase 2 of 3" follows in English
        text = text[len(own) :]
        text = text[:1].upper() + text[1:]
    return together(text)


def _event_list(sheet: Sheet, report: Report) -> None:
    words = sheet.words
    sheet.heading(words("Ereignisse"), keep=30)
    for begin, end in report.gaps:
        text = words(
            "Keine Messwerte vom {begin} bis {end} ({length}).",
            begin=words.moment(begin),
            end=words.moment(end),
            length=words.duration(end - begin),
        )
        sheet.paragraph(text, 8, INK_2)
    if report.gaps:
        sheet.y += 5
    if not report.notices:
        sheet.paragraph(words("In dieser Zeit gab es keine Ereignisse."), 8.5, INK_2)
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
        page.text(LEFT, y, words.moment(notice.ts), 8, "regular", INK_2)
        color = marks.get(notice.severity)
        font: FontName = "bold" if color else "regular"
        page.text(LEFT + 86, y, words(names[notice.severity]), 8, font, color or INK_2)
        for at, line in enumerate(lines):
            page.text(LEFT + left, y + at * 10.5, line, 8, "regular", INK)
        sheet.y += height
    if report.more_notices:
        sheet.y += 4
        more = words.counted(
            report.more_notices,
            "{count} weiteres Ereignis steht in ReifeOS unter „Ereignisse“.",
            "{count} weitere Ereignisse stehen in ReifeOS unter „Ereignisse“.",
        )
        sheet.paragraph(more, 8, INK_2)


def _switching_list(sheet: Sheet, report: Report) -> None:
    """Every single switching, in three columns."""
    assert report.switchings is not None
    words = sheet.words
    sheet.heading(words("Alle Schaltungen"), words("von, bis und wie lange (min:s)"))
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
        if (today := words.day(one.start)) != day:
            day = today
            ahead(line * 3 + 5)
            y += 5 if y > top else 0
            x = LEFT + column * (width + gap)
            sheet.page.text(x, y + 7, day, 7.75, "bold", INK)
            y += line + 1
        ahead(line)
        _switching(sheet, LEFT + column * (width + gap), y + 7, width, one, report.end)
        y += line
    # what follows must not go beside a longer column
    sheet.y = BOTTOM if column else y
    if report.more_switchings:
        more = words.counted(
            report.more_switchings,
            "Hier ist Schluss, {count} weitere fehlt.",
            "Hier ist Schluss, {count} weitere fehlen.",
        )
        sheet.paragraph(more, 8, INK_2)


def _switching(sheet: Sheet, x: float, y: float, width: float, one: Switching, end: int) -> None:
    page, words = sheet.page, sheet.words

    def second(ts: int) -> str:
        return datetime.fromtimestamp(ts).strftime("%H:%M:%S")

    until = words("noch an") if one.end == end else second(one.end)
    page.text(x, y, f"{second(one.start)}{DASH}{until}", 7, "regular", INK_2)
    page.text(x + 72, y, words(RELAY_NAMES.get(one.relay, one.relay)), 7, "regular", INK)
    length = one.end - one.start
    text = stopwatch(length) if length < 86_400 else words.duration(length)
    page.text(x + width, y, text, 7, "regular", INK, "right")


def render(report: Report, version: str, host: str = "") -> bytes:
    """The report as a PDF file."""
    name, words = report.run.program_name, report.words
    day = words.date(report.start)
    pdf = Pdf(
        words("Reifeprotokoll {name}, {day}", name=name, day=day),
        datetime.fromtimestamp(report.created),
        f"ReifeOS {version}",
        words.language,
    )
    made = words("erstellt am {moment}", moment=words.moment(report.created))
    foot = " · ".join(part for part in (f"ReifeOS {version}", host, made) if part)
    head = words("Reifeprotokoll {name}, ab {day}", name=name, day=day)
    sheet = Sheet(pdf, words, pdf.fit(head, WIDTH - 20, 8), foot)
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
