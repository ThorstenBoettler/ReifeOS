# SPDX-License-Identifier: GPL-3.0-only
"""The display's pages and buttons against Pi-Ager's display thread (cl_nextion).

Pi-Ager's unchanged ``cl_nextion`` (tests/piager_nextion_reference.py) and ReifeOS'
:class:`NextionDisplay` each get a stand-in display connection that records every
instruction. Both see the same cabinet (Pi-Ager through its database, ReifeOS through a
stand-in cabinet), get the same touches at the same (virtual) times and must send the
same instructions and change the light, the start/stop state and the setpoints alike.
"""

import asyncio
import dataclasses
import io
import logging
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from conftest import VirtualTime
from reifeos import display as display_module
from reifeos.display import (
    BUTTONS,
    FIRMWARE_CONNECT_ATTEMPTS,
    FIRMWARE_RESTART_S,
    LIGHT_TIMEOUT_S,
    RECONNECT_S,
    DisplayPages,
    NextionDisplay,
    Page,
    PiSystem,
    number,
)
from reifeos.display_firmware import MARKER_VARIABLE
from reifeos.hardware import DisplayOptions, DisplayValues, Relay
from reifeos.hardware.nextion import (
    CommandFailedError,
    CommandTimeoutError,
    ConnectionFailedError,
    DisplayInfo,
    Event,
    EventHandler,
    EventType,
    Touch,
    UploadFailedError,
    Value,
)
from test_hardware_nextion import load_reference

VERSION = "0.4.2"
PI_MODEL = "Raspberry Pi 4 Model B Rev 1.4"
DISPLAY_TYPE = 3  # Pi-Ager's number for NX3224T028
MODEL = "NX3224T028_011R"

BASE = DisplayValues(
    running=True,
    temperature=12.346,
    humidity=78.25,
    humidity_abs=8.47,
    temperature_setpoint=12.0,
    humidity_setpoint=80.0,
    mode=4,
    external_sensor=True,
    temperature_external=21.5,
    humidity_external=None,
    humidity_abs_external=10.04,
    meat=(11.84, None, 3.05, 20.0),
    weights=(1523.5,),
    relays={Relay.COOLING: True, Relay.CIRCULATION_FAN: True, Relay.UV: True},
)


class Recorder:
    """Records what the pages send, like the display would get it."""

    def __init__(self, answers: dict[str, Value], log: list[tuple[Any, ...]]) -> None:
        self.answers = answers
        self.log = log
        self.info: DisplayInfo | None = DisplayInfo(9600, model=MODEL)
        self.on_event: EventHandler | None = None
        self.fail_connect = 0
        self.connect_error: Exception = ConnectionFailedError("No baud rate suited")
        self.theme = "steak"
        """What Pi-Ager's firmware says where ReifeOS' own has its marker."""
        self.connected = asyncio.Event()

    async def connect(self) -> DisplayInfo:
        if self.fail_connect:
            self.fail_connect -= 1
            raise self.connect_error
        assert self.info is not None
        self.connected.set()
        return self.info

    async def command(self, command: str) -> Value | bool | None:
        self.log.append(("command", command))
        return True

    async def change_baudrate(self, baudrate: int) -> None:
        raise AssertionError("Pi-Ager's pages keep the speed")

    async def get(self, key: str) -> Value | bool | None:
        if key == MARKER_VARIABLE:
            return self.theme  # only ReifeOS asks for it
        self.log.append(("get", key))
        return self.answers.get(key, 0)

    async def set(self, key: str, value: Value) -> Value | bool | None:
        self.log.append(("set", key, value))
        return True

    def shutdown(self) -> None:
        self.log.append(("shutdown",))

    async def upload_firmware(
        self,
        file: BinaryIO,
        size: int,
        upload_baud: int = 115200,
        progress: Callable[[int], None] | None = None,
    ) -> None:
        data = file.read()
        self.log.append(("upload", len(data), size))
        if progress is not None:
            progress(len(data))


@dataclass
class World:
    """What both sides see: the cabinet, the display's answers, WLAN and IP address."""

    values: DisplayValues = BASE
    program: bool = False
    answers: dict[str, Value] = field(default_factory=dict)
    ssid: str = "Keller"
    ip: str = "192.168.1.20"


