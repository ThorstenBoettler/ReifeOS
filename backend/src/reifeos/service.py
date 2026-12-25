# SPDX-License-Identifier: GPL-3.0-only
"""The long-running ReifeOS service (``reifeos run``)."""

import asyncio
import contextlib
import logging
import signal
import time
from collections.abc import Iterator
from pathlib import Path

from reifeos import __version__, demo, systemd
from reifeos.api import ApiContext, ApiServer, create_app
from reifeos.api.web import PACKAGE_DIR
from reifeos.backup import Backup
from reifeos.cabinet import WATCH_INTERVAL_S, Cabinet
from reifeos.config import Settings
from reifeos.control import ClimateStrategy, operation
from reifeos.control import settings as control_settings
from reifeos.control.alarms import Alarms
from reifeos.control.monitoring import Monitor
from reifeos.control.monitoring_settings import (
    BuzzerSettings,
    MiThermometerSettings,
    MonitoringSettings,
    NotificationSettings,
    SystemSettings,
)
from reifeos.control.program_runner import ProgramRunner
from reifeos.core import Core, TaskSpec
from reifeos.core.events import EventLog
from reifeos.db import Database, calibrations, history, users
from reifeos.firmware import DisplayFirmware, FirmwareTarget
from reifeos.hardware import Camera, create_hardware
from reifeos.hardware.mithermometer import MiThermometer
from reifeos.helper.client import HelperClient
from reifeos.languages.service import Languages
from reifeos.logsetup import use_language
from reifeos.netwatch import NetworkWatch
from reifeos.notify.channels import Channels
from reifeos.notify.credentials import CredentialsError, CredentialStore
from reifeos.notify.mqtt import mqtt_values
from reifeos.notify.notifier import Notifier
from reifeos.restore.service import Restore
from reifeos.timelapse import TimelapseRecorder
from reifeos.translate import Language
from reifeos.update.watch import UpdateWatch

logger = logging.getLogger(__name__)

_STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)
PROGRAM_INTERVAL_S = 10.0
"""How often the service looks for a started or stopped aging program, at most."""


@contextlib.contextmanager
def _stop_on_signals(stop: asyncio.Event) -> Iterator[None]:
    loop = asyncio.get_running_loop()
    for sig in _STOP_SIGNALS:
        loop.add_signal_handler(sig, stop.set)
    try:
        yield
    finally:
        for sig in _STOP_SIGNALS:
            loop.remove_signal_handler(sig)


async def _watchdog(interval: float) -> None:
    """Ping the systemd watchdog from the event loop.

    If the loop ever blocks, the pings stop and systemd restarts the service.
    """
    while True:
        systemd.notify("WATCHDOG=1")
        await asyncio.sleep(interval)


