# SPDX-License-Identifier: GPL-3.0-only
"""Replay a Pi-Ager recording through ReifeOS' control and compare (step 2.12).

Freigabe 1: before ReifeOS may switch a real cabinet, it has to make the same decisions
Pi-Ager made in that cabinet. A copy of Pi-Ager's database holds what is needed: the
measurements (``all_sensors``) and every relay change (``*_status``). This module reads
the copy strictly read-only, feeds the measurements into :class:`ClimateStrategy` with
the settings from the same copy (mapped as ``reifeos import-piager`` maps them) and
compares the relays it switches with the ones Pi-Ager switched.

How the replay works:

* Pi-Ager runs a pass about every 6 s, but writes a measurement only every
  ``save_temperature_humidity_loops`` passes (12, so every 72 s); a relay change it
  writes at once. The replay runs the same passes: between two measurements it
  interpolates the readings linearly, one value per pass, and lets the control decide.
* The control's relays follow its own decisions, as on the cabinet. A gap of more than
  :data:`GAP_S` in the recording means Pi-Ager did not run (a reboot): the control
  starts afresh after it, like Pi-Ager.
* Wherever the relays differ, the comparison waits up to ``tolerance_s``. If they agree
  again by then, it was a shift in time (the interpolated readings cross a switching
  point a little earlier or later than the real ones); these are counted with their
  delay. A difference that lasts longer is a deviation.
* Every deviation is checked against the grid of the recording ("Messraster"): Pi-Ager
  decided on a reading taken between two recorded measurements, which the recording
  does not have. Typical case: at the end of a defrost the temperature creeps towards
  its end point, Pi-Ager reads 11.00 °C between two records, the records show at most
  10.99 °C. So the comparison runs the control again from shortly before the
  deviation, with readings shifted by :data:`SHIFTS` (at most 0.05 K and 0.5 %). If it
  then switches exactly like Pi-Ager, the deviation is explained by the grid and the
  replay carries on with that run. Otherwise it is reported as not explained, the
  control takes over Pi-Ager's relays and the deviation lasts until both agree again.

Not compared: the light, which the door switch and the light button switch as well
(neither is recorded), and the UV light if the switch acts on it. What the core does
when a sensor fails (the safe state after three failed readings) is not part of the
control and is not replayed; passes without a reading leave the relays as they are, as
in Pi-Ager.
"""

import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from itertools import product
from pathlib import Path
from typing import Final

from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import SwitchSettings
from reifeos.control.settings import (
    ClimateSettings,
    CompressorCheckSettings,
    DefrostSettings,
    SettingsError,
    TimerSettings,
)
from reifeos.control.strategy import ClimateStrategy
from reifeos.control.switch import SwitchAction
from reifeos.core import CabinetStatus
from reifeos.hardware import ClimateReading, Relay
from reifeos.piager_import import (
    PIAGER_RELAY_TABLES,
    PiAgerImportError,
    key_values,
    open_copy,
    piager_values,
    tables_of,
)

TOLERANCE_S: Final = 150.0
"""How long the relays may differ before it counts as a deviation: two records."""
GAP_S: Final = 300.0
"""A longer gap between two records means Pi-Ager did not run."""
DEFAULT_LOOPS: Final = 12
"""Pi-Ager's default for ``save_temperature_humidity_loops``."""
CHECKPOINTS: Final = 2
"""The replay may start from the last two records before a difference: Pi-Ager may have
read the decisive value just after a record, or just before it."""
SHIFTS: Final = ((0.05, 0.5), (-0.05, -0.5), (0.05, -0.5), (-0.05, 0.5))
"""Kelvin and percent by which the readings may differ from the recording between two
records: the noise of the records themselves is about 0.03 K."""

RELAY_TABLES: Final = {relay: table for table, relay in PIAGER_RELAY_TABLES.items()}


class CompareError(Exception):
    """The copy cannot be compared (message in German for the command line)."""


@dataclass(frozen=True, slots=True)
class Sample:
    """One record of ``all_sensors``."""

    ts: float
    climate: ClimateReading | None
    external: ClimateReading | None


@dataclass(frozen=True, slots=True)
class Pass:
    """One pass of the control: a record or a reading interpolated between two."""

    ts: float
    climate: ClimateReading | None
    external: ClimateReading | None
    record: bool = False
    """The pass of a record (the last of the passes between two records)."""
    restart: bool = False
    """Pi-Ager starts with this pass (the first record, or the first after a gap)."""


