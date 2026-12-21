# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Dateien opt/pi-ager/mcp3204.py und opt/pi-ager/pi_ager_mcp3204.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""Meat probes and the current sensor on the MCP3204 (step 2.8).

Pi-Ager reads up to four probes through an MCP3204, a 12-bit converter on SPI bus 1
(chip select on GPIO 16). Each probe is an NTC in a voltage divider with 47 kΩ; the
temperature follows from its resistance with the Steinhart-Hart equation and three
coefficients per probe type. Channel 4 can instead carry a LEM current transducer on
the compressor's supply line: the current follows from the voltage around the
transducer's reference, as RMS of 100 samples for alternating current.

Everything is computed exactly as in Pi-Ager (``CONVERT_MCP.getValue``), including its
quirks: 273 instead of 273.15 for Kelvin and readings below 15 or above 4080 counted as
"nothing plugged in". The tests compare it with Pi-Ager's unchanged code.

The probe types (:data:`PROBE_TYPES`) are Pi-Ager's table ``meat_sensortypes``. Which
type sits on which channel is a calibration (``meat_probe_1`` ... ``meat_probe_4``; a LEM
type on channel 4 is the current sensor), taken over by the Pi-Ager import or set with
``reifeos probes set``.
"""

import asyncio
import math
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from reifeos.db._common import JsonValue
from reifeos.hardware.interfaces import SensorError
from reifeos.hardware.spi import SpiDevice, SpiTransport, describe_error

ADC_MAX: Final = 4095
SPEED_HZ: Final = 100_000
"""Pi-Ager's ``max_speed_hz``."""
CHANNELS: Final = 4
CURRENT_CHANNEL: Final = 4
"""The channel of the current sensor (Pi-Ager: meat probe 4)."""
NTC_SAMPLES: Final = 10
"""Readings averaged per probe (Pi-Ager's ``readAverage``)."""
DIVIDER_KOHM: Final = 47.0
"""The fixed resistor of the voltage divider (Pi-Ager's ``messWiderstand``)."""
LOWEST: Final = 15
HIGHEST: Final = 4080
"""Readings outside count as "not plugged in" (Pi-Ager)."""
LOCK_TIMEOUT_S: Final = 5.0


@dataclass(frozen=True, slots=True)
class NtcType:
    """A probe with an NTC: Steinhart-Hart coefficients and its resistance at 25 °C."""

    name: str
    a: float
    b: float
    c: float
    rn: float
    """Kiloohms."""


@dataclass(frozen=True, slots=True)
class CurrentType:
    """A LEM current transducer."""

    name: str
    ac: bool
    """Alternating current: RMS of ``samples`` single readings; else their mean."""
    ref_voltage: float
    sensitivity: float
    """Millivolts per ampere and turn."""
    turns: int
    """How often the wire goes through the transducer."""
    samples: int


type ProbeType = NtcType | CurrentType

