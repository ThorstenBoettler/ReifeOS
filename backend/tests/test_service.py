# SPDX-License-Identifier: GPL-3.0-only
import asyncio
import contextlib
import itertools
import os
import signal
import socket
import sqlite3
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from fakeservers import FakeBroker
from helpertest import DEVICES as HELPER_DEVICES
from helpertest import STATUS as HELPER_STATUS
from helpertest import running_helper
from reifeos import timelapse
from reifeos.config import CoreSettings, HardwareSettings, Settings, SimulatorSettings
from reifeos.control import ClimateSettings, CompressorCheckSettings, Mode, TimerSettings, operation
from reifeos.control import settings as control_settings
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    MonitoringSettings,
    SwitchSettings,
)
from reifeos.control.switch import SwitchAction
from reifeos.db import Database, history, program_runs, programs, settings, timelapses
from reifeos.db._common import JsonValue
from reifeos.db.database import connect
from reifeos.db.programs import Phase
from reifeos.hardware import factory
from reifeos.hardware.mithermometer import (
    SERVICE_DATA_UUID,
    Advertisement,
    AdvertisementCallback,
    MiThermometer,
)
from reifeos.hardware.simulator_control import CONTROL_FILENAME, SimulatorControl, write_control
from reifeos.notify.channels import Channels, MqttChannel
from reifeos.notify.credentials import CredentialStore
from reifeos.service import run


