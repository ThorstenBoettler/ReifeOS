# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import io
import itertools
from collections.abc import Callable
from pathlib import Path

import pytest

from reifeos import probetest
from reifeos.cli import EXIT_FAILURE, main
from reifeos.db import Database, calibrations
from reifeos.db.database import connect
from reifeos.hardware import mcp3204
from reifeos.hardware.mcp3204 import PROBE_TYPES, Mcp3204, probe_calibration
from reifeos.probetest import ChannelTypes, ProbeTypeError, calibration_for, channel_types
from test_hardware_mcp3204 import FakeConverter


def converter(raws: dict[int, Callable[[], int]]) -> tuple[Mcp3204, FakeConverter]:
    fake = FakeConverter(lambda channel: raws[channel]())
    return Mcp3204(fake), fake


def alternating() -> Callable[[], int]:
    wave = itertools.cycle([2048 + 600, 2048 - 600])
    return lambda: next(wave)


def test_type_list() -> None:
    lines = probetest.type_lines()
    assert len(lines) == 20
    assert lines[0] == "  1  Fantast       NTC, 50,08 kΩ bei 25 °C"
    assert lines[17] == " 18  LEM-HO6P-AC   Stromsensor (Wechselstrom), nur an Kanal 4"
    assert lines[-1].startswith("  0  (keiner)")


def test_channel_types_like_the_service() -> None:
    fantast = probe_calibration(1, PROBE_TYPES[1])
    lem_dc = probe_calibration(19, PROBE_TYPES[19])
    types = channel_types({"meat_probe_1": fantast, "meat_probe_2": {}}, current_sensor=True)
    assert types.types == {1: PROBE_TYPES[1], 4: PROBE_TYPES[18]}
    assert types.problems == ("Kanal 2: gespeicherter Typ ungültig (a fehlt oder ist keine Zahl)",)
    types = channel_types({"meat_probe_4": lem_dc}, current_sensor=True)
    assert types.types == {4: PROBE_TYPES[19]}
    types = channel_types({"meat_probe_4": fantast}, current_sensor=False)
    assert types.types == {4: PROBE_TYPES[1]}


def test_each_channel_gets_a_line() -> None:
    adc, _ = converter({0: lambda: 2000, 1: lambda: 4095, 2: lambda: 1000, 3: alternating()})
    assert probetest.read_channel(adc, 1, PROBE_TYPES[1]) == (
        "Kanal 1  Fantast         2000/4095     44,9 kΩ  27,5 °C"
    )
    assert probetest.read_channel(adc, 2, PROBE_TYPES[1]) == (
        "Kanal 2  Fantast         4095/4095  nicht eingesteckt"
    )
    assert probetest.read_channel(adc, 3, None) == "Kanal 3  ohne Typ        1000/4095     15,2 kΩ"
    assert probetest.read_channel(adc, 4, PROBE_TYPES[18]) == (
        "Kanal 4  LEM-HO6P-AC     2048/4095  1,944 A"
    )
    assert probetest.read_channel(adc, 2, PROBE_TYPES[18]).endswith(
        "Stromsensoren misst ReifeOS nur an Kanal 4"
    )
    adc, _ = converter({3: lambda: 4095})
    assert probetest.read_channel(adc, 4, PROBE_TYPES[19]).endswith("nicht angeschlossen")


def test_reading_once_and_watching() -> None:
    adc, fake = converter({0: lambda: 2000, 1: lambda: 0, 2: lambda: 0, 3: lambda: 2048})
    out = io.StringIO()
    types = ChannelTypes({1: PROBE_TYPES[1]}, ("Kanal 2: kaputt",))
    assert probetest.run(adc, types, interval=None, out=out)
    lines = out.getvalue().splitlines()
    assert lines[0] == "Hinweis: Kanal 2: kaputt"
    assert lines[1].endswith("27,5 °C") and lines[2].endswith("nicht eingesteckt")
    assert len(lines) == 5 and fake.closed == 1

    out = io.StringIO()
    waits: list[float] = []
    assert probetest.run(adc, types, interval=2.5, out=out, sleep=waits.append, rounds=2)
    assert waits == [2.5] and out.getvalue().count("Kanal 1") == 2

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    out = io.StringIO()
    assert probetest.run(adc, types, interval=1.0, out=out, sleep=interrupt)
    assert out.getvalue().count("Kanal 1") == 1