@dataclass(frozen=True, slots=True)
class Recording:
    """What the comparison takes from the copy."""

    path: Path
    version: str
    climate: ClimateSettings
    timers: TimerSettings | None
    defrost: DefrostSettings | None
    compressor_check: CompressorCheckSettings | None
    switch: SwitchSettings
    loops: int
    start: float
    end: float
    warnings: tuple[str, ...] = ()


@dataclass(slots=True)
class Delays:
    count: int = 0
    sum_s: float = 0.0
    max_s: float = 0.0

    def add(self, seconds: float) -> None:
        self.count += 1
        self.sum_s += seconds
        self.max_s = max(self.max_s, seconds)

    @property
    def mean_s(self) -> float:
        return self.sum_s / self.count if self.count else 0.0


@dataclass(slots=True)
class RelayResult:
    piager_switches: int = 0
    reifeos_switches: int = 0
    same_s: float = 0.0
    """Seconds both had the relay in the same state."""
    later: "Delays" = field(default_factory=lambda: Delays())
    """Differences gone within the tolerance, Pi-Ager switched first."""
    earlier: "Delays" = field(default_factory=lambda: Delays())
    """Differences gone within the tolerance, ReifeOS switched first."""
    deviations: int = 0


@dataclass(slots=True)
class Deviation:
    """Relays that differed for longer than the tolerance."""

    since: float
    piager: dict[Relay, bool]
    """The relays that differed, as Pi-Ager had them."""
    reifeos: dict[Relay, bool]
    climate: ClimateReading | None
    """The (interpolated) reading when it began."""
    defrosting: bool
    """ReifeOS defrosted when it began."""
    shift: tuple[float, float] | None = None
    """The readings shift that explains it (Messraster), ``None``: not explained."""
    until: float | None = None
    """When both agreed again; ``None``: not until the end of the recording."""

    @property
    def explained(self) -> bool:
        return self.shift is not None


@dataclass(slots=True)
class Comparison:
    relays: dict[Relay, RelayResult]
    not_compared: dict[Relay, str]
    """Relays left out, with the reason."""
    deviations: list[Deviation] = field(default_factory=list)
    records: int = 0
    records_without_reading: int = 0
    passes: int = 0
    restarts: int = 0
    """Restarts of Pi-Ager within the period (gaps in the recording)."""
    seconds: float = 0.0
    """Time compared (without the gaps)."""

    @property
    def unexplained(self) -> list[Deviation]:
        return [d for d in self.deviations if not d.explained]


# --- reading the copy ----------------------------------------------------------------------