class FakeCabinet:
    def __init__(self, world: World, effects: list[tuple[Any, ...]]) -> None:
        self.world = world
        self.effects = effects

    def display_values(self) -> DisplayValues:
        return self.world.values

    async def set_light(self, on: bool) -> None:
        self.effects.append(("light", on))

    async def set_running(self, running: bool) -> None:
        self.effects.append(("running", running))
        self.world.values = dataclasses.replace(self.world.values, running=running)
        if not running:
            self.world.program = False

    async def program_running(self) -> bool:
        return self.world.program

    async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
        self.effects.append(("save", temperature, humidity, mode))
        self.world.values = dataclasses.replace(
            self.world.values,
            temperature_setpoint=temperature,
            humidity_setpoint=humidity,
            mode=mode,
        )
        return True

    async def display_options(self) -> DisplayOptions:
        raise AssertionError("only ReifeOS' own pages have options")

    async def save_display_options(self, options: DisplayOptions) -> None:
        raise AssertionError("only ReifeOS' own pages have options")


class FakeSystem:
    def __init__(self, world: World) -> None:
        self.world = world

    def pi_model(self) -> str:
        return PI_MODEL

    async def network(self) -> tuple[str, str]:
        return self.world.ssid, self.world.ip


def piager_tables(world: World) -> dict[str, dict[str, Any]]:
    v = world.values
    meat = (*v.meat, None, None, None, None)
    weights = (*v.weights, None, None)
    relay_keys = {
        "status_circulating_air_key": Relay.CIRCULATION_FAN,
        "status_cooling_compressor_key": Relay.COOLING,
        "status_exhaust_air_key": Relay.EXHAUST_FAN,
        "status_heater_key": Relay.HEATING,
        "status_light_key": Relay.LIGHT,
        "status_uv_key": Relay.UV,
        "status_humidifier_key": Relay.HUMIDIFIER,
        "status_dehumidifier_key": Relay.DEHUMIDIFIER,
    }
    current: dict[str, Any] = {
        "status_pi_ager_key": int(v.running),
        "status_agingtable_key": int(world.program),
        "temperature_avg_key": v.temperature,
        "humidity_avg_key": v.humidity,
        "humidity_abs_avg_key": v.humidity_abs,
        "status_scale1_key": int(len(v.weights) >= 1),
        "status_scale2_key": int(len(v.weights) >= 2),
        "scale1_key": weights[0],
        "scale2_key": weights[1],
        "second_sensor_temperature_key": v.temperature_external,
        "second_sensor_humidity_key": v.humidity_external,
        "second_sensor_dewpoint_key": None,
        "second_sensor_humidity_abs_key": v.humidity_abs_external,
    }
    for i in range(4):
        current[f"temperature_meat{i + 1}_key"] = meat[i]
    for key, relay in relay_keys.items():
        current[key] = int(bool(v.relays.get(relay)))
    config = {
        "setpoint_temperature_key": v.temperature_setpoint,
        "setpoint_humidity_key": v.humidity_setpoint,
        "modus_key": v.mode,
        "sensorsecondtype_key": 5 if v.external_sensor else 0,
        "tft_display_type_key": DISPLAY_TYPE,
    }
    return {
        "current_values_table": current,
        "config_settings_table": config,
        "system_table": {"pi_ager_version_key": VERSION},
    }


type Step = tuple[Any, ...]
"""``("at", seconds)``, ``("touch", page, button)``, ``("wake",)``, ``("change", fn)``."""
TOUCH_GAP_S = 0.001
"""Between two touches: Pi-Ager only handles the latest touch that is waiting."""


@dataclass
class Run:
    log: list[tuple[Any, ...]]
    effects: list[tuple[Any, ...]]
    tail: list[tuple[Any, ...]] = field(default_factory=list)
    """What came after the end of the steps (offline page, shutdown)."""
    theme: str = "fridge"


def _piager_effects(ref: Any) -> list[tuple[Any, ...]]:
    effects: list[tuple[Any, ...]] = []
    save: list[Any] = []
    for table, key, value in ref.writes:
        if table == "current_values_table" and key == "status_pi_ager_key":
            effects.append(("running", bool(value)))
        elif table == "config_settings_table":
            save.append(value)
            if len(save) == 3:
                effects.append(("save", *save))
                save = []
    return effects