PROBE_TYPES: Final[Mapping[int, ProbeType]] = {
    1: NtcType("Fantast", 0.003355834, 0.00025698192, 1.6391056e-06, 50.08),
    2: NtcType("MAVERICK", 0.003356158, 0.00022237925, 2.652016e-06, 1004.0),
    3: NtcType("iGrill2", 0.0033562424, 0.00025319218, 2.7988397e-06, 99.61),
    4: NtcType("ThermoWorks", 0.0033556417, 0.0002519145, 2.360696e-06, 97.31),
    5: NtcType("ET-73", 0.00335672, 0.000291888, 4.39054e-06, 200.0),
    6: NtcType("PERFEKTION", 0.003356199, 0.00024352911, 3.4519389e-06, 200.1),
    7: NtcType("100K6A1B", 0.00335639, 0.000241116, 2.43362e-06, 100.0),
    8: NtcType("FANTAST_NEU", 0.00334519, 0.000243825, 2.61726e-06, 220.0),
    9: NtcType("100K3950", 0.0033527432, 0.00025977101, 3.693425e-06, 100.0),
    10: NtcType("Inkbird", 0.0033552456, 0.00025608666, 1.9317204e-06, 48.59),
    11: NtcType("5K3A1B", 0.0033555, 0.000257, 2.43e-06, 5.0),
    12: NtcType("ET-735", 0.0033566373, 0.00019664428, 9.6248678e-07, 998.9),
    13: NtcType("Acurite", 0.0033555291, 0.00025249073, 2.5667292e-06, 50.21),
    14: NtcType("ODC", 0.0033538614, 0.00022352517, 2.4382337e-06, 1000.0),
    15: NtcType("Santos", 0.0033561093, 0.00023552814, 2.1375541e-06, 200.82),
    16: NtcType("SmokeMAX", 0.0033561946, 0.0002550005, 2.5976258e-06, 99.645),
    17: NtcType("Weber_6743", 0.0033558796, 0.00027111149, 3.1838428e-06, 102.315),
    18: CurrentType("LEM-HO6P-AC", True, 1.651, 82.9, 3, 100),
    19: CurrentType("LEM-HO6P-DC", False, 1.6672, 76.67, 3, 50),
}
"""Pi-Ager's probe types by their number (``meat_sensortypes``; 0 is "------", none)."""
DEFAULT_CURRENT_TYPE: Final = 18
"""The type Pi-Ager's compressor check needs."""


def find_type(name_or_number: str) -> tuple[int, ProbeType]:
    """A type of :data:`PROBE_TYPES` by its number or name (case ignored)."""
    text = name_or_number.strip()
    if text.isdigit() and int(text) in PROBE_TYPES:
        return int(text), PROBE_TYPES[int(text)]
    for number, probe in PROBE_TYPES.items():
        if probe.name.lower() == text.lower():
            return number, probe
    raise KeyError(text)


def probe_calibration(number: int, probe: ProbeType) -> dict[str, JsonValue]:
    """How a probe type is stored as calibration (as the Pi-Ager import does it)."""
    if isinstance(probe, NtcType):
        return {
            "type_id": number,
            "name": probe.name,
            "a": probe.a,
            "b": probe.b,
            "c": probe.c,
            "rn": probe.rn,
        }
    return {
        "type_id": number,
        "name": probe.name,
        "mode": "AC" if probe.ac else "DC",
        "ref_voltage": probe.ref_voltage,
        "sensitivity": probe.sensitivity,
        "turns": probe.turns,
        "n_average": probe.samples,
    }


def probe_from_calibration(value: Mapping[str, JsonValue]) -> ProbeType:
    """The probe type of a stored calibration; :class:`ValueError` says what is wrong."""

    def number(key: str) -> float:
        item = value.get(key)
        if isinstance(item, bool) or not isinstance(item, int | float):
            raise ValueError(f"{key} fehlt oder ist keine Zahl")
        return float(item)

    name = str(value.get("name") or "ohne Namen")
    if "mode" not in value:
        ntc = NtcType(name, number("a"), number("b"), number("c"), number("rn"))
        if ntc.rn <= 0:
            raise ValueError("rn muss größer als 0 sein")
        return ntc
    mode = value.get("mode")
    if mode not in ("AC", "DC"):
        raise ValueError(f"mode muss AC oder DC sein, nicht {mode!r}")
    turns, samples = number("turns"), number("n_average")
    probe = CurrentType(
        name, mode == "AC", number("ref_voltage"), number("sensitivity"), int(turns), int(samples)
    )
    if probe.sensitivity == 0 or probe.turns < 1 or probe.samples < 1:
        raise ValueError("sensitivity, turns und n_average dürfen nicht 0 sein")
    return probe