def test_a_bus_error_is_reported_with_a_hint(tmp_path: Path) -> None:
    from reifeos.hardware.spi import SpiDevice

    adc = Mcp3204(SpiDevice(1, dev_dir=tmp_path))
    out = io.StringIO()
    assert not probetest.run(adc, ChannelTypes({}), interval=None, out=out)
    assert "Fehler: SPI-Bus 1 fehlt" in out.getvalue()
    assert "dtoverlay=spi1-1cs,cs0_pin=16" in out.getvalue()

    def broken(channel: int) -> int:
        raise OSError(5, "Input/output error")

    fake = FakeConverter(broken)
    out = io.StringIO()
    assert not probetest.read_all(Mcp3204(fake), ChannelTypes({}), out)
    assert out.getvalue() == "Fehler: Input/output error\n" and fake.closed == 1


def test_what_probes_set_stores() -> None:
    assert calibration_for(1, "fantast") == probe_calibration(1, PROBE_TYPES[1])
    assert calibration_for(4, "18") == probe_calibration(18, PROBE_TYPES[18])
    assert calibration_for(2, "0") is None and calibration_for(2, "aus") is None
    with pytest.raises(ProbeTypeError, match="Kanal 5 gibt es nicht"):
        calibration_for(5, "1")
    with pytest.raises(ProbeTypeError, match="reifeos probes types"):
        calibration_for(1, "Thermometer")
    with pytest.raises(ProbeTypeError, match="nur an Kanal 4"):
        calibration_for(1, "LEM-HO6P-DC")


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "reifeos.toml"
    path.write_text(
        f'data_dir = "{tmp_path}"\n[hardware]\nmeat_probes = 2\ncurrent_sensor = true\n',
        encoding="utf-8",
    )
    return path


def stored(tmp_path: Path) -> dict[str, object]:
    conn = connect(tmp_path / "reifeos.sqlite3", read_only=True)
    try:
        return dict(calibrations.get_all(conn))
    finally:
        conn.close()


def test_probes_command(
    tmp_path: Path,
    config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def create() -> None:
        async with Database(tmp_path / "reifeos.sqlite3"):
            pass

    base = ["--config", str(config), "probes"]
    assert main([*base, "types"]) == 0
    assert "Weber_6743" in capsys.readouterr().out
    assert main([*base, "set", "1", "Fantast"]) == EXIT_FAILURE
    assert "Keine Datenbank" in capsys.readouterr().err

    asyncio.run(create())
    assert main([*base, "set", "1", "Fantast"]) == 0
    out = capsys.readouterr().out
    assert "Kanal 1: Fantast gespeichert." in out and "systemctl restart" in out
    assert main([*base, "set", "3", "1"]) == 0
    assert "Der Dienst liest nur Kanal 1 bis 2" in capsys.readouterr().out
    assert main([*base, "set", "4", "Fantast"]) == 0
    assert "misst Kanal 4 den Strom" in capsys.readouterr().out
    assert main([*base, "set", "4", "19"]) == 0
    assert "Hinweis" not in capsys.readouterr().out
    assert main([*base, "set", "3", "0"]) == 0
    assert "Kanal 3: kein Fühler mehr eingestellt." in capsys.readouterr().out
    assert stored(tmp_path) == {
        "meat_probe_1": probe_calibration(1, PROBE_TYPES[1]),
        "meat_probe_4": probe_calibration(19, PROBE_TYPES[19]),
    }
    assert main([*base, "set", "2", "LEM-HO6P-AC"]) == EXIT_FAILURE
    assert "nur an Kanal 4" in capsys.readouterr().err

    raws: dict[int, Callable[[], int]] = {0: lambda: 2000, 1: lambda: 4095, 2: lambda: 1000}
    raws[3] = lambda: 2648
    adc, _ = converter(raws)
    buses: list[int] = []

    def open_mcp3204(bus: int) -> Mcp3204:
        buses.append(bus)
        return adc

    monkeypatch.setattr(mcp3204, "open_mcp3204", open_mcp3204)
    assert main(base) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "MCP3204 an /dev/spidev1.0 (Rohwert von 0 bis 4095)"
    assert lines[1].endswith("27,5 °C") and "nicht eingesteckt" in lines[2]
    assert (
        lines[3].endswith("15,2 kΩ") and lines[4] == "Kanal 4  LEM-HO6P-DC     2648/4095  2,029 A"
    )
    assert buses == [1]

    (tmp_path / "reifeos.sqlite3").unlink()
    assert main(base) == 0
    out = capsys.readouterr().out
    assert out.startswith("Hinweis: Fühlertypen nicht lesbar, nur Rohwerte. Keine Datenbank")
    assert "Kanal 1  ohne Typ" in out and "Kanal 4  LEM-HO6P-AC" in out
