# SPDX-License-Identifier: GPL-3.0-only
"""The words, numbers and dates of the report, in German, English or an uploaded language.

As with the other texts of the service (:mod:`reifeos.translate_en`) the German text is the
key: the layout says ``words("Phasen")``, and :data:`ENGLISH` has the English. The file with
all events (:mod:`reifeos.api.history`) takes its words from here too.
"""

from datetime import datetime
from typing import Final

from reifeos.report.pdf import readable
from reifeos.translate import Language, wording

DASH: Final = "\u2013"
NONE: Final = DASH
"""Stands where there is no value."""
WEEKDAYS: Final = ("Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So.")

ENGLISH: Final = {
    # --- every page ----------------------------------------------------------------------
    "Reifeprotokoll": "Curing report",
    "Reifeprotokoll {name}, {day}": "Curing report {name}, {day}",
    "Reifeprotokoll {name}, ab {day}": "Curing report {name}, from {day}",
    "erstellt am {moment}": "created on {moment}",
    "Seite {page} von ": "Page {page} of ",
    # --- weekdays ------------------------------------------------------------------------
    "Mo.": "Mon",
    "Di.": "Tue",
    "Mi.": "Wed",
    "Do.": "Thu",
    "Fr.": "Fri",
    "Sa.": "Sat",
    "So.": "Sun",
    # --- units ---------------------------------------------------------------------------
    "{count} Tag": "{count} day",
    "{count} Tage": "{count} days",
    "{low} bis {high}": "{low} to {high}",
    "{day}, {time} Uhr": "{day}, {time}",
    # --- how it went ---------------------------------------------------------------------
    "in Phase {phase} von {phases}": "in phase {phase} of {phases}",
    "vor der ersten Phase": "before the first phase",
    "Läuft noch, gerade {where}. Zwischenstand vom {moment} Uhr.": (
        "Still running, now {where}. As of {moment}."
    ),
    "Fertig, das Programm ist bis zum Ende gelaufen.": (
        "Finished, the program ran through to the end."
    ),
    "Abgebrochen, das Programm konnte nicht laufen.": "Aborted, the program could not run.",
    "Angehalten {where}.": "Stopped {where}.",
    "Beginn": "Start",
    "Ende": "End",
    "Stand": "As of",
    "Dauer": "Duration",
    "geplant {length}": "planned {length}",
    "Phasen": "Phases",
    "{count} von {all}": "{count} of {all}",
    "läuft gerade": "running",
    "alle geplanten": "all that were planned",
    "dann angehalten": "then stopped",
    "dann abgebrochen": "then aborted",
    "Temperatur im Mittel": "Mean temperature",
    "Luftfeuchte im Mittel": "Mean humidity",
    "Gewicht": "Weight",
    "Gewicht, Waage {number}": "Weight, scale {number}",
    "{loss}, zu Beginn {weight} g": "{loss}, {weight} g at the start",
    "Fleischfühler im Mittel": "Mean of the meat probe",
    "Fleischfühler {number} im Mittel": "Mean of meat probe {number}",
    # --- phases --------------------------------------------------------------------------
    "Phase": "Phase",
    "Phase {number}": "Phase {number}",
    "Soll\n°C": "Set\n°C",
    "Soll\n%": "Set\n%",
    "Ist\nMittel": "Actual\nmean",
    "\nvon … bis": "\nfrom … to",
    "Gewicht\nam Ende g": "Weight\nat end g",
    "Verlust\n": "Loss\n",
    "Läuft noch, geplant {length}": "Still running, planned {length}",
    "Nicht zu Ende gelaufen, geplant {length}": "Did not run to its end, planned {length}",
    "übersprungen": "skipped",
    "nicht erreicht": "not reached",
    # --- charts --------------------------------------------------------------------------
    "Verlauf": "History",
    "Aus dieser Zeit gibt es keine Messwerte.": "There are no measurements from this time.",
    "Temperatur": "Temperature",
    "Luftfeuchte": "Humidity",
    "Fleischfühler": "Meat probes",
    "in {unit}": "in {unit}",
    "innen": "inside",
    "außen": "outside",
    "Soll": "set",
    "von … bis": "from … to",
    "Waage {number}": "Scale {number}",
    "Fühler {number}": "Probe {number}",
    "Schaltungen": "Switchings",
    "je dunkler, desto länger war es im Abschnitt an": (
        "the darker, the longer it was on in that stretch"
    ),
    # --- relays --------------------------------------------------------------------------
    "Kühlung": "Cooling",
    "Heizung": "Heating",
    "Befeuchter": "Humidifier",
    "Entfeuchter": "Dehumidifier",
    "Umluft": "Circulation",
    "Abluft": "Exhaust",
    "Licht": "Light",
    "UV-Licht": "UV light",
    "Schaltungen insgesamt": "Switchings in total",
    "In dieser Zeit war nichts eingeschaltet.": "Nothing was switched on in this time.",
    "eingeschaltet": "switched on",
    "Laufzeit": "running time",
    "Anteil an der Zeit": "share of the time",
    "im Mittel je Mal": "mean each time",
    "am längsten": "longest",
    "Abgetaut: {count} Mal.": "Defrost cycles: {count}.",
    "Schaltungen je Tag": "Switchings per day",
    "wie oft eingeschaltet und wie lange zusammen an": (
        "how often switched on, and how long on altogether"
    ),
    "Alle Schaltungen": "All switchings",
    "von, bis und wie lange (min:s)": "from, to and how long (min:s)",
    "noch an": "still on",
    "Hier ist Schluss, {count} weitere fehlt.": "The list ends here, {count} more is missing.",
    "Hier ist Schluss, {count} weitere fehlen.": "The list ends here, {count} more are missing.",
    # --- measurements per day ------------------------------------------------------------
    "Tag": "Day",
    "Messwerte je Tag": "Measurements per day",
    "Gewicht am Ende des Tages, Verlust seit Beginn": (
        "weight at the end of the day, loss since the start"
    ),
    "Temperatur\nMittel °C": "Temperature\nmean °C",
    "Feuchte\nMittel %": "Humidity\nmean %",
    "Fühler {number}\n°C": "Probe {number}\n°C",
    "Waage {number}\ng": "Scale {number}\ng",
    "Gewicht\ng": "Weight\ng",
    # --- events --------------------------------------------------------------------------
    "Ereignisse": "Events",
    "Reifeprogramm „{name}“: ": "Curing program “{name}”: ",
    "Keine Messwerte vom {begin} bis {end} ({length}).": (
        "No measurements from {begin} to {end} ({length})."
    ),
    "In dieser Zeit gab es keine Ereignisse.": "There were no events in this time.",
    "{count} weiteres Ereignis steht in ReifeOS unter „Ereignisse“.": (
        "{count} more event is in ReifeOS under “Events”."
    ),
    "{count} weitere Ereignisse stehen in ReifeOS unter „Ereignisse“.": (
        "{count} more events are in ReifeOS under “Events”."
    ),
    "Info": "Info",
    "Warnung": "Warning",
    "Alarm": "Alarm",
    # --- the file with all events --------------------------------------------------------
    "Zeit": "Time",
    "Schwere": "Severity",
    "Art": "Kind",
    "Meldung": "Message",
    "Gesehen": "Seen",
}