def read_recording(
    source: sqlite3.Connection, path: Path, start: float | None, end: float | None
) -> Recording:
    """Settings and period from an open copy (see :func:`compare`)."""
    tables = tables_of(source)
    missing = {"all_sensors", "current_values"} - tables
    if missing:
        raise CompareError(f"{path}: Tabellen fehlen ({', '.join(sorted(missing))})")
    config = key_values(source, "config")
    values = piager_values(source, tables, config)
    try:
        climate = control_settings.settings_from_piager(values)
        timers = control_settings.timers_from_piager(values)
        defrost = control_settings.defrost_from_piager(values)
        check = control_settings.compressor_check_from_piager(values)
        switch = control_settings.switch_from_piager(values)
    except SettingsError as exc:
        raise CompareError(
            f"Die Pi-Ager-Einstellungen lassen sich nicht übernehmen: {exc}"
        ) from exc
    version = ""
    if "system" in tables:
        version = str(key_values(source, "system").get("pi_ager_version") or "")
    loops_value = config.get("save_temperature_humidity_loops")
    loops = int(loops_value) if isinstance(loops_value, int | float) and loops_value >= 1 else 0
    first, last = source.execute(
        "SELECT min(last_change), max(last_change) FROM all_sensors NOT INDEXED"
    ).fetchone()
    if first is None:
        raise CompareError(f"{path}: keine Messwerte aufgezeichnet (all_sensors ist leer)")
    changed = source.execute("SELECT max(last_change) FROM config").fetchone()[0] or 0
    status = source.execute(
        "SELECT value, last_change FROM current_values NOT INDEXED "
        "WHERE key = 'status_piager' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    warnings: list[str] = []
    running, started = (bool(status[0]), float(status[1])) if status else (True, None)
    if start is None:
        if not running:
            raise CompareError(
                f"Pi-Ager war beim Kopieren angehalten (seit {local_time(started)}): den "
                "Zeitraum mit --from und --to angeben, in dem es lief."
            )
        start = max(float(changed), started or float(first))
    else:
        if start < changed:
            warnings.append(
                f"Die Einstellungen wurden zuletzt am {local_time(changed)} geändert, davor "
                "regelte Pi-Ager mit anderen Werten als den verglichenen."
            )
        if started is not None and abs(start - started) > GAP_S:
            warnings.append(
                f"Der Zeitraum beginnt nicht mit einem Start von Pi-Ager ({local_time(started)}): "
                "Abtauen und Timer laufen in ReifeOS ab Beginn des Zeitraums und können "
                "versetzt sein."
            )
    if end is None:
        end = float(last)
    if not running and started is not None and end > started:
        warnings.append(f"Pi-Ager war ab {local_time(started)} angehalten.")
    if end <= start:
        raise CompareError(
            f"Der Zeitraum {local_time(start)} bis {local_time(end)} enthält keine Messwerte."
        )
    if not loops:
        loops = DEFAULT_LOOPS
        warnings.append(
            f"save_temperature_humidity_loops fehlt, angenommen: alle {loops} Durchläufe."
        )
    return Recording(
        path, version, climate, timers, defrost, check, switch, loops, start, end, tuple(warnings)
    )


def read_samples(source: sqlite3.Connection, start: float, end: float) -> Iterator[Sample]:
    """The records of the period, one after the other (not held in memory)."""
    # in rowid order, never through Pi-Ager's last_change index (see the import)
    rows = source.execute(
        "SELECT last_change, tempint, humint, tempext, humext FROM all_sensors NOT INDEXED "
        "WHERE last_change >= ? AND last_change <= ? ORDER BY id",
        (start, end),
    )
    previous = None
    for ts, temperature, humidity, temperature_ext, humidity_ext in rows:
        if previous is not None and ts <= previous:
            continue  # the clock went back (before NTP after a reboot)
        previous = ts
        yield Sample(
            float(ts),
            _reading(temperature, humidity),
            _reading(temperature_ext, humidity_ext),
        )


def _reading(temperature: object, humidity: object) -> ClimateReading | None:
    if isinstance(temperature, int | float) and isinstance(humidity, int | float):
        return ClimateReading(float(temperature), float(humidity))
    return None


def read_relay_changes(
    source: sqlite3.Connection, relays: Iterable[Relay], start: float, end: float
) -> tuple[dict[Relay, bool], list[tuple[float, Relay, bool]]]:
    """Pi-Ager's relay states at ``start`` and its changes up to ``end``, in time order."""
    tables = tables_of(source)
    initial: dict[Relay, bool] = {}
    changes: list[tuple[float, Relay, bool]] = []
    for relay in relays:
        table = RELAY_TABLES[relay]
        initial[relay] = current = False
        if table not in tables:
            continue
        rows = source.execute(
            f"SELECT last_change, value FROM {table} NOT INDEXED "
            "WHERE last_change <= ? ORDER BY id",
            (end,),
        )
        for ts, value in rows:
            on = bool(value)
            if ts <= start:
                initial[relay] = current = on
            elif on != current:  # Pi-Ager also writes a row now and then without a change
                changes.append((float(ts), relay, on))
                current = on
    changes.sort(key=lambda change: change[0])
    return initial, changes


def passes(samples: Iterable[Sample], loops: int) -> Iterator[Pass]:
    """Pi-Ager's passes: ``loops`` per record, readings interpolated in between."""
    previous: Sample | None = None
    for sample in samples:
        if previous is None or sample.ts - previous.ts > GAP_S:
            yield Pass(sample.ts, sample.climate, sample.external, record=True, restart=True)
        else:
            span = sample.ts - previous.ts
            for k in range(1, loops):
                f = k / loops
                yield Pass(
                    previous.ts + span * f,
                    _between(previous.climate, sample.climate, f),
                    _between(previous.external, sample.external, f),
                )
            yield Pass(sample.ts, sample.climate, sample.external, record=True)
        previous = sample


def _between(a: ClimateReading | None, b: ClimateReading | None, f: float) -> ClimateReading | None:
    if a is None or b is None:
        return None  # no reading in between: Pi-Ager did not have one either, or we don't know
    return ClimateReading(
        a.temperature + (b.temperature - a.temperature) * f,
        a.humidity + (b.humidity - a.humidity) * f,
    )


def _shifted(reading: ClimateReading | None, shift: tuple[float, float]) -> ClimateReading | None:
    if reading is None:
        return None
    return ClimateReading(reading.temperature + shift[0], reading.humidity + shift[1])


# --- the replay ------------------------------------------------------------------------------


def compared_relays(switch: SwitchSettings) -> tuple[list[Relay], dict[Relay, str]]:
    """The relays to compare, and those left out with the reason."""
    left_out = {
        Relay.LIGHT: "schaltet auch der Türschalter und die Licht-Taste, beides ist nicht "
        "aufgezeichnet"
    }
    if switch.uv is not SwitchAction.NONE:
        left_out[Relay.UV] = "der Türschalter schaltet es aus, das ist nicht aufgezeichnet"
    return [relay for relay in Relay if relay not in left_out], left_out


@dataclass(slots=True)
class _Difference:
    since: float
    climate: ClimateReading | None
    relays: dict[Relay, float]
    """Each differing relay and since when."""
    piager_first: set[Relay]
    """The relays Pi-Ager switched first (ReifeOS has not yet)."""
    settled: dict[Relay, float] = field(default_factory=dict)
    deviation: Deviation | None = None


class Replay:
    """Runs the passes through the control and compares them with Pi-Ager's relays."""

    def __init__(
        self,
        recording: Recording,
        initial: Mapping[Relay, bool],
        changes: list[tuple[float, Relay, bool]],
        relays: list[Relay],
        not_compared: dict[Relay, str],
        tolerance_s: float = TOLERANCE_S,
    ) -> None:
        self.recording = recording
        self.tolerance_s = tolerance_s
        self.compared = relays
        self.now = recording.start
        self.strategy = ClimateStrategy(
            recording.climate,
            recording.timers,
            recording.defrost,
            recording.compressor_check,
            clock=self._clock,
            wall_clock=self._clock,
        )
        self.relays = dict.fromkeys(Relay, False)
        self.piager = dict.fromkeys(Relay, False) | dict(initial)
        self._changes = changes
        self._next_change = 0
        self.result = Comparison({relay: RelayResult() for relay in relays}, not_compared)
        self._difference: _Difference | None = None
        self._checkpoints: list[tuple[ClimateStrategy, dict[Relay, bool], int]] = []
        """The control after the last records without a difference: a twin, its relays
        and where its passes begin in ``_recent``."""
        self._recent: list[Pass] = []
        self._last: float | None = None
        self._status = CabinetStatus()
        self._piager_switched: set[Relay] = set()

    def _clock(self) -> float:
        return self.now

    def run(self, steps: Iterable[Pass]) -> Comparison:
        for step in steps:
            self.step(step)
        self._finish()
        return self.result

    def step(self, step: Pass) -> None:
        result = self.result
        result.passes += 1
        if step.record:
            result.records += 1
            if step.climate is None:
                result.records_without_reading += 1
        if step.restart:
            self._restart()
        elif self._last is not None:
            elapsed = step.ts - self._last
            result.seconds += elapsed
            for relay in self.compared:
                if self.relays[relay] == self.piager[relay]:
                    result.relays[relay].same_s += elapsed
        self.now = step.ts
        self._apply_piager(step.ts, count=not step.restart)
        decision = self._decide(self.strategy, self.relays, step.climate, step.external)
        if not step.restart:  # nor what ReifeOS sets at the start
            self._count_switches(decision)
        self.relays = decision
        if self._checkpoints:
            self._recent.append(step)
        self._compare(step)
        if step.record and self._difference is None:
            self._checkpoint()
        self._last = step.ts

    def _count_switches(self, relays: Mapping[Relay, bool]) -> None:
        for relay in self.compared:
            if relays[relay] != self.relays[relay]:
                self.result.relays[relay].reifeos_switches += 1

    def _checkpoint(self) -> None:
        self._checkpoints.append((self.strategy.twin(), dict(self.relays), len(self._recent)))
        if len(self._checkpoints) > CHECKPOINTS:
            cut = self._checkpoints[1][2]
            self._checkpoints = [(s, r, i - cut) for s, r, i in self._checkpoints[1:]]
            del self._recent[:cut]

    def _forget_checkpoints(self) -> None:
        self._checkpoints = []
        self._recent = []

    def _restart(self) -> None:
        if self._last is not None:
            self.result.restarts += 1
            difference = self._difference
            if difference is not None and difference.deviation is not None:
                difference.deviation.until = self._last
            self._difference = None
            self._forget_checkpoints()
            self.strategy.restart()
            self.relays = dict.fromkeys(Relay, False)

    def _apply_piager(self, now: float, *, count: bool) -> None:
        changes = self._changes
        self._piager_switched.clear()
        while self._next_change < len(changes) and changes[self._next_change][0] <= now:
            _, relay, on = changes[self._next_change]
            self._next_change += 1
            if self.piager[relay] != on:
                self.piager[relay] = on
                self._piager_switched.add(relay)
                if count:  # what Pi-Ager sets at its start is not a switch
                    self.result.relays[relay].piager_switches += 1

    def _decide(
        self,
        strategy: ClimateStrategy,
        relays: Mapping[Relay, bool],
        climate: ClimateReading | None,
        external: ClimateReading | None,
    ) -> dict[Relay, bool]:
        status = self._status
        status.climate = climate
        status.climate_external = external
        status.relays = dict(relays)
        return dict(relays) | dict(strategy.decide(status))

    def _compare(self, step: Pass) -> None:
        differing = [relay for relay in self.compared if self.relays[relay] != self.piager[relay]]
        difference = self._difference
        if difference is None:
            if differing:
                since = dict.fromkeys(differing, step.ts)
                first = self._piager_switched & set(differing)
                self._difference = _Difference(step.ts, step.climate, since, first)
            return
        for relay in differing:
            if relay not in difference.relays or relay in difference.settled:
                difference.relays[relay] = step.ts
                difference.settled.pop(relay, None)
                if relay in self._piager_switched:
                    difference.piager_first.add(relay)
                else:
                    difference.piager_first.discard(relay)
        for relay in difference.relays:
            if relay not in differing and relay not in difference.settled:
                difference.settled[relay] = step.ts
        if not differing:
            self._settle(difference, step.ts)
            return
        if difference.deviation is None and step.ts - difference.since > self.tolerance_s:
            self._deviation(difference, differing, step.ts)

    def _settle(self, difference: _Difference, now: float) -> None:
        self._difference = None
        if difference.deviation is not None:
            difference.deviation.until = now
            return
        for relay, since in difference.relays.items():
            result = self.result.relays[relay]
            delays = result.later if relay in difference.piager_first else result.earlier
            delays.add(difference.settled[relay] - since)

    def _deviation(self, difference: _Difference, differing: list[Relay], now: float) -> None:
        deviation = Deviation(
            difference.since,
            {relay: self.piager[relay] for relay in differing},
            {relay: self.relays[relay] for relay in differing},
            difference.climate,
            self.strategy.defrosting,
        )
        self.result.deviations.append(deviation)
        for relay in difference.relays:
            self.result.relays[relay].deviations += 1
        explanation = self._explain()
        if explanation is not None:
            deviation.shift, self.strategy, relays = explanation
            self._count_switches(relays)
            self.relays = relays
            deviation.until = now
            self._difference = None
            return
        # not explained: go on from Pi-Ager's relays until both agree again
        difference.deviation = deviation
        for relay in self.compared:
            self.relays[relay] = self.piager[relay]
        self._forget_checkpoints()

    def _explain(
        self,
    ) -> tuple[tuple[float, float], ClimateStrategy, dict[Relay, bool]] | None:
        """Run the control again from one of the last two records before the difference
        with shifted readings; the first run that ends exactly in Pi-Ager's relays
        explains it."""
        now = self.now
        try:
            for (base, base_relays, begin), shift in product(reversed(self._checkpoints), SHIFTS):
                twin, relays = base.twin(), dict(base_relays)
                for step in self._recent[begin:]:
                    self.now = step.ts
                    climate, external = (
                        _shifted(step.climate, shift),
                        _shifted(step.external, shift),
                    )
                    relays = self._decide(twin, relays, climate, external)
                if all(relays[relay] == self.piager[relay] for relay in self.compared):
                    return shift, twin, relays
        finally:
            self.now = now
        return None

    def _finish(self) -> None:
        difference = self._difference
        if difference is not None and difference.deviation is not None:
            difference.deviation.until = None


def compare(
    path: Path,
    start: float | None = None,
    end: float | None = None,
    *,
    tolerance_s: float = TOLERANCE_S,
) -> tuple[Recording, Comparison]:
    """Compare ReifeOS' control with the recording in the copy at ``path``.

    Without ``start`` the period begins with Pi-Ager's last start or the last change of
    its settings, whichever is later; without ``end`` it lasts to the last record.
    """
    try:
        source = open_copy(path)
    except PiAgerImportError as exc:
        raise CompareError(str(exc)) from exc
    try:
        recording = read_recording(source, path, start, end)
        relays, not_compared = compared_relays(recording.switch)
        initial, changes = read_relay_changes(source, relays, recording.start, recording.end)
        replay = Replay(recording, initial, changes, relays, not_compared, tolerance_s)
        samples = read_samples(source, recording.start, recording.end)
        return recording, replay.run(passes(samples, recording.loops))
    except sqlite3.DatabaseError as exc:
        raise CompareError(f"{path} lässt sich nicht lesen: {exc}") from exc
    finally:
        source.close()


# --- the report ------------------------------------------------------------------------------


def local_time(ts: float | None) -> str:
    if ts is None:
        return "?"
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M:%S")


def _number(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _count(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def duration_text(seconds: float) -> str:
    minutes = round(seconds / 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} Tage {hours} h" if days > 1 else f"1 Tag {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min"
    return f"{round(seconds)} s"


def _states(states: Mapping[Relay, bool]) -> str:
    from reifeos.relaytest import RELAY_LABELS

    return ", ".join(f"{RELAY_LABELS[r]} {'ein' if on else 'aus'}" for r, on in states.items())


def _shift_text(shift: tuple[float, float]) -> str:
    def signed(value: float, digits: int) -> str:
        return ("+" if value >= 0 else "-") + _number(abs(value), digits)

    temperature, humidity = shift
    return f"{signed(temperature, 2)} K, {signed(humidity, 1)} %"


def _reading_text(climate: ClimateReading | None) -> str:
    if climate is None:
        return "ohne Messwert"
    return f"bei {_number(climate.temperature, 2)} °C, {_number(climate.humidity, 1)} %"


def _kind(deviation: Deviation) -> str:
    defrosting = " (ReifeOS taut ab)" if deviation.defrosting else ""
    return (
        f"Pi-Ager: {_states(deviation.piager)}; ReifeOS: {_states(deviation.reifeos)}{defrosting}"
    )


def deviation_lines(deviation: Deviation) -> list[str]:
    """One deviation: when, what differed and whether the grid explains it."""
    lines = [
        f"  {local_time(deviation.since)} {_reading_text(deviation.climate)}",
        f"      {_kind(deviation)}",
    ]
    if deviation.shift is not None:
        lines.append(
            "      erklärt (Messraster): mit Messwerten um "
            f"{_shift_text(deviation.shift)} schaltet ReifeOS genauso"
        )
    elif deviation.until is None:
        lines.append("      NICHT erklärt, verschieden bis zum Ende der Aufzeichnung")
    else:
        lines.append(
            "      NICHT erklärt, verschieden für "
            f"{duration_text(deviation.until - deviation.since)}"
        )
    return lines


def _delays_text(delays: Delays) -> str:
    return f"{delays.count}, Ø {round(delays.mean_s)} s" if delays.count else "-"


def report(
    recording: Recording,
    result: Comparison,
    *,
    tolerance_s: float = TOLERANCE_S,
    every_deviation: bool = False,
) -> list[str]:
    """The comparison in words, for ``reifeos compare-piager``."""
    from reifeos.control import describe
    from reifeos.relaytest import RELAY_LABELS

    p = recording.climate.parameters()
    version = f" (Pi-Ager {recording.version})" if recording.version else ""
    interval = (recording.end - recording.start) / max(result.records - 1, 1)
    lines = [
        f"Kopie:     {recording.path}{version}",
        f"Zeitraum:  {local_time(recording.start)} bis {local_time(recording.end)} "
        f"({duration_text(recording.end - recording.start)})",
        f"Messwerte: {_count(result.records)}, etwa alle {round(interval)} s, eingespielt in "
        f"{_count(result.passes)} Durchläufen wie bei Pi-Ager",
        f"           ({recording.loops} je Messwert, die Werte dazwischen linear verbunden)",
    ]
    if result.records_without_reading:
        lines.append(f"           davon {_count(result.records_without_reading)} ohne Messwert")
    if result.restarts:
        lines.append(
            f"Neustarts: {result.restarts} (Lücken über {round(GAP_S / 60)} min in der "
            "Aufzeichnung, danach beginnt die Regelung neu)"
        )
    lines += [
        "",
        f"Regelung aus der Kopie: {describe.mode_text(p.mode)}, "
        f"{_number(p.setpoint_temperature)} °C, {_number(p.setpoint_humidity, 0)} %",
    ]
    for label, text in describe.temperature_lines(p) + describe.humidity_lines(p):
        lines.append(f"  {label:<12}{text}")
    defrost = describe.defrost_text(recording.defrost, "", p.setpoint_temperature)
    lines.append(f"  {'Abtauen':<12}{defrost}")

    lines += [
        "",
        f"{'':<12}{'Schaltungen':^16}  {'gleicher':>8}  {'zeitversetzt, ReifeOS':^28}  Abwei-",
        f"{'Relais':<12}{'Pi-Ager':>8}{'ReifeOS':>8}  {'Zustand':>8}  {'später':<14}"
        f"{'früher':<14}  chungen",
    ]
    longest: tuple[float, Relay] | None = None
    for relay, r in result.relays.items():
        same = r.same_s / result.seconds * 100 if result.seconds else 100.0
        lines.append(
            f"{RELAY_LABELS[relay]:<12}{r.piager_switches:>8}{r.reifeos_switches:>8}  "
            f"{_number(same):>6} %  {_delays_text(r.later):<14}{_delays_text(r.earlier):<14}"
            f"{r.deviations:>7}"
        )
        for delays in (r.later, r.earlier):
            if delays.count and (longest is None or delays.max_s > longest[0]):
                longest = (delays.max_s, relay)
    for relay, reason in result.not_compared.items():
        lines.append(f"{RELAY_LABELS[relay]:<12}nicht verglichen: {reason}")
    lines.append(
        f"Zeitversetzt: verschieden, aber nach höchstens {round(tolerance_s)} s wieder gleich"
        + (
            f"; am längsten {round(longest[0])} s ({RELAY_LABELS[longest[1]]})."
            if longest is not None
            else "."
        )
    )

    deviations = result.deviations
    unexplained = result.unexplained
    lines.append("")
    if not deviations:
        lines.append(f"Keine Abweichungen (länger als {round(tolerance_s)} s verschieden).")
    else:
        explained = [d for d in deviations if d.explained]
        lines.append(
            f"Abweichungen (länger als {round(tolerance_s)} s verschieden): {len(deviations)}, "
            f"davon {len(explained)} durch das Messraster erklärt, "
            f"{len(unexplained)} nicht erklärt"
        )
        if every_deviation:
            for deviation in deviations:
                lines += deviation_lines(deviation)
        else:
            kinds: dict[str, int] = {}
            for deviation in explained:
                kinds[_kind(deviation)] = kinds.get(_kind(deviation), 0) + 1
            for kind, count in sorted(kinds.items(), key=lambda item: -item[1]):
                lines.append(f"  {count:>5} erklärt: {kind}")
            if explained:
                lines.append("         (jede einzeln mit --all)")
            for deviation in unexplained:
                lines += deviation_lines(deviation)
    for warning in recording.warnings:
        lines.append(f"Achtung: {warning}")
    return lines


__all__ = [
    "GAP_S",
    "SHIFTS",
    "TOLERANCE_S",
    "CompareError",
    "Comparison",
    "Delays",
    "Deviation",
    "Pass",
    "Recording",
    "RelayResult",
    "Replay",
    "Sample",
    "compare",
    "passes",
    "read_recording",
    "read_relay_changes",
    "read_samples",
    "report",
]