@pytest.fixture(autouse=True)
def _api_on_the_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service starts the API: in the tests on a free port that only this machine
    reaches (no firewall question on a Mac)."""
    monkeypatch.setenv("REIFEOS_API__HOST", "127.0.0.1")
    monkeypatch.setenv("REIFEOS_API__PORT", "0")


@pytest.fixture
def notify_socket(socket_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    path = str(socket_dir / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(path)
        sock.setblocking(False)
        monkeypatch.setenv("NOTIFY_SOCKET", path)
        yield sock


async def receive(sock: socket.socket) -> str:
    loop = asyncio.get_running_loop()
    data = await asyncio.wait_for(loop.sock_recv(sock, 256), timeout=2)
    return data.decode()


async def test_run_notifies_systemd_and_stops(
    tmp_path: Path, notify_socket: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WATCHDOG_USEC", "20000")  # ping every 10 ms
    settings = Settings(data_dir=tmp_path / "data")
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings, stop))

    assert (await receive(notify_socket)).startswith("READY=1")
    assert await receive(notify_socket) == "WATCHDOG=1"
    assert await receive(notify_socket) == "WATCHDOG=1"
    assert (tmp_path / "data").is_dir()

    stop.set()
    await asyncio.wait_for(service, timeout=2)
    messages = []
    while True:
        message = await receive(notify_socket)
        messages.append(message)
        if message == "STOPPING=1":
            break
    assert set(messages) <= {"WATCHDOG=1", "STOPPING=1"}


async def test_sigterm_stops_service(tmp_path: Path, notify_socket: socket.socket) -> None:
    service = asyncio.create_task(run(Settings(data_dir=tmp_path)))
    assert (await receive(notify_socket)).startswith("READY=1")
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(service, timeout=2)


async def test_signal_handlers_are_removed_after_stop(tmp_path: Path) -> None:
    stop = asyncio.Event()
    stop.set()
    await run(Settings(data_dir=tmp_path), stop)
    loop = asyncio.get_running_loop()
    assert not loop.remove_signal_handler(signal.SIGTERM)


async def test_service_fails_when_core_dies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """systemd must notice (exit code) when the core ends without being asked to."""

    async def broken_run(self: object, stop: asyncio.Event) -> None:
        raise ValueError("core broke")

    monkeypatch.setattr("reifeos.service.Core.run", broken_run)
    with pytest.raises(ValueError, match="core broke"):
        await asyncio.wait_for(run(Settings(data_dir=tmp_path)), timeout=2)


async def test_service_fails_when_core_returns_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def quitting_run(self: object, stop: asyncio.Event) -> None:
        return None

    monkeypatch.setattr("reifeos.service.Core.run", quitting_run)
    with pytest.raises(RuntimeError, match="unexpectedly"):
        await asyncio.wait_for(run(Settings(data_dir=tmp_path)), timeout=2)


async def test_without_climate_settings_the_control_stays_off(tmp_path: Path) -> None:
    stop = asyncio.Event()
    stop.set()
    await run(Settings(data_dir=tmp_path), stop)
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        events = await db.read(history.events)
    inactive = [e for e in events if e.kind == "control_inactive"]
    assert len(inactive) == 1
    assert inactive[0].severity == "warning"
    assert "import-piager" in inactive[0].message


async def test_stored_climate_settings_are_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=12.5)
        await db.write(lambda conn: control_settings.save_climate(conn, climate))
    stop = asyncio.Event()
    stop.set()
    caplog.set_level("INFO", logger="reifeos.service")
    await run(Settings(data_dir=tmp_path), stop)
    assert "Climate control: mode 0, 12.5 °C, 80 % (settings from ReifeOS)" in caplog.text
    assert "No timers" in caplog.text and "no timer settings" in caplog.text

    caplog.clear()
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        await db.write(lambda conn: control_settings.save_timers(conn, TimerSettings()))
    await run(Settings(data_dir=tmp_path), stop)
    assert "Climate control" in caplog.text and "No timers" not in caplog.text


async def test_defrost_and_compressor_check_problems_are_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=4.0)
        await db.write(lambda conn: control_settings.save_climate(conn, climate))
        broken: dict[str, JsonValue] = {
            "defrost": {"cycle_hours": 0},
            "compressor_check": {"repeat_min": 0},
        }
        await db.write(lambda conn: settings.save(conn, broken))
    stop = asyncio.Event()
    stop.set()
    caplog.set_level("INFO", logger="reifeos.service")
    await run(Settings(data_dir=tmp_path), stop)
    assert "No defrosting" in caplog.text and "cycle_hours" in caplog.text
    assert "The compressor is not checked" in caplog.text and "repeat_min" in caplog.text

    caplog.clear()
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        check = CompressorCheckSettings()
        await db.write(lambda conn: control_settings.save_compressor_check(conn, check))
    await run(Settings(data_dir=tmp_path), stop)
    assert "No current sensor configured" in caplog.text


async def test_the_service_runs_a_started_program(tmp_path: Path) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.COOLING, setpoint_temperature=7.0)

        def prepare(conn: sqlite3.Connection) -> None:
            control_settings.save_climate(conn, climate)
            program_id = programs.create(conn, "Salami", [Phase(24, temperature=18.0)])
            program = programs.get(conn, program_id)
            assert program is not None
            program_runs.start(conn, program)

        await db.write(prepare)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.5, stop.set)
    await run(Settings(data_dir=tmp_path, core=CoreSettings(measure_interval_s=0.05)), stop)
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        events = await db.read(history.events)
        setup = await db.read(control_settings.load)
        run_ = await db.read(program_runs.running)
    assert "program_started" in [e.kind for e in events]
    assert setup.climate is not None and setup.climate.setpoint_temperature == 18.0
    # stored exactly where it was when the service stopped
    assert run_ is not None and run_.phase == 1 and run_.phase_elapsed_s > 0


async def test_a_stopped_control_stays_stopped_until_it_is_started(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        climate = ClimateSettings(mode=Mode.HEATING_HUMIDIFYING, setpoint_temperature=30.0)
        await db.write(lambda conn: control_settings.save_climate(conn, climate))
        await db.write(operation.stop)
    settings_ = Settings(
        data_dir=tmp_path,
        core=CoreSettings(measure_interval_s=0.05),
        hardware=HardwareSettings(display=True),
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    async def start_later() -> None:
        await asyncio.sleep(0.5)
        async with Database(tmp_path / "reifeos.sqlite3") as db:
            await db.write(operation.start)  # reifeos control start
        await asyncio.sleep(0.5)
        stop.set()

    starter = loop.create_task(start_later())
    await run(settings_, stop)
    await starter
    assert "The control is stopped; start it with: reifeos control start" in caplog.text
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        events = await db.read(lambda c: history.events(c, limit=1000))
        changes = await db.read(lambda c: history.relay_changes(c, 0, 2**40))
    kinds = [e.kind for e in reversed(events)]
    assert "control_started" in kinds and "task_crashed" not in kinds
    started = next(e for e in events if e.kind == "control_started")
    assert started.data == {"source": "command"}
    switched = [c for c in changes if c.reason == "control" and c.state]
    assert switched and min(c.ts for c in switched) >= started.ts  # nothing before the start


async def test_every_alarm_can_be_triggered_in_the_simulator(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Fertig, wenn (2.7): every alarm in the simulator ends up in the event table."""
    caplog.set_level("INFO")
    async with Database(tmp_path / "reifeos.sqlite3") as db:

        def prepare(conn: sqlite3.Connection) -> None:
            climate = ClimateSettings(
                mode=Mode.COOLING_HUMIDIFYING, setpoint_temperature=7.0, setpoint_humidity=90.0
            )
            control_settings.save_climate(conn, climate)
            monitoring = MonitoringSettings(
                temperature_low=10.0,
                temperature_high=15.0,
                temperature_hysteresis=1.0,
                temperature_average_min=1,
                humidity_average_min=1,
                humidifier_check=True,
                humidifier_check_delay_min=10,
                humidifier_check_tolerance=5,
                shutdown_on_battery_low=True,
            )
            control_settings.save_model(conn, control_settings.MONITORING_KEY, monitoring)
            switch = SwitchSettings(light=SwitchAction.OPEN, uv=SwitchAction.OPEN)
            control_settings.save_model(conn, control_settings.SWITCH_KEY, switch)
            buzzer = BuzzerSettings.model_validate({"events": {"power_failed": "short"}})
            control_settings.save_model(conn, control_settings.BUZZER_KEY, buzzer)

        await db.write(prepare)

    control = tmp_path / CONTROL_FILENAME
    write_control(control, SimulatorControl(switch_closed=True, humidifier_broken=True))
    settings = Settings(
        data_dir=tmp_path,
        simulator=SimulatorSettings(speed=3000, noise=False),
        core=CoreSettings(measure_interval_s=0.02, input_interval_s=0.01),
    )
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings, stop))

    def kinds() -> list[str]:
        with contextlib.closing(connect(tmp_path / "reifeos.sqlite3", read_only=True)) as conn:
            return [event.kind for event in reversed(history.events(conn, limit=1000))]

    async def until(kind: str, count: int = 1) -> None:
        for _ in range(500):
            if kinds().count(kind) >= count:
                return
            await asyncio.sleep(0.02)
        raise AssertionError(f"no {kind} in {kinds()}")

    try:
        await until("switch_closed")  # closed at the start: reported at once, like Pi-Ager
        await until("temperature_high")  # 20 °C at the start
        await until("temperature_low")  # cooled down below 10 °C
        await until("humidifier_failure")  # the broken humidifier, after 10 minutes
        for change, kind in (
            (SimulatorControl(switch_closed=False), "switch_opened"),
            (SimulatorControl(power_failed=True), "power_failed"),
            (SimulatorControl(power_failed=True, battery_low=True), "ups_battery_low"),
            (SimulatorControl(), "power_restored"),
            (SimulatorControl(), "ups_battery_ok"),
        ):
            write_control(control, change)
            await until(kind)
        await asyncio.sleep(0.1)
    finally:
        stop.set()
        await asyncio.wait_for(service, timeout=5)

    assert "Buzzer: power_failed" in caplog.text
    relays = [(r.getMessage()) for r in caplog.records if r.getMessage().startswith("Relay light")]
    assert "Relay light on (switch)" in relays  # the switch opened: light on