async def run_piager(world: World, steps: list[Step], end: float) -> Run:
    ref = load_reference()
    log: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)
    ref.Nextion = lambda url, baudrate, handler, loop: _with_handler(client, handler)
    ref.tables = piager_tables(world)
    write = ref.pi_ager_database.update_value_in_table

    def update_value_in_table(table: str, key: str, value: Any) -> None:
        """Pi-Ager's write, also in the world, so a later change starts from it."""
        write(table, key, value)
        fields = {
            "status_pi_ager_key": "running",
            "setpoint_temperature_key": "temperature_setpoint",
            "setpoint_humidity_key": "humidity_setpoint",
            "modus_key": "mode",
        }
        if key in fields:
            new = bool(value) if key == "status_pi_ager_key" else value
            changes: dict[str, Any] = {fields[key]: new}
            world.values = dataclasses.replace(world.values, **changes)
        elif key == "status_agingtable_key":
            world.program = bool(value)

    ref.pi_ager_database.update_value_in_table = update_value_in_table
    thread = ref.cl_nextion()
    thread.loop = asyncio.get_running_loop()
    thread.get_pi_model = lambda: PI_MODEL
    thread.get_wifi_ssid = lambda: world.ssid
    thread.get_ip_address = lambda: world.ip
    task = asyncio.create_task(thread.run_client())
    await asyncio.sleep(0)
    start = asyncio.get_running_loop().time()
    for step in steps:
        match step:
            case ("at", seconds):
                await asyncio.sleep(start + seconds - asyncio.get_running_loop().time())
            case ("touch", page, button):
                thread.nextion_event_handler(
                    ref.EventType.TOUCH, ref.TouchDataPayload(page, button, 1)
                )
                await asyncio.sleep(TOUCH_GAP_S)
            case ("wake",):
                thread.nextion_event_handler(ref.EventType.AUTO_WAKE, None)
                await asyncio.sleep(TOUCH_GAP_S)
            case ("change", change):
                change(world)
                tables = piager_tables(world)
                for name in ("current_values_table", "config_settings_table"):
                    ref.tables[name].update(tables[name])
    await asyncio.sleep(start + end - asyncio.get_running_loop().time())
    effects = _merge_light(ref, _piager_effects(ref))
    count = len(log)
    theme = thread.current_theme
    # what main.py does when Pi-Ager stops: offline page, then the loop ends
    thread.current_page_id = 5 if theme == "fridge" else 13
    await asyncio.sleep(3)
    thread.stop_event.set()
    await asyncio.sleep(3)
    for running in (thread.waiter_task, thread.wakeup_task, task):
        running.cancel()
    await asyncio.gather(thread.waiter_task, thread.wakeup_task, task, return_exceptions=True)
    return Run(log[:count], effects, log[count:], theme)


def _with_handler(client: Recorder, handler: Callable[..., None]) -> Recorder:
    client.on_event = handler
    return client


def _merge_light(ref: Any, effects: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    """Light changes in the order they happened, among the other effects."""
    # Pi-Ager records light changes and database writes separately; ReifeOS records them
    # in one list. Both are compared per kind, which is all the order that matters.
    lights = [("light", value == ref.pi_ager_names.relay_on) for value in ref.light_requests]
    return [*lights, *effects]


async def run_reifeos(world: World, steps: list[Step], end: float) -> Run:
    log: list[tuple[Any, ...]] = []
    effects: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)

    def factory(on_event: EventHandler) -> Recorder:
        client.on_event = on_event
        return client

    display = NextionDisplay(version=VERSION, system=FakeSystem(world), connection_factory=factory)
    task = asyncio.create_task(display.run(FakeCabinet(world, effects)))
    await asyncio.sleep(0)
    start = asyncio.get_running_loop().time()
    for step in steps:
        match step:
            case ("at", seconds):
                await asyncio.sleep(start + seconds - asyncio.get_running_loop().time())
            case ("touch", page, button):
                assert client.on_event is not None
                client.on_event(Event(EventType.TOUCH, Touch(page, button, 1)))
                await asyncio.sleep(TOUCH_GAP_S)
            case ("wake",):
                assert client.on_event is not None
                client.on_event(Event(EventType.AUTO_WAKE))
                await asyncio.sleep(TOUCH_GAP_S)
            case ("change", change):
                change(world)
    await asyncio.sleep(start + end - asyncio.get_running_loop().time())
    count = len(log)
    assert isinstance(display.pages, DisplayPages)
    theme = display.pages.theme
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    lights = [e for e in effects if e[0] == "light"]
    others = [e for e in effects if e[0] != "light"]
    return Run(log[:count], [*lights, *others], log[count:], theme)