@dataclass(frozen=True, slots=True)
class ProbeSetup:
    """What the service reads on the MCP3204: a type per probe and the current sensor."""

    meat: tuple[NtcType | None, ...] = ()
    """Channels 1 to ``meat_probes``; ``None`` where no usable type is set."""
    current: CurrentType | None = None
    """Channel 4, if ``current_sensor`` is set."""
    problems: tuple[str, ...] = ()
    """In German, for the log and ``reifeos probes``."""


def probe_setup(
    meat_probes: int, current_sensor: bool, stored: Mapping[str, Mapping[str, JsonValue]]
) -> ProbeSetup:
    """The probe types from the calibrations ``meat_probe_1`` ... ``meat_probe_4``.

    Channel 4 is the current sensor with ``current_sensor``: its calibration if that is a
    current transducer (Pi-Ager's probe 4 of type 18 or 19), else LEM-HO6P-AC.
    """
    problems = []
    types: dict[int, ProbeType] = {}
    for channel in range(1, CHANNELS + 1):
        value = stored.get(f"meat_probe_{channel}")
        if value is None:
            continue
        try:
            types[channel] = probe_from_calibration(value)
        except ValueError as exc:
            problems.append(f"Fühler {channel}: gespeicherter Typ ungültig ({exc})")
    meat: list[NtcType | None] = []
    for channel in range(1, meat_probes + 1):
        probe = types.get(channel)
        if isinstance(probe, NtcType):
            meat.append(probe)
            continue
        meat.append(None)
        if isinstance(probe, CurrentType):
            problems.append(
                f"Fühler {channel} ist als Stromsensor eingestellt ({probe.name}), zeigt also "
                f"nichts an. Einen Fühlertyp einstellen: reifeos probes set {channel} TYP"
            )
        elif channel not in types:
            problems.append(
                f"Fühler {channel} hat keinen Typ und zeigt nichts an: "
                f"reifeos probes set {channel} TYP"
            )
    current = None
    if current_sensor:
        fourth = types.get(CURRENT_CHANNEL)
        if isinstance(fourth, CurrentType):
            current = fourth
        else:
            default = PROBE_TYPES[DEFAULT_CURRENT_TYPE]
            assert isinstance(default, CurrentType)
            current = default
            if fourth is not None:
                problems.append(
                    f"Kanal {CURRENT_CHANNEL} ist als Fühler {fourth.name} eingestellt, mit "
                    f"current_sensor misst er aber den Strom; es gilt {default.name}"
                )
    return ProbeSetup(tuple(meat), current, tuple(problems))


# --- conversion (pi_ager_mcp3204.py, CONVERT_MCP.getValue) ------------------------------


def plugged_in(raw: float) -> bool:
    return LOWEST <= raw <= HIGHEST


def ntc_resistance(raw: float) -> float:
    """Resistance of the NTC in kiloohms (the converter reads the divider's other side)."""
    return DIVIDER_KOHM * ((4096.0 / (ADC_MAX - raw)) - 1)


def ntc_temperature(raw: float, probe: NtcType) -> float | None:
    """°C from the mean reading, ``None`` if nothing is plugged in or the value is absurd."""
    if not plugged_in(raw):
        return None
    try:
        v = math.log(ntc_resistance(raw) / probe.rn)
        value = (1 / (probe.a + probe.b * v + probe.c * v * v)) - 273
    except (ValueError, ZeroDivisionError, OverflowError):
        return None  # e.g. while plugging a probe in or out (Pi-Ager: bare except)
    return round(value, 3)


def _amperes(raw: float, probe: CurrentType) -> float:
    volts = raw * 3.3 / 4095.0
    volts = volts - probe.ref_voltage
    return volts / probe.sensitivity / probe.turns * 1000.0


# --- the converter (mcp3204.py) ---------------------------------------------------------