async def run(
    settings: Settings,
    stop: asyncio.Event | None = None,
    *,
    config_file: Path | None = None,
    helper: HelperClient | None = None,
) -> None:
    """Run until SIGTERM/SIGINT arrives or ``stop`` is set.

    ``config_file`` goes into the backup; ``helper`` is the system helper (default: its
    socket of the installation).
    """
    stop = stop or asyncio.Event()
    logger.info(
        "ReifeOS %s starting (hardware: %s, data: %s)",
        __version__,
        settings.hardware.active_backend,
        settings.state_dir,
    )
    with _stop_on_signals(stop):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        demo_begins = await asyncio.to_thread(demo.prepare, settings)
        async with Database(settings.database_path) as db:
            on_pi = not settings.hardware.simulated
            # probe types and scale calibrations; the simulator does not need them
            stored = await db.read(calibrations.get_all) if on_pi else None
            hardware = create_hardware(settings, stored)
            # only now: if the real hardware does not start, the demo mode goes on as it was
            demo_ended = await asyncio.to_thread(demo.clear, settings)
            await db.write(
                lambda conn: history.add_event(
                    conn,
                    "service_started",
                    "info",
                    f"ReifeOS {__version__} gestartet.",
                    {"version": __version__},
                )
            )
            if demo_begins:
                await db.write(demo.set_up)
            if demo_begins or demo_ended:
                message = demo.BEGINS if demo_begins else demo.ENDED
                await db.write(lambda conn: history.add_event(conn, demo.EVENT, "info", message))
            setup = await db.read(control_settings.load)
            system = setup.system or SystemSettings()
            use_language(system.language)
            languages = Languages(db, settings.api.web_dir or PACKAGE_DIR, __version__)
            await languages.load()
            if isinstance(hardware.climate_external, MiThermometer):
                times = setup.mithermometer or MiThermometerSettings()
                hardware.climate_external.warn_after_s = times.warn_after_s
            alarms = Alarms(
                hardware.buzzer,
                (setup.buzzer or BuzzerSettings()).beep_patterns(),
                poweroff=systemd.request_poweroff if on_pi else None,
            )
            events = EventLog(db, listeners=[alarms.notify])
            strategy = ClimateStrategy(
                setup.climate,
                setup.timers,
                setup.defrost,
                setup.compressor_check,
                clock=hardware.clock,
                wall_clock=hardware.wall_clock,
            )
            program = ProgramRunner(
                db,
                strategy,
                clock=hardware.clock,
                interval_s=min(settings.core.measure_interval_s, PROGRAM_INTERVAL_S),
                events=events,
            )
            monitoring = setup.monitoring or MonitoringSettings()
            monitor = Monitor(monitoring.parameters(), strategy, clock=hardware.clock)
            running = await db.read(operation.is_running)
            core = Core(
                settings.core,
                hardware,
                db,
                strategy=strategy,
                humidity_offsets=setup.humidity_offsets,
                tasks=[TaskSpec("program", program.run), TaskSpec("alarms", alarms.run)],
                events=events,
                monitor=monitor,
                outputs=setup.switch.rule() if setup.switch is not None else None,
                running=running,
            )
            cabinet = Cabinet(
                core,
                strategy,
                monitor,
                db,
                external_sensor=settings.hardware.external_sensor,
                watch_interval_s=min(settings.core.measure_interval_s, WATCH_INTERVAL_S),
                program=program,
                alarms=alarms,
            )
            core.add_task(TaskSpec("control_state", cabinet.watch))
            core.add_task(TaskSpec("weight_goals", cabinet.watch_weight_goals))
            credentials = CredentialStore(settings.credentials_path)
            notifier = await _notifier(
                credentials, setup.notifications, system.language, events, cabinet
            )
            cabinet.notifier = notifier
            core.add_task(TaskSpec("notify", notifier.run))
            display = hardware.display
            if display is not None:
                core.add_task(TaskSpec("display", lambda: display.run(cabinet)))
            timelapse = TimelapseRecorder(db, settings.timelapse_dir, core, events, hardware.camera)
            await timelapse.prepare()
            if hardware.camera is not None:
                core.add_task(TaskSpec("timelapse", timelapse.run))
            for name, job in hardware.jobs.items():
                core.add_task(TaskSpec(name, job))
            if settings.api.enabled:
                helper = helper or HelperClient()
                helper_there = await asyncio.to_thread(Path(helper.path).exists)
                if settings.network.auto_hotspot and helper_there:
                    watch = NetworkWatch(
                        helper, lambda: _set_up(db), events, port=settings.api.port
                    )
                    core.add_task(TaskSpec("network", watch.run))
                firmware = (
                    DisplayFirmware(display, events, settings.database_path.parent)
                    if isinstance(display, FirmwareTarget)
                    else None
                )
                update = UpdateWatch(db, events, settings.update, demo=settings.hardware.demo)
                core.add_task(TaskSpec("update", update.run))
                backup: Backup | None = None
                restore: Restore | None = None
                if not settings.hardware.demo:  # its data are nothing to keep or replace
                    backup = Backup(
                        db,
                        settings.database_path,
                        {
                            "reifeos.toml": config_file,
                            "credentials.json": settings.credentials_path,
                        },
                        helper,
                        events,
                        credentials,
                        version=__version__,
                    )
                    core.add_task(TaskSpec("backup", backup.keep_schedule))
                    restore = Restore(
                        db,
                        settings.data_dir,
                        backup,
                        helper,
                        events,
                        config_file=config_file,
                        update_running=update.is_running,
                    )
                    await restore.prepare()
                    core.add_task(TaskSpec("restore", restore.run))
                await _add_api(
                    cabinet,
                    db,
                    events,
                    settings,
                    helper,
                    backup,
                    firmware,
                    hardware.camera,
                    config_file,
                    timelapse,
                    update,
                    restore,
                    languages,
                )
            if not running:
                logger.warning("The control is stopped; start it with: reifeos control start")
            problems = (
                setup.monitoring_problem,
                setup.mithermometer_problem,
                setup.switch_problem,
                setup.buzzer_problem,
                setup.notifications_problem,
                setup.system_problem,
            )
            for problem in problems:
                if problem:
                    logger.warning("%s; the defaults apply", problem)
            if setup.climate is None:
                await core.events.emit("control_inactive", "warning", setup.problem)
            else:
                logger.info(
                    "Climate control: mode %d, %.1f °C, %.0f %% (settings from %s)",
                    setup.climate.mode,
                    setup.climate.setpoint_temperature,
                    setup.climate.setpoint_humidity,
                    setup.source,
                )
                if setup.timers is None:
                    logger.warning(
                        "No timers, the fans run only for the climate control, light and "
                        "UV light stay off: %s",
                        setup.timers_problem or "no timer settings",
                    )
                if setup.defrost_problem:
                    logger.warning("No defrosting: %s", setup.defrost_problem)
                if setup.compressor_check_problem:
                    logger.warning(
                        "The compressor is not checked: %s", setup.compressor_check_problem
                    )
                check = setup.compressor_check
                if check is not None and check.active and hardware.current_sensor is None:
                    logger.info("No current sensor configured, the compressor is not checked")
            await _serve(core, stop)
            try:
                await program.save()
            except Exception:
                logger.exception("Could not store where the aging program is")
            await db.write(
                lambda conn: history.add_event(conn, "service_stopped", "info", "ReifeOS beendet.")
            )
    logger.info("ReifeOS stopped")