def compare(
    virtual_time: VirtualTime, make_world: Callable[[], World], steps: list[Step], end: float
) -> Run:
    piager = virtual_time.run(run_piager(make_world(), steps, end))
    ours = virtual_time.run(run_reifeos(make_world(), steps, end))
    assert ours.log == piager.log
    assert ours.effects == piager.effects
    assert ours.theme == piager.theme
    offline = [("set", "sleep", 0), ("command", f"page {5 if ours.theme == 'fridge' else 13}")]
    assert ours.tail == [*offline, ("set", "thsp", 0), ("shutdown",)]
    assert piager.tail[:3] == ours.tail[:3]
    return ours


# --- start and values ---------------------------------------------------------------------


def test_start_and_main_page(virtual_time: VirtualTime) -> None:
    run = compare(virtual_time, World, [], end=7)
    assert run.log[:9] == [
        ("get", "sleep"),
        ("set", "values.displ_version.txt", "NX3224T028"),
        ("set", "values.sw_version.txt", VERSION),
        ("set", "values.pi_model.txt", PI_MODEL),
        ("set", "values.status_light.val", 0),
        ("set", "sleep", 0),
        ("command", "page 1"),
        ("set", "thsp", 60),
        ("set", "txt_temp_set.txt", "12.0"),
    ]
    assert run.log[9:16] == [
        ("set", "txt_humid_set.txt", "80.0"),
        ("set", "txt_temp.txt", "12.3"),
        ("set", "txt_humid.txt", "78.2"),
        ("set", "txt_humabs.txt", "8.5"),
        ("set", "btn_wifi.pic", 44),
        ("set", "btn_wifi.pic2", 44),
        ("set", "txt_temp_set.txt", "12.0"),
    ]
    assert len(run.log) == 8 + 3 * 7  # refreshed at 0, 3 and 6 s


def _stop(world: World) -> None:
    world.values = dataclasses.replace(world.values, running=False)


def _network(ssid: str, ip: str) -> Callable[[World], None]:
    def change(world: World) -> None:
        world.ssid, world.ip = ssid, ip

    return change