class Mcp3204:
    """The converter on its SPI device. Its lock keeps probes and current sensor apart."""

    def __init__(self, spi: SpiTransport) -> None:
        self.spi = spi
        self.lock = threading.Lock()

    def read(self, channel: int) -> int:
        """One conversion of ``channel`` (0 to 3), single-ended, 0 to 4095."""
        command = [4 | 2 | ((channel & 4) >> 2), (channel & 3) << 6, 0]
        reply = self.spi.transfer(bytes(command))
        return ((reply[1] & 15) << 8) + reply[2]

    def read_average(self, channel: int, samples: int = NTC_SAMPLES) -> float:
        return sum(self.read(channel) for _ in range(samples)) / samples

    def temperature(self, channel: int, probe: NtcType) -> float | None:
        return ntc_temperature(self.read_average(channel), probe)

    def current(self, channel: int, probe: CurrentType) -> float | None:
        """Amperes, ``None`` as soon as one reading is out of range (nothing attached)."""
        if not probe.ac:
            raw = self.read_average(channel, probe.samples)
            if not plugged_in(raw):
                return None
            return round(_amperes(raw, probe), 3)
        values = []
        for _ in range(probe.samples):
            raw_sample = self.read(channel)
            if not plugged_in(raw_sample):
                return None
            values.append(_amperes(raw_sample, probe))
        square_sum = 0.0
        for value in values:
            square_sum += value * value
        return round(math.sqrt(square_sum / probe.samples), 3)

    def close(self) -> None:
        self.spi.close()


def open_mcp3204(bus: int) -> Mcp3204:
    """The converter on ``/dev/spidev<bus>.0`` (opened on the first reading)."""
    return Mcp3204(SpiDevice(bus, speed_hz=SPEED_HZ))


class _Reader:
    def __init__(self, adc: Mcp3204, what: str) -> None:
        self._adc = adc
        self._what = what

    def _locked[T](self, read: Callable[[], T]) -> T:
        if not self._adc.lock.acquire(timeout=LOCK_TIMEOUT_S):
            raise SensorError(f"{self._what}: Der Wandler (MCP3204) ist belegt.")
        try:
            return read()
        except OSError as exc:
            self._adc.spi.close()
            spi = self._adc.spi
            if isinstance(spi, SpiDevice):
                raise SensorError(describe_error(exc, path=spi.path, bus=spi.bus)) from exc
            raise SensorError(f"{self._what}: {exc.strerror or exc}") from exc
        finally:
            self._adc.lock.release()


class Mcp3204MeatProbes(_Reader):
    """Probes on channels 1 to ``len(types)`` (implements ``MeatProbes``)."""

    def __init__(self, adc: Mcp3204, types: Sequence[NtcType | None]) -> None:
        super().__init__(adc, "Fleischfühler")
        self.types = tuple(types)

    @property
    def channels(self) -> int:
        return len(self.types)

    async def read(self) -> tuple[float | None, ...]:
        return await asyncio.to_thread(self.read_blocking)

    def read_blocking(self) -> tuple[float | None, ...]:
        """°C per channel; ``None`` where nothing is plugged in or no type is set."""

        def read() -> tuple[float | None, ...]:
            return tuple(
                None if probe is None else self._adc.temperature(channel, probe)
                for channel, probe in enumerate(self.types)
            )

        return self._locked(read)


class Mcp3204CurrentSensor(_Reader):
    """The LEM transducer on channel 4 (implements ``CurrentSensor``)."""

    def __init__(self, adc: Mcp3204, probe: CurrentType) -> None:
        super().__init__(adc, f"Stromsensor {probe.name}")
        self.probe = probe

    async def read(self) -> float:
        return await asyncio.to_thread(self.read_blocking)

    def read_blocking(self) -> float:
        value = self._locked(lambda: self._adc.current(CURRENT_CHANNEL - 1, self.probe))
        if value is None:
            raise SensorError(
                f"Stromsensor {self.probe.name} an Kanal {CURRENT_CHANNEL}: Messwert außerhalb "
                "des Bereichs, ist er angeschlossen?"
            )
        return value