async def _set_up(db: Database) -> bool:
    """ReifeOS has a password: the open hotspot of the first start does not come again."""
    return await db.read(users.count) > 0


async def _notifier(
    store: CredentialStore,
    routing: NotificationSettings | None,
    language: Language,
    events: EventLog,
    cabinet: Cabinet,
) -> Notifier:
    """Messages and MQTT with the access data from their file; without any if it cannot
    be read (that is an event: the service runs on, nothing gets reported)."""
    try:
        channels = await asyncio.to_thread(store.load)
    except CredentialsError as exc:
        channels = Channels()
        await events.emit("credentials_unreadable", "warning", f"{exc}; keine Benachrichtigungen.")
    notifier = Notifier(
        store,
        channels,
        routing or NotificationSettings(),
        language=language,
        events=events,
        values=lambda: mqtt_values(cabinet),
    )
    events.add_listener(notifier.notify)
    configured = channels.configured()
    if configured:
        logger.info("Notifications: %s", ", ".join(configured))
    return notifier


async def _add_api(
    cabinet: Cabinet,
    db: Database,
    events: EventLog,
    settings: Settings,
    helper: HelperClient,
    backup: Backup | None,
    firmware: DisplayFirmware | None,
    camera: Camera | None = None,
    config_file: Path | None = None,
    timelapse: TimelapseRecorder | None = None,
    update: UpdateWatch | None = None,
    restore: Restore | None = None,
    languages: Languages | None = None,
) -> None:
    context = ApiContext(
        db=db,
        settings=settings.api,
        events=events,
        version=__version__,
        hardware=settings.hardware.active_backend.value,
        started_at=int(time.time()),
        cabinet=cabinet,
        helper=helper,
        backup=backup,
        firmware=firmware,
        camera=camera,
        timelapse=timelapse,
        hardware_settings=settings.hardware,
        config_file=config_file,
        update=update,
        restore=restore,
        languages=languages,
    )
    server = ApiServer(create_app(context), settings.api, events)
    cabinet.core.add_task(TaskSpec("api", server.run))
    if await db.read(users.count) == 0:
        logger.warning(
            "No password is set yet, the API only allows setting it: POST /api/auth/setup "
            "(see /api/docs) or on the Pi: sudo -u reifeos reifeos password"
        )


async def _serve(core: Core, stop: asyncio.Event) -> None:
    watchdog: asyncio.Task[None] | None = None
    interval = systemd.watchdog_interval()
    if interval is not None:
        logger.debug("systemd watchdog active, ping every %.1f s", interval)
        watchdog = asyncio.create_task(_watchdog(interval), name="watchdog")
    core_task = asyncio.create_task(core.run(stop), name="core")
    stop_task = asyncio.create_task(stop.wait(), name="stop")
    try:
        systemd.notify("READY=1\nSTATUS=Läuft")
        logger.info("ReifeOS ready")
        await asyncio.wait({core_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        if not stop.is_set():
            # the core must only end on request; let systemd restart the service
            core_task.result()
            raise RuntimeError("core stopped unexpectedly")
        logger.info("Stop requested, shutting down")
        systemd.notify("STOPPING=1")
        await core_task
    finally:
        stop_task.cancel()
        core_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await core_task
        if watchdog is not None:
            watchdog.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watchdog