def test_stopped_and_wlan_symbols(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [
        ("at", 1),
        ("change", _stop),
        ("change", _network("", "")),
        ("at", 4),
        ("change", _network("", "10.42.0.1")),
        ("at", 7),
        ("change", _network("Keller", "")),
    ]
    run = compare(virtual_time, World, steps, end=11)
    assert ("set", "txt_temp.txt", "--.-") in run.log
    pictures = [c[2] for c in run.log if c[:2] == ("set", "btn_wifi.pic")]
    assert pictures == [44, 55, 54]  # nothing at all with a WLAN name but no address


def test_every_page_shows_its_values(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [
        ("at", 1),
        ("touch", 1, 7),  # menu
        ("touch", 2, 2),  # states
        ("at", 4),
        ("touch", 3, 10),  # menu
        ("touch", 2, 3),  # values
        ("at", 7),
        ("touch", 4, 2),
        ("touch", 2, 5),  # info
        ("at", 10),
        ("touch", 6, 2),
        ("touch", 2, 8),  # control
        ("at", 13),
        ("touch", 17, 3),
        ("touch", 2, 7),  # steak
        ("touch", 10, 1),  # main_steak
        ("at", 16),
        ("touch", 9, 7),
        ("touch", 10, 2),  # values_steak
        ("at", 19),
        ("touch", 12, 1),
        ("touch", 10, 4),  # info_steak
        ("at", 22),
        ("touch", 14, 1),
        ("touch", 10, 7),  # control_steak
        ("at", 25),
        ("change", _stop),
    ]
    run = compare(virtual_time, World, steps, end=29.5)
    assert ("set", "led_compressor.pic", 47) in run.log
    assert ("set", "led_heater.pic", 10) in run.log
    assert ("set", "txt_temp_meat2.txt", "--.-") in run.log
    assert ("set", "txt_humid_ext.txt", "--.-") in run.log
    assert ("set", "txt_scale1.txt", "1524") in run.log
    assert ("set", "txt_scale2.txt", "--.-") in run.log
    assert ("set", "txt_wifi_conn.txt", "Keller") in run.log
    assert ("set", "n_mod.val", 4) in run.log
    assert ("set", "btn_piager.val", 0) in run.log


# --- buttons ------------------------------------------------------------------------------


def test_light_button_and_its_ten_minutes(virtual_time: VirtualTime) -> None:
    steps: list[Step] = [
        ("at", 1),
        ("touch", 1, 8),  # on
        ("at", 4),
        ("touch", 1, 8),  # off
        ("at", 7),
        ("touch", 1, 8),  # on again
        ("at", 100),
        ("wake",),
        ("at", 700),  # ten minutes are over
        ("wake",),
    ]
    run = compare(virtual_time, World, steps, end=703)
    assert run.effects == [("light", True), ("light", False), ("light", True), ("light", False)]
    assert ("set", "btn_light.pic", 13) in run.log


def _key(name: str) -> str:
    """``n_temp_soll.val`` from ``n_temp_soll_val``."""
    head, _, tail = name.rpartition("_")
    return f"{head}.{tail}"


def _program(world: World) -> None:
    world.program = True


def _answers(**answers: Value) -> Callable[[World], None]:
    def change(world: World) -> None:
        world.answers.update({_key(name): v for name, v in answers.items()})

    return change


def test_control_page_saves_limits_and_starts_and_stops(virtual_time: VirtualTime) -> None:
    def world() -> World:
        answers = {"n_temp_soll.val": 14, "n_hum_soll.val": 75, "n_mod.val": 2, "btn_piager.val": 0}
        return World(answers=dict(answers))

    steps: list[Step] = [
        ("at", 1),
        ("touch", 1, 7),
        ("touch", 2, 8),  # control page
        ("touch", 17, 8),  # save 14 °C, 75 %, mode 2
        ("at", 4),
        ("change", _answers(n_temp_soll_val=-20, n_hum_soll_val=-3, n_mod_val=7)),
        ("touch", 17, 8),  # limited to -11, 0 and 4
        ("at", 7),
        ("change", _answers(n_temp_soll_val=90, n_mod_val=-2)),
        ("touch", 17, 8),  # limited to 70 and 0
        ("at", 10),
        ("change", _program),
        ("touch", 17, 8),  # an aging program runs: nothing saved
        ("at", 13),
        ("touch", 17, 5),  # stop (the button shows 0)
        ("at", 16),
        ("change", _answers(btn_piager_val=1)),
        ("touch", 17, 5),  # start
        ("at", 19),
    ]
    run = compare(virtual_time, world, steps, end=20.5)
    assert run.effects == [
        ("save", 14, 75, 2),
        ("save", -11, 0, 4),
        ("save", 70, 0, 0),
        ("running", False),
        ("running", True),
    ]


@pytest.mark.parametrize("seed", range(25))
def test_random_touches_like_piager(virtual_time: VirtualTime, seed: int) -> None:
    rng = random.Random(seed)
    keys = [*BUTTONS, (0, 3), (8, 1), (7, 3), (16, 2), (5, 1), (13, 4), (11, 1)]
    steps: list[Step] = []
    t = 0.5
    for _ in range(60):
        t += rng.choice([0.25, 0.5, 1.0, 2.0, 4.0])
        if abs(t - 3 * round(t / 3)) < 0.05:
            t += 0.1  # not at the same moment as a refresh
        steps.append(("at", t))
        roll = rng.random()
        if roll < 0.75:
            steps.append(("touch", *rng.choice(keys)))
        elif roll < 0.8:
            steps.append(("wake",))
        elif roll < 0.9:
            steps.append(("change", _random_values(rng)))
        else:
            steps.append(("change", _random_answers(rng)))
    world = _random_world(seed)
    compare(virtual_time, world, steps, end=t + 4.05)


def _random_world(seed: int) -> Callable[[], World]:
    def make() -> World:
        rng = random.Random(seed * 7 + 1)
        return World(
            values=_values(rng),
            answers={
                "n_temp_soll.val": rng.randint(-20, 80),
                "n_hum_soll.val": rng.randint(-5, 95),
                "n_mod.val": rng.randint(-1, 5),
                "btn_piager.val": rng.randint(0, 1),
            },
        )

    return make


def _values(rng: random.Random) -> DisplayValues:
    def maybe(value: float) -> float | None:
        return None if rng.random() < 0.2 else value

    scales = rng.randint(0, 2)
    return DisplayValues(
        running=rng.random() < 0.7,
        temperature=round(rng.uniform(-5, 30), 2),
        humidity=round(rng.uniform(30, 99), 2),
        humidity_abs=round(rng.uniform(2, 20), 2),
        temperature_setpoint=float(rng.randint(-11, 70)),
        humidity_setpoint=round(rng.uniform(0, 95), 1),
        mode=rng.randint(0, 4),
        external_sensor=rng.random() < 0.5,
        temperature_external=maybe(round(rng.uniform(0, 30), 2)),
        humidity_external=maybe(round(rng.uniform(20, 90), 2)),
        humidity_abs_external=maybe(round(rng.uniform(2, 20), 2)),
        meat=tuple(maybe(round(rng.uniform(-20, 90), 2)) for _ in range(rng.randint(0, 4))),
        weights=tuple(round(rng.uniform(0, 5000), 1) for _ in range(scales)),
        relays={relay: rng.random() < 0.5 for relay in Relay},
    )


def _random_values(rng: random.Random) -> Callable[[World], None]:
    values = _values(rng)
    program = rng.random() < 0.3

    def change(world: World) -> None:
        world.values = values
        world.program = program

    return change


def _random_answers(rng: random.Random) -> Callable[[World], None]:
    answers: dict[str, Value] = {
        "n_temp_soll.val": rng.randint(-20, 80),
        "n_hum_soll.val": rng.randint(-5, 95),
        "n_mod.val": rng.randint(-1, 5),
        "btn_piager.val": rng.randint(0, 1),
    }

    def change(world: World) -> None:
        world.answers.update(answers)

    return change


# --- different from Pi-Ager on purpose ----------------------------------------------------


def _ours(virtual_time: VirtualTime, world: World, steps: list[Step], end: float) -> Run:
    return virtual_time.run(run_reifeos(world, steps, end))


def test_missing_values_show_dashes(virtual_time: VirtualTime) -> None:
    world = World(
        values=DisplayValues(running=True, weights=(None, 120.4)),
        answers={"n_temp_soll.val": 10, "n_hum_soll.val": 70, "n_mod.val": 1},
    )
    steps: list[Step] = [("at", 1), ("touch", 1, 7), ("touch", 2, 3), ("at", 4), ("touch", 4, 2)]
    steps += [("touch", 2, 8), ("touch", 17, 8)]
    run = _ours(virtual_time, world, steps, end=5)
    assert ("set", "txt_temp.txt", "--.-") in run.log
    assert ("set", "txt_temp_set.txt", "--.-") in run.log
    assert ("set", "txt_scale1.txt", "--.-") in run.log
    assert ("set", "txt_scale2.txt", "120") in run.log
    assert not any(c[1].startswith("n_") for c in run.log if c[0] == "set")
    assert run.effects == [("save", 10, 70, 1)]


def test_humidity_setpoint_at_most_95(virtual_time: VirtualTime) -> None:
    world = World(answers={"n_temp_soll.val": 10, "n_hum_soll.val": 98, "n_mod.val": 1})
    steps: list[Step] = [("at", 1), ("touch", 1, 7), ("touch", 2, 8), ("touch", 17, 8)]
    run = _ours(virtual_time, world, steps, end=2)
    assert ("set", "n_hum_soll.val", 95) in run.log
    assert run.effects == [("save", 10, 95, 1)]


def test_setpoints_that_are_no_numbers_are_not_saved(virtual_time: VirtualTime) -> None:
    world = World(answers={"n_temp_soll.val": "zehn", "n_hum_soll.val": 70, "n_mod.val": 1})
    steps: list[Step] = [("at", 1), ("touch", 2, 8), ("touch", 17, 8)]
    run = _ours(virtual_time, world, steps, end=2)
    assert run.effects == []


def test_refused_setpoints_show_the_stored_ones(virtual_time: VirtualTime) -> None:
    class Refusing(FakeCabinet):
        async def save_setpoints(self, temperature: float, humidity: float, mode: int) -> bool:
            return False

    world = World(answers={"n_temp_soll.val": 10, "n_hum_soll.val": 70, "n_mod.val": 1})
    log: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)

    async def run() -> None:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        task = asyncio.create_task(display.run(Refusing(world, [])))
        await asyncio.sleep(1)
        assert isinstance(display.pages, DisplayPages)
        display.pages.page = Page.CONTROL_FRIDGE
        await display.pages.touched(Touch(17, 8, 1))
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(run())
    assert log[-7:-4] == [
        ("set", "n_temp_soll.val", 12),
        ("set", "n_hum_soll.val", 80),
        ("set", "n_mod.val", 4),
    ]


def test_no_display_at_the_start_is_tried_again_every_minute(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "reifeos.display")
    world = World()
    log: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)
    client.fail_connect = 2

    async def run() -> float:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await client.connected.wait()
        found = asyncio.get_running_loop().time()
        await asyncio.sleep(1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return found

    assert virtual_time.run(run()) == pytest.approx(2 * RECONNECT_S, abs=1)
    assert caplog.text.count("No display on /dev/serial0") == 1
    assert "Display found on /dev/serial0" in caplog.text
    assert log.count(("shutdown",)) == 3  # the port is let go after each failed try


def test_a_display_that_answers_strangely_while_connecting_is_tried_again(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    """On the cabinet such an answer ended the task and kept the port: "busy" for good."""
    caplog.set_level(logging.INFO, "reifeos.display")
    world = World()
    log: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)
    client.fail_connect = 1
    client.connect_error = CommandFailedError("bkcmd=3", 0x1A)

    async def run() -> None:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await client.connected.wait()
        await asyncio.sleep(1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(run())
    assert "Variable name invalid" in caplog.text
    assert "Display found on /dev/serial0" in caplog.text
    assert log.count(("shutdown",)) == 2  # after the failed try and at the end


def test_a_display_that_stops_answering_is_reported_once(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "reifeos.display")
    world = World()
    log: list[tuple[Any, ...]] = []

    class Silent(Recorder):
        silent = False

        async def set(self, key: str, value: Value) -> Value | bool | None:
            if self.silent:
                raise CommandTimeoutError("no answer")
            return await super().set(key, value)

        async def command(self, command: str) -> Value | bool | None:
            if self.silent:
                raise CommandTimeoutError("no answer")
            return await super().command(command)

    client = Silent(world.answers, log)

    async def run() -> None:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await asyncio.sleep(1)
        client.silent = True
        await asyncio.sleep(10)
        client.silent = False
        await asyncio.sleep(4)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(run())
    assert caplog.text.count("Display does not answer") == 1
    assert caplog.text.count("Display answers again") == 1


def test_a_failing_button_does_not_stop_the_others(
    virtual_time: VirtualTime, caplog: pytest.LogCaptureFixture
) -> None:
    world = World()
    log: list[tuple[Any, ...]] = []

    class Failing(Recorder):
        async def command(self, command: str) -> Value | bool | None:
            if command == "page 2":
                raise CommandTimeoutError("no answer")
            return await super().command(command)

    client = Failing(world.answers, log)

    def factory(on_event: EventHandler) -> Recorder:
        client.on_event = on_event
        return client

    async def run() -> None:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=factory
        )
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await asyncio.sleep(1)
        assert client.on_event is not None
        client.on_event(Event(EventType.TOUCH, Touch(1, 7, 1)))  # menu fails
        client.on_event(Event(EventType.TOUCH, Touch(1, 9, 1)))  # info works
        client.on_event(Event(EventType.STARTUP))
        await asyncio.sleep(1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    virtual_time.run(run())
    assert "not handled" in caplog.text
    assert ("command", "page 6") in log


def test_number_format() -> None:
    assert number(None) == "--.-"
    assert number(12.35) == "12.3"  # like Pi-Ager's "%.1f"
    assert number(1523.5, 0) == "1524"
    assert number(12) == "12.0"


# --- Raspberry Pi model and network -------------------------------------------------------


def test_pi_model_without_trailing_zero(tmp_path: Path) -> None:
    model = tmp_path / "model"
    model.write_bytes(b"Raspberry Pi Zero 2 W Rev 1.0\x00")
    assert PiSystem(model).pi_model() == "Raspberry Pi Zero 2 W Rev 1.0"
    assert PiSystem(tmp_path / "missing").pi_model() == "unknown"


async def test_network_from_iwgetid_and_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    outputs: dict[tuple[str, ...], str] = {
        ("iwgetid", "-r"): "Keller\n",
        ("hostname", "-I"): "192.168.1.20 fd00::1 \n",
    }

    async def output(*command: str) -> str:
        calls.append(command)
        return outputs.get(command, "").strip()

    monkeypatch.setattr(display_module, "_output", output)
    system = PiSystem()
    assert await system.network() == ("Keller", "192.168.1.20")
    assert await system.network() == ("Keller", "192.168.1.20")
    assert len(calls) == 2  # asked again only after 15 s


async def test_without_iwgetid_the_wlan_name_comes_from_iw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outputs = {
        ("iw", "dev", "wlan0", "link"): (
            "Connected to 3c:a6:2f:11:22:33 (on wlan0)\n\tSSID: Keller 2: Gewölbe\n\tfreq: 2412\n"
        ),
        ("hostname", "-I"): "192.168.1.20\n",
    }

    async def output(*command: str) -> str:
        return outputs.get(command, "").strip()

    monkeypatch.setattr(display_module, "_output", output)
    assert await PiSystem().network() == ("Keller 2: Gewölbe", "192.168.1.20")
    outputs[("iw", "dev", "wlan0", "link")] = "Not connected."
    assert await PiSystem().network() == ("", "192.168.1.20")


def test_the_unit_lets_the_service_ask_for_the_address() -> None:
    """Without netlink ``hostname -I`` fails, and the display says "Kein Netzwerk"
    (cabinet, 23.12.2026)."""
    unit = Path(__file__).parents[1] / "deploy" / "reifeos.service"
    families = re.search(r"^RestrictAddressFamilies=(.*)$", unit.read_text("utf-8"), re.MULTILINE)
    assert families is not None
    assert "AF_NETLINK" in families[1].split()


async def test_command_output() -> None:
    assert await display_module._output("echo", "Keller") == "Keller"
    assert await display_module._output("false") == ""
    assert await display_module._output("reifeos-command-that-does-not-exist") == ""


async def test_hanging_command_counts_as_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(display_module, "COMMAND_TIMEOUT_S", 0.05)
    assert await display_module._output("sleep", "5") == ""


def test_light_timeout_is_ten_minutes() -> None:
    assert LIGHT_TIMEOUT_S == 600


def test_firmware_pauses_the_pages_and_starts_them_again(virtual_time: VirtualTime) -> None:
    """Step 3.5: no page instruction while the firmware goes over, the main page after it."""
    world = World()
    log: list[tuple[Any, ...]] = []
    client = Recorder(world.answers, log)
    progress: list[int] = []

    async def run() -> None:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        with pytest.raises(ConnectionFailedError, match="kein Display"):
            await display.upload_firmware(io.BytesIO(b"x"), 1, progress.append)
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await asyncio.sleep(1)
        assert display.connected
        assert display.info is not None and display.info.model == MODEL
        client.connected.clear()
        await display.upload_firmware(io.BytesIO(b"tft" * 1000), 3000, progress.append)
        assert client.connected.is_set()  # looked for again
        await asyncio.sleep(1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not display.connected

    virtual_time.run(run())
    assert progress == [3000]
    upload = log.index(("upload", 3000, 3000))
    after = log[upload + 1 :]
    # the start as at the beginning, before the pages go on
    assert after[:8] == [
        ("get", "sleep"),
        ("set", "values.displ_version.txt", MODEL.partition("_")[0]),
        ("set", "values.sw_version.txt", VERSION),
        ("set", "values.pi_model.txt", PI_MODEL),
        ("set", "values.status_light.val", 0),
        ("set", "sleep", 0),
        ("command", f"page {Page.MAIN_FRIDGE}"),
        ("set", "thsp", 60),
    ]


def test_firmware_while_the_display_is_gone(virtual_time: VirtualTime) -> None:
    world = World()
    log: list[tuple[Any, ...]] = []

    class Failing(Recorder):
        async def upload_firmware(
            self,
            file: BinaryIO,
            size: int,
            upload_baud: int = 115200,
            progress: Callable[[int], None] | None = None,
        ) -> None:
            self.fail_connect = 100
            raise UploadFailedError("Das Display nimmt die Firmware nicht an (keine Antwort).")

    client = Failing(world.answers, log)

    async def run() -> float:
        display = NextionDisplay(
            version=VERSION, system=FakeSystem(world), connection_factory=lambda h: client
        )
        task = asyncio.create_task(display.run(FakeCabinet(world, [])))
        await asyncio.sleep(1)
        start = asyncio.get_running_loop().time()
        with pytest.raises(UploadFailedError):
            await display.upload_firmware(io.BytesIO(b"x"), 1, lambda sent: None)
        took = asyncio.get_running_loop().time() - start
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return took

    took = virtual_time.run(run())
    assert took == pytest.approx(FIRMWARE_CONNECT_ATTEMPTS * FIRMWARE_RESTART_S, abs=0.5)