async def test_probes_current_sensor_and_scale_on_the_pi(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Steps 2.8 and 2.9 with the real drivers, converters and GPIOs replaced by fakes."""
    from reifeos.config import HardwareSettings
    from reifeos.db import calibrations
    from reifeos.hardware import factory, gpio
    from reifeos.hardware.gpio import GpioBuzzer, GpioInputs, GpioRelayBoard
    from reifeos.hardware.hx711 import Hx711Scale, ScaleCalibration
    from reifeos.hardware.mcp3204 import PROBE_TYPES, Mcp3204, probe_calibration
    from test_hardware_factory import Lines
    from test_hardware_hx711 import reifeos_hx711
    from test_hardware_mcp3204 import FakeConverter

    monkeypatch.setattr(gpio, "open_gpio_relays", lambda **_: GpioRelayBoard(Lines()))
    monkeypatch.setattr(gpio, "open_gpio_inputs", lambda chip=None: GpioInputs(Lines()))
    monkeypatch.setattr(gpio, "open_gpio_buzzer", lambda chip=None: GpioBuzzer(Lines()))
    wave = itertools.cycle([2048 + 600, 2048 - 600])  # alternating current, 600 counts
    raws: dict[int, Callable[[], int]] = {0: lambda: 2000, 1: lambda: 2000, 3: lambda: next(wave)}
    buses: list[int] = []

    def open_mcp3204(bus: int) -> Mcp3204:
        buses.append(bus)
        return Mcp3204(FakeConverter(lambda channel: raws[channel]()))

    monkeypatch.setattr(factory, "open_mcp3204", open_mcp3204)

    def open_scale(number: int, calibration: ScaleCalibration) -> Hx711Scale:
        return Hx711Scale(reifeos_hx711([76_567 + 2050] * 10_000), "Waage 1", calibration)

    monkeypatch.setattr(factory, "open_scale", open_scale)  # step 2.9, 10 g at 205 per gram
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        fantast = probe_calibration(1, PROBE_TYPES[1])
        await db.write(lambda conn: calibrations.save(conn, "meat_probe_1", fantast))
        scale: dict[str, JsonValue] = {"referenceunit": 205.0, "offset": 76_567 / 205.0}
        await db.write(lambda conn: calibrations.save(conn, "scale_1", scale))
    settings = Settings(
        data_dir=tmp_path,
        hardware=HardwareSettings.model_validate(
            {
                "backend": "raspberry_pi",
                "i2c_bus": 98,
                "meat_probes": 2,
                "current_sensor": True,
                "scales": 1,
            }
        ),
        core=CoreSettings(measure_interval_s=0.02, store_interval_s=0.05, sensor_timeout_s=1.0),
    )
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings, stop))
    db_path = tmp_path / "reifeos.sqlite3"

    def stored() -> list[history.Measurement]:
        conn = connect(db_path, read_only=True)
        try:
            return history.measurements(conn, 0, 2**40)
        finally:
            conn.close()

    async with asyncio.timeout(10):
        while not stored():  # noqa: ASYNC110 - waiting for the service under test
            await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(service, timeout=5)
    first = stored()[0]
    assert first.meat_1 == pytest.approx(27.5, abs=0.01)  # Fantast at 2000 of 4095
    assert first.meat_2 is None  # no type for probe 2
    assert first.compressor_current == pytest.approx(600 * 3.3 / 4095 / 82.9 / 3 * 1000, 0.01)
    assert buses == [1]  # Pi-Ager's SPI bus 1
    assert first.weight_1 == pytest.approx(10.0)
    assert "Fühler 2 hat keinen Typ" in caplog.text


class BluetoothInRange:
    """A scan that receives one MiThermometer packet when it starts (17.81 °C, 59.94 %)."""

    def __init__(self) -> None:
        self.starts = 0
        self.stops = 0

    def factory(self, callback: AdvertisementCallback) -> "BluetoothInRange.Scan":
        return BluetoothInRange.Scan(self, callback)

    class Scan:
        def __init__(self, bluetooth: "BluetoothInRange", callback: AdvertisementCallback) -> None:
            self.bluetooth = bluetooth
            self.callback = callback

        async def start(self) -> None:
            self.bluetooth.starts += 1
            data = bytes(6) + (1781).to_bytes(2, "little") + (5994).to_bytes(2, "little")
            data += (2448).to_bytes(2, "little") + bytes((35, 1, 5))
            self.callback(Advertisement("A4:C1:38:80:0B:F3", {SERVICE_DATA_UUID: data}, -70))

        async def stop(self) -> None:
            self.bluetooth.stops += 1


async def test_the_service_scans_for_the_mithermometer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fertig, wenn (2.11), in the simulator: the values arrive in the service."""
    bluetooth = BluetoothInRange()
    thermometers: list[MiThermometer] = []

    def thermometer(address: str) -> MiThermometer:
        thermometers.append(MiThermometer(address, scanner_factory=bluetooth.factory))
        return thermometers[-1]

    monkeypatch.setattr(factory, "MiThermometer", thermometer)
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        times = MiThermometerSettings(warn_after_min=30)
        await db.write(lambda conn: control_settings.save_model(conn, "mithermometer", times))
    settings_ = Settings(
        data_dir=tmp_path,
        core=CoreSettings(measure_interval_s=0.05, store_interval_s=0.1),
        hardware=HardwareSettings(
            external_sensor=True,
            external_sensor_type="mithermometer",
            mithermometer="ATC_800BF3",
        ),
        simulator=SimulatorSettings(real_mithermometer=True),
    )
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.5, stop.set)
    await run(settings_, stop)
    assert (bluetooth.starts, bluetooth.stops) == (1, 1)  # stopped with the service
    assert [t.warn_after_s for t in thermometers] == [1800]  # the stored setting
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        stored = await db.read(lambda c: history.measurements(c, 0, 2**40))
        events = await db.read(lambda c: history.events(c, limit=1000))
    # the very first measurement may come before the scan's first packet
    assert [(m.temperature_ext, m.humidity_ext) for m in stored][-1] == (17.81, 59.94)
    assert not [e for e in events if e.kind in {"sensor_failed", "task_crashed"}]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