def printable(language: Language) -> bool:
    """The fonts of the report have the letters of ``language``; at most accents get lost."""
    words = Words(language)
    text = "".join(words(german) for german in ENGLISH)
    lost = readable(text).count("?") - text.count("?")
    return lost * 50 < len(text)  # an odd character here and there does no harm


class Words:
    """What the report says in one language, and how it writes numbers and dates."""

    def __init__(self, language: Language = "de") -> None:
        self.language: Language = language
        self._wording = wording(language)

    def __call__(self, german: str, **values: object) -> str:
        """The text in the language of the report, with ``values`` in its placeholders."""
        text = self._wording.own("report", german) or ENGLISH.get(german, german)
        return text.format(**values) if values else text

    def values(self, german: str) -> str:
        """Mode and fans as :mod:`reifeos.control.describe` writes them."""
        return self._wording.values(german)

    def number(self, value: float, digits: int = 1) -> str:
        """1.234,5 (English: 1,234.5); a minus is a dash as wide as a plus."""
        text = f"{value:,.{digits}f}"
        if text.startswith("-"):
            text = DASH + text[1:] if text.strip("-0.,") else text[1:]
        marks = {",": self._wording.thousands, ".": self._wording.decimal}
        return text.translate(str.maketrans(marks))

    def date(self, ts: float) -> str:
        """01.12.2026 (Dec 1, 2026)"""
        day = datetime.fromtimestamp(ts)
        return self._wording.full_date(day.day, day.month, day.year)

    def moment(self, ts: float) -> str:
        """01.12.2026 10:00 (Dec 1, 2026, 10:00)"""
        return f"{self.date(ts)}{self._wording.between}{self.clock(ts)}"

    def short_moment(self, ts: float) -> str:
        """01.12.26 10:00 (Dec 1, 10:00), for a narrow column"""
        if self.language == "de":
            return datetime.fromtimestamp(ts).strftime("%d.%m.%y %H:%M")
        return f"{self.day_month(ts)}{self._wording.between}{self.clock(ts)}"

    def day_month(self, ts: float) -> str:
        """01.12. (Dec 1)"""
        day = datetime.fromtimestamp(ts)
        return self._wording.day_month(day.day, day.month)

    def month_year(self, ts: float) -> str:
        """12.2026 (Dec 2026)"""
        day = datetime.fromtimestamp(ts)
        return self._wording.month_year(day.month, day.year)

    @staticmethod
    def clock(ts: float) -> str:
        return datetime.fromtimestamp(ts).strftime("%H:%M")

    def weekday(self, ts: float) -> str:
        return self(WEEKDAYS[datetime.fromtimestamp(ts).weekday()])

    def day(self, ts: float) -> str:
        """Di. 01.12.2026 (Tue, Dec 1, 2026)"""
        return f"{self.weekday(ts)}{self._wording.between}{self.date(ts)}"

    def counted(self, count: int, one: str, many: str) -> str:
        """``one`` or ``many``, with the ``{count}`` in it."""
        return self(one if count == 1 else many, count=self.number(count, 0))

    def duration(self, seconds: float) -> str:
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
        text = self.counted(days, "{count} Tag", "{count} Tage")
        return f"{text} {hours} h" if hours else text

    def on_time(self, seconds: float) -> str:
        """6,2 h or 12 min, for a table."""
        return f"{self.number(seconds / 3600)} h" if seconds >= 3600 else self.duration(seconds)

    def percent(self, value: float | None) -> str:
        """The loss as a change of the weight, with its sign."""
        if value is None:
            return NONE
        text = self.number(-value, 1)
        return f"+{text} %" if -value >= 0.05 else f"{text} %"

    def grams(self, value: float | None) -> str:
        return NONE if value is None else self.number(value, 0)
