# SPDX-License-Identifier: GPL-3.0-only
"""A logged-in API in front of a simulated cabinet, for the tests of step 3.2.

Nothing runs by itself: a test measures (``cabinet.core.measure_once()``), lets the
control decide (``control_once()``) or the aging program step (``program.step()``)
when it wants to. Cabinet time and wall time are clocks the test sets.
"""

import contextlib
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import FastAPI

from reifeos.api import ApiContext, create_app
from reifeos.cabinet import Cabinet
from reifeos.config import ApiSettings, CoreSettings
from reifeos.control import ClimateSettings, ClimateStrategy, Mode, TimerSettings
from reifeos.control import settings as control_settings
from reifeos.control.alarms import Alarms
from reifeos.control.monitoring import Monitor
from reifeos.control.monitoring_settings import BuzzerSettings, MonitoringSettings
from reifeos.control.program_runner import ProgramRunner
from reifeos.control.settings import FanTimerSettings, LightTimerSettings
from reifeos.core import Core, Supervisor
from reifeos.core.events import EventLog
from reifeos.db import Database, history
from reifeos.hardware import Hardware
from reifeos.hardware.simulator import SimulatedCabinet, build_simulated_hardware
from reifeos.languages.service import Languages

START = 1_800_000_000.0
PASSWORD = "Schinken123"
FAST = CoreSettings(measure_interval_s=0.01, store_interval_s=0.02, sensor_timeout_s=0.5)
CLIMATE = ClimateSettings(
    mode=Mode.COOLING_HUMIDIFYING, setpoint_temperature=12, setpoint_humidity=78
)
TIMERS = TimerSettings(
    circulation=FanTimerSettings(on_s=600, off_s=1200),
    exhaust=FanTimerSettings(on_s=300, off_s=3300),
    uv=LightTimerSettings(),
    light=LightTimerSettings(),
)


class Clock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@dataclass
class CabinetApi:
    app: FastAPI
    context: ApiContext
    cabinet: Cabinet
    client: httpx.AsyncClient
    """Logged in."""
    clock: Clock
    """The cabinet's time (control, timers, aging program)."""
    wall: Clock
    """Unix time of the API and the cabinet."""

    @property
    def db(self) -> Database:
        return self.cabinet.db

    @contextlib.asynccontextmanager
    async def login_as(self, role: str, name: str = "") -> AsyncIterator[httpx.AsyncClient]:
        """Another browser, logged in as a new user of ``role``, named like it by default."""
        name = name or role
        new = {"name": name, "role": role, "password": PASSWORD}
        added = await self.client.post("/api/users", json=new)
        assert added.status_code == 201, added.text
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://reifeos.test") as other:
            login = await other.post("/api/auth/login", json={"name": name, "password": PASSWORD})
            assert login.status_code == 204, login.text
            yield other

    async def events(self, kind: str) -> list[history.Event]:
        """Events of one kind, oldest first."""
        events = await self.db.read(lambda c: history.events(c, limit=1000))
        return [event for event in reversed(events) if event.kind == kind]


def simulated_hardware(meat_probes: int = 2, scales: int = 1) -> Hardware:
    return build_simulated_hardware(
        SimulatedCabinet(meat_probe_count=meat_probes, scale_count=scales),
        display=False,
        camera=False,
    )


@contextlib.asynccontextmanager
async def open_api(
    db: Database,
    *,
    climate: ClimateSettings | None = CLIMATE,
    timers: TimerSettings | None = TIMERS,
    hardware: Hardware | None = None,
    running: bool = True,
    web_dir: Path = Path("/nowhere"),
) -> AsyncIterator[CabinetApi]:
    """The API with a cabinet whose stored settings are ``climate`` and ``timers``."""

    def store(conn: sqlite3.Connection) -> None:
        if climate is not None:
            control_settings.save_climate(conn, climate)
        if timers is not None:
            control_settings.save_timers(conn, timers)

    await db.write(store)
    setup = await db.read(control_settings.load)
    clock, wall = Clock(), Clock(START)
    hardware = hardware or simulated_hardware()
    alarms = Alarms(None, BuzzerSettings().beep_patterns())
    events = EventLog(db, listeners=[alarms.notify])
    strategy = ClimateStrategy(
        setup.climate, setup.timers, setup.defrost, clock=clock, wall_clock=wall
    )
    runner = ProgramRunner(db, strategy, clock=clock, interval_s=0.01, events=events)
    monitor = Monitor(MonitoringSettings().parameters(), strategy, clock=clock)
    supervisor = Supervisor(on_crash=None, min_backoff_s=0.01)
    core = Core(
        FAST, hardware, db, strategy, supervisor, events=events, monitor=monitor, running=running
    )
    cabinet = Cabinet(
        core,
        strategy,
        monitor,
        db,
        external_sensor=hardware.climate_external is not None,
        watch_interval_s=0.01,
        program=runner,
        alarms=alarms,
        wall_clock=wall,
    )
    context = ApiContext(
        db=db,
        settings=ApiSettings(),
        events=events,
        version="1.2.3",
        hardware="simulator",
        started_at=int(START) - 60,
        clock=wall,
        cabinet=cabinet,
        languages=Languages(db, web_dir, "1.2.3"),
    )
    app = create_app(context)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://reifeos.test") as client:
        response = await client.post("/api/auth/setup", json={"password": PASSWORD})
        assert response.status_code == 204, response.text
        yield CabinetApi(app, context, cabinet, client, clock, wall)