async def test_the_service_records_a_timelapse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(timelapse, "MIN_FREE_BYTES", 0)
    settings = Settings(data_dir=tmp_path, hardware=HardwareSettings(camera=True))
    async with Database(settings.database_path) as db:
        await db.write(lambda conn: timelapses.start(conn, "Coppa"))
    stop = asyncio.Event()
    task = asyncio.create_task(run(settings, stop))
    conn = connect(settings.database_path, read_only=True)
    try:
        async with asyncio.timeout(20):
            while True:
                if timelapses.pictures(conn, 1):
                    break
                await asyncio.sleep(0.05)
    finally:
        conn.close()
    stop.set()
    await task
    assert (settings.timelapse_dir / "1" / "000001.jpg").is_file()
    async with Database(settings.database_path) as db:
        recording = await db.read(timelapses.recording)
        changes = await db.read(lambda conn: history.relay_changes(conn, 0, 2**40))
    assert recording is not None and recording.pictures == 1
    assert [(c.relay, c.state) for c in changes] == [("light", True), ("light", False)]


async def test_the_service_serves_the_api(
    tmp_path: Path,
    notify_socket: socket.socket,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import httpx

    port = free_port()
    monkeypatch.setenv("REIFEOS_API__PORT", str(port))
    stop = asyncio.Event()
    service = asyncio.create_task(run(Settings(data_dir=tmp_path), stop))
    assert (await receive(notify_socket)).startswith("READY=1")
    assert "No password is set yet" in caplog.text
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
        async with asyncio.timeout(5):
            while True:
                try:
                    response = await client.get("/api/auth")
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.05)
        assert response.json()["password_set"] is False
        assert (await client.get("/api/system")).status_code == 401
        setup = await client.post("/api/auth/setup", json={"password": "Schinken123"})
        assert setup.status_code == 204
        system = (await client.get("/api/system")).json()
        assert system["hardware"] == "simulator"
    stop.set()
    await asyncio.wait_for(service, timeout=10)
    conn = connect(tmp_path / "reifeos.sqlite3", read_only=True)
    try:
        kinds = [event.kind for event in history.events(conn)]
    finally:
        conn.close()
    assert "password_set" in kinds


async def test_the_api_can_be_switched_off(
    tmp_path: Path, notify_socket: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    port = free_port()
    monkeypatch.setenv("REIFEOS_API__PORT", str(port))
    monkeypatch.setenv("REIFEOS_API__ENABLED", "false")
    stop = asyncio.Event()
    service = asyncio.create_task(run(Settings(data_dir=tmp_path), stop))
    assert (await receive(notify_socket)).startswith("READY=1")
    await asyncio.sleep(0.2)
    with pytest.raises(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
        pass
    stop.set()
    await asyncio.wait_for(service, timeout=10)


async def test_the_service_sends_to_the_broker_from_its_access_data(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    broker = FakeBroker()
    await broker.start()
    settings = Settings(data_dir=tmp_path)
    mqtt = MqttChannel(host="127.0.0.1", port=broker.port, topic="schrank")
    CredentialStore(settings.credentials_path).save(Channels(mqtt=mqtt))
    caplog.set_level("INFO", logger="reifeos.service")
    stop = asyncio.Event()
    service = asyncio.create_task(run(settings, stop))
    try:
        await broker.wait_for(lambda: bool(broker.payloads("schrank/status/status_piager")), 10)
        assert broker.payloads("schrank/status/online")[0] == "1"
    finally:
        stop.set()
        await asyncio.wait_for(service, timeout=10)
        await broker.stop()
    assert "Notifications: mqtt" in caplog.text


async def test_unreadable_access_data_do_not_stop_the_service(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    settings.credentials_path.write_text("{kaputt")
    stop = asyncio.Event()
    stop.set()
    await run(settings, stop)
    async with Database(tmp_path / "reifeos.sqlite3") as db:
        events = await db.read(history.events)
    [event] = [e for e in events if e.kind == "credentials_unreadable"]
    assert event.severity == "warning"
    assert "kein gültiges JSON" in event.message
    assert event.message.endswith("keine Benachrichtigungen.")


async def test_the_service_watches_the_network_through_the_helper(
    tmp_path: Path, socket_dir: Path, notify_socket: socket.socket
) -> None:
    """Without network the Pi opens its hotspot (step 5.1); the service asks the helper."""
    (tmp_path / "helper").mkdir()
    with running_helper(socket_dir, tmp_path / "helper") as system:
        asked = threading.Event()
        system.fake.on(*HELPER_STATUS, stdout=HELPER_DEVICES, effect=lambda command: asked.set())
        stop = asyncio.Event()
        service = asyncio.create_task(
            run(Settings(data_dir=tmp_path / "data"), stop, helper=system.client)
        )
        assert (await receive(notify_socket)).startswith("READY=1")
        assert await asyncio.to_thread(asked.wait, 5)
        stop.set()
        await asyncio.wait_for(service, timeout=10)


async def test_the_hotspot_watch_can_be_switched_off(
    tmp_path: Path,
    socket_dir: Path,
    notify_socket: socket.socket,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REIFEOS_NETWORK__AUTO_HOTSPOT", "false")
    (tmp_path / "helper").mkdir()
    with running_helper(socket_dir, tmp_path / "helper") as system:
        stop = asyncio.Event()
        service = asyncio.create_task(
            run(Settings(data_dir=tmp_path / "data"), stop, helper=system.client)
        )
        assert (await receive(notify_socket)).startswith("READY=1")
        await asyncio.sleep(0.5)
        assert not system.fake.ran(*HELPER_STATUS)
        stop.set()
        await asyncio.wait_for(service, timeout=10)
