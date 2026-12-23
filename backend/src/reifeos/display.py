# SPDX-License-Identifier: GPL-3.0-only
# Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
# Datei opt/pi-ager/pi_ager_cl_nextion.py, Commit 9caf293.
# Copyright (C) Pi-Ager-Autoren, siehe README.
"""The cabinet display and, on Pi-Ager's firmware, its pages and buttons (step 2.10).

Which pages ReifeOS shows depends on the firmware in the display (:func:`firmware_look`):
ReifeOS' own ones (:class:`reifeos.display_pages.ReifePages`) if it is the firmware from
:mod:`reifeos.display_firmware`, otherwise Pi-Ager's (:class:`DisplayPages`).

With Pi-Ager's firmware ReifeOS has to fill the same fields and react to the same buttons
as Pi-Ager's display thread (``cl_nextion``). The firmware has two looks ("themes"), each
with its own pages:

======================  =============  ============
page                    fridge         steak
======================  =============  ============
start (touch: on)       0              8
main page               1              9
menu                    2              10
relay states            3              (on 9)
more values             4              12
offline (service off)   5              13
info                    6              14
settings (firmware)     7              15
control                 17             19
======================  =============  ============

Every three seconds :meth:`DisplayPages.refresh` writes the values of the page that is
showing: the means of temperature and humidity that Pi-Ager shows (``temperature_avg``)
with the setpoints, the relay states as green dots, the external sensor, meat probes 1
to 3 and the scales, WLAN name and IP address, the state of the start/stop button and
the WLAN symbol. While the control is stopped the measured values show ``--.-``.

The buttons (:data:`BUTTONS`) switch pages, the look, the light and the control:

* light: on for ten minutes (or until pressed again), whatever the timer says; a door
  switch can still turn it on, as in Pi-Ager;
* control page: setpoints and mode are read from the display, limited to what the
  settings allow and saved; the control uses them from its next pass. While an aging
  program runs nothing is saved and the page shows the stored values again;
* start/stop: stopping also stops a running aging program.

After 60 s without a touch the display goes to sleep; while it sleeps the values are not
written (:class:`reifeos.hardware.nextion.NextionClient`). When the service stops, the
display shows the offline page.

Differences to Pi-Ager: a missing value (sensor failed or not configured) shows
``--.-`` where Pi-Ager's display thread would stop updating the page; the humidity
setpoint goes up to 95 % like in the settings (Pi-Ager's display allows 99 %); touches
wait in a queue instead of the latest one replacing the one before; a failing button
does not end the handling of all further buttons; the display's own model shows on the
info page instead of the configured type; WLAN name and IP address are asked for every
15 s instead of every 3 s; without a display at the start the service tries again every
minute (Pi-Ager only at its next start).

New firmware for the display (step 3.5, :meth:`NextionDisplay.upload_firmware`): the pages
pause while it goes over, then the service looks for the display again, sees which firmware
it has now and shows the main page, as after its own start.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, IntEnum, auto
from pathlib import Path
from typing import BinaryIO, Final, Protocol

from reifeos.control.settings import (
    SETPOINT_HUMIDITY_MAX,
    SETPOINT_HUMIDITY_MIN,
    SETPOINT_TEMPERATURE_MAX,
    SETPOINT_TEMPERATURE_MIN,
)
from reifeos.display_firmware import LOOK, MARKER_VARIABLE, Look, marker
from reifeos.display_pages import ReifePages
from reifeos.hardware.interfaces import DisplayCabinet, Relay
from reifeos.hardware.nextion import (
    CommandFailedError,
    ConnectionFailedError,
    DisplayInfo,
    Event,
    EventHandler,
    EventType,
    NextionClient,
    NextionError,
    Touch,
    Value,
)
from reifeos.hardware.serial import PortOpener, SerialPort

logger = logging.getLogger(__name__)

REFRESH_S: Final = 3.0
"""The values of the page that shows are written every 3 s, as in Pi-Ager."""
LIGHT_TIMEOUT_S: Final = 600.0
"""The light button turns the light off again after ten minutes."""
SLEEP_AFTER_S: Final = 60
"""The display sleeps after 60 s without a touch (``thsp``)."""
RECONNECT_S: Final = 60.0
"""Without a display at the start, try again after this time."""
NETWORK_REFRESH_S: Final = 15.0
"""WLAN name and IP address are asked for again after this time."""
OFFLINE_TIMEOUT_S: Final = 2.0
"""At most this long for the offline page when the service stops."""
FIRMWARE_RESTART_S: Final = 5.0
"""After new firmware the display starts again: look for it every 5 s ..."""
FIRMWARE_CONNECT_ATTEMPTS: Final = 12
"""... for a minute at most; afterwards each instruction looks for it again."""
COMMAND_TIMEOUT_S = 2.0
"""At most this long for ``iwgetid``, ``iw`` and ``hostname``."""
NO_VALUE: Final = "--.-"
MODE_MIN: Final = 0
MODE_MAX: Final = 4

# pictures of the firmware
LED_OFF: Final = 10
LED_ON: Final = 47
LIGHT_PICTURES: Final = {"fridge": (12, 13), "steak": (39, 41)}
"""Light button off and on, by look."""
WIFI_NONE: Final = 55
WIFI_CLIENT: Final = 44
WIFI_HOTSPOT: Final = 54

LEDS: Final = (
    ("led_circulate", Relay.CIRCULATION_FAN),
    ("led_compressor", Relay.COOLING),
    ("led_exhaust", Relay.EXHAUST_FAN),
    ("led_heater", Relay.HEATING),
    ("led_light", Relay.LIGHT),
    ("led_uv", Relay.UV),
    ("led_humid", Relay.HUMIDIFIER),
    ("led_dehumid", Relay.DEHUMIDIFIER),
)
"""The relay dots on the states page, in Pi-Ager's order."""


class Page(IntEnum):
    BOOT_FRIDGE = 0
    MAIN_FRIDGE = 1
    MENU_FRIDGE = 2
    STATES_FRIDGE = 3
    VALUES_FRIDGE = 4
    OFFLINE_FRIDGE = 5
    INFO_FRIDGE = 6
    SETTINGS_FRIDGE = 7
    BOOT_STEAK = 8
    MAIN_STEAK = 9
    MENU_STEAK = 10
    VALUES_STEAK = 12
    OFFLINE_STEAK = 13
    INFO_STEAK = 14
    SETTINGS_STEAK = 15
    CONTROL_FRIDGE = 17
    CONTROL_STEAK = 19


NO_WIFI_SYMBOL: Final = frozenset(
    {Page.BOOT_FRIDGE, Page.OFFLINE_FRIDGE, Page.BOOT_STEAK, Page.OFFLINE_STEAK}
)


class Action(Enum):
    LIGHT = auto()
    THEME = auto()
    START_STOP = auto()
    SAVE = auto()


class Prepare(Enum):
    NONE = auto()
    INFO = auto()
    """Fill the info page first."""
    CONTROL = auto()
    """Fill the control page after switching to it."""


@dataclass(frozen=True, slots=True)
class GoTo:
    page: Page
    prepare: Prepare = Prepare.NONE


BUTTONS: Final[dict[tuple[int, int], GoTo | Action]] = {
    # main_fridge
    (1, 7): GoTo(Page.MENU_FRIDGE),
    (1, 8): Action.LIGHT,
    (1, 9): GoTo(Page.INFO_FRIDGE),
    # menu_fridge
    (2, 1): GoTo(Page.MAIN_FRIDGE),
    (2, 2): GoTo(Page.STATES_FRIDGE),
    (2, 3): GoTo(Page.VALUES_FRIDGE),
    (2, 4): GoTo(Page.SETTINGS_FRIDGE),
    (2, 5): GoTo(Page.INFO_FRIDGE, Prepare.INFO),
    (2, 6): Action.LIGHT,
    (2, 7): Action.THEME,
    (2, 8): GoTo(Page.CONTROL_FRIDGE, Prepare.CONTROL),
    (2, 9): GoTo(Page.INFO_FRIDGE),
    # states_fridge
    (3, 1): Action.LIGHT,
    (3, 10): GoTo(Page.MENU_FRIDGE),
    (3, 11): GoTo(Page.MAIN_FRIDGE),
    (3, 12): GoTo(Page.INFO_FRIDGE),
    # values_fridge
    (4, 1): Action.LIGHT,
    (4, 2): GoTo(Page.MENU_FRIDGE),
    (4, 11): GoTo(Page.MAIN_FRIDGE),
    (4, 12): GoTo(Page.INFO_FRIDGE),
    # info_fridge
    (6, 1): Action.LIGHT,
    (6, 2): GoTo(Page.MENU_FRIDGE),
    (6, 7): GoTo(Page.MAIN_FRIDGE),
    # setting_fridge
    (7, 1): Action.LIGHT,
    (7, 2): GoTo(Page.MENU_FRIDGE),
    (7, 7): GoTo(Page.MAIN_FRIDGE),
    (7, 12): GoTo(Page.INFO_FRIDGE),
    # main_steak
    (9, 7): GoTo(Page.MENU_STEAK),
    (9, 8): Action.LIGHT,
    (9, 18): GoTo(Page.INFO_STEAK),
    # menu_steak
    (10, 1): GoTo(Page.MAIN_STEAK),
    (10, 2): GoTo(Page.VALUES_STEAK),
    (10, 3): GoTo(Page.SETTINGS_STEAK),
    (10, 4): GoTo(Page.INFO_STEAK, Prepare.INFO),
    (10, 5): Action.THEME,
    (10, 6): Action.LIGHT,
    (10, 7): GoTo(Page.CONTROL_STEAK, Prepare.CONTROL),
    (10, 8): GoTo(Page.INFO_STEAK),
    # values_steak
    (12, 1): GoTo(Page.MENU_STEAK),
    (12, 10): GoTo(Page.MAIN_STEAK),
    (12, 11): Action.LIGHT,
    (12, 12): GoTo(Page.INFO_STEAK),
    # info_steak
    (14, 1): GoTo(Page.MENU_STEAK),
    (14, 6): GoTo(Page.MAIN_STEAK),
    (14, 7): Action.LIGHT,
    # settings_steak
    (15, 5): GoTo(Page.MAIN_STEAK),
    (15, 6): Action.LIGHT,
    (15, 7): GoTo(Page.MENU_STEAK),
    (15, 12): GoTo(Page.INFO_STEAK),
    # control_fridge
    (17, 2): Action.LIGHT,
    (17, 3): GoTo(Page.MENU_FRIDGE),
    (17, 4): GoTo(Page.MAIN_FRIDGE),
    (17, 5): Action.START_STOP,
    (17, 8): Action.SAVE,
    (17, 10): GoTo(Page.INFO_FRIDGE),
    # control_steak
    (19, 1): Action.SAVE,
    (19, 2): GoTo(Page.MENU_STEAK),
    (19, 3): GoTo(Page.MAIN_STEAK),
    (19, 4): Action.LIGHT,
    (19, 8): Action.START_STOP,
    (19, 9): GoTo(Page.INFO_STEAK),
}
"""(page, button) to what it does, from Pi-Ager's ``button_waiter``."""


class DisplayClient(Protocol):
    """What the pages need from the connection (:class:`NextionClient`)."""

    async def command(self, command: str) -> Value | bool | None: ...

    async def get(self, key: str) -> Value | bool | None: ...

    async def set(self, key: str, value: Value) -> Value | bool | None: ...


class Connection(DisplayClient, Protocol):
    """A display connection that can be opened and closed (:class:`NextionClient`)."""

    info: DisplayInfo | None

    async def connect(self) -> DisplayInfo: ...

    async def change_baudrate(self, baudrate: int) -> None: ...

    def shutdown(self) -> None: ...

    async def upload_firmware(
        self,
        file: BinaryIO,
        size: int,
        upload_baud: int = ...,
        progress: Callable[[int], None] | None = None,
    ) -> None: ...


type ConnectionFactory = Callable[[EventHandler], Connection]
"""Makes a connection that hands the display's events to the handler."""


async def firmware_look(client: DisplayClient) -> Look:
    """Which firmware the display has, from a text ReifeOS puts into its own."""
    try:
        found = await client.get(MARKER_VARIABLE)
    except CommandFailedError:  # neither Pi-Ager's nor ReifeOS'
        return "pi_ager"
    if found == marker():
        return "reifeos"
    return "outdated" if str(found).startswith(LOOK) else "pi_ager"


class Pages(Protocol):
    """What the display shows and does: :class:`DisplayPages` or :class:`ReifePages`."""

    @property
    def light_on(self) -> bool:
        """The light is on because of the button on the display."""
        ...

    async def start(self) -> None: ...

    async def refresh(self) -> None: ...

    async def handle(self, event: Event) -> None: ...

    def due(self) -> float | None:
        """When :meth:`tick` wants to be called (event loop time)."""
        ...

    async def tick(self) -> None: ...

    async def show_offline(self) -> None: ...

    def stop(self) -> None: ...


class SystemInfo(Protocol):
    """The Raspberry Pi's model and network, for the info page and the WLAN symbol."""

    def pi_model(self) -> str: ...

    async def network(self) -> tuple[str, str]:
        """WLAN name and the first IP address, each ``""`` if there is none."""
        ...


def number(value: float | None, digits: int = 1) -> str:
    """A value as the display shows it, ``--.-`` if there is none."""
    return NO_VALUE if value is None else f"{value:.{digits}f}"


class DisplayPages:
    """What Pi-Ager's display thread does once it is connected (``cl_nextion``)."""

    def __init__(
        self,
        client: DisplayClient,
        cabinet: DisplayCabinet,
        *,
        model: str,
        version: str,
        system: SystemInfo,
    ) -> None:
        self.client = client
        self.cabinet = cabinet
        self.model = model
        self.version = version
        self.system = system
        self.page: int | None = None
        """The page that shows, as far as ReifeOS knows (Pi-Ager ``current_page_id``)."""
        self.theme = "fridge"
        self.light_on = False
        """The light button is on (Pi-Ager ``light_status``)."""
        self._light_timer: asyncio.Task[None] | None = None

    # --- start and stop -----------------------------------------------------------------

    async def start(self) -> None:
        """Fill the info values and show the main page (Pi-Ager ``init_display_values``)."""
        logger.debug("Display sleeps: %s", await self.client.get("sleep"))
        await self.init_info_page()
        self.page = Page.MAIN_FRIDGE
        await self.client.set("sleep", 0)
        await self.client.command(f"page {Page.MAIN_FRIDGE}")
        await self.client.set("thsp", SLEEP_AFTER_S)

    async def show_offline(self) -> None:
        """The offline page, and no more sleeping (Pi-Ager ``show_offline``)."""
        await self.client.set("sleep", 0)
        offline = Page.OFFLINE_FRIDGE if self.theme == "fridge" else Page.OFFLINE_STEAK
        await self.client.command(f"page {offline}")
        await self.client.set("thsp", 0)
        self.page = None

    def stop(self) -> None:
        if self._light_timer is not None:
            self._light_timer.cancel()

    def due(self) -> float | None:
        return None  # the light has its own timer, as in Pi-Ager

    async def tick(self) -> None:
        pass

    # --- values -------------------------------------------------------------------------

    async def refresh(self) -> None:
        """Write the values of the page that shows (Pi-Ager ``run_client`` loop)."""
        match self.page:
            case Page.MAIN_FRIDGE:
                await self.update_base_values()
            case Page.STATES_FRIDGE:
                await self.update_states()
            case Page.VALUES_FRIDGE | Page.VALUES_STEAK:
                await self.update_extended_values()
            case Page.OFFLINE_FRIDGE | Page.OFFLINE_STEAK:
                await self.show_offline()
            case Page.INFO_FRIDGE | Page.INFO_STEAK:
                await self.update_info_values()
            case Page.MAIN_STEAK:
                await self.update_states()
                await self.update_page9_values()
            case Page.CONTROL_FRIDGE | Page.CONTROL_STEAK:
                await self.update_control_values()
        if self.page not in NO_WIFI_SYMBOL:
            await self.update_wifi_button()

    async def update_base_values(self) -> None:
        v = self.cabinet.display_values()
        await self.client.set("txt_temp_set.txt", number(v.temperature_setpoint))
        await self.client.set("txt_humid_set.txt", number(v.humidity_setpoint))
        if not v.running:
            await self.client.set("txt_temp.txt", NO_VALUE)
            await self.client.set("txt_humid.txt", NO_VALUE)
            await self.client.set("txt_humabs.txt", NO_VALUE)
        else:
            await self.client.set("txt_temp.txt", number(v.temperature))
            await self.client.set("txt_humid.txt", number(v.humidity))
            await self.client.set("txt_humabs.txt", number(v.humidity_abs))

    async def update_states(self) -> None:
        relays = self.cabinet.display_values().relays
        for name, relay in LEDS:
            await self.client.set(f"{name}.pic", LED_ON if relays.get(relay) else LED_OFF)

    async def update_extended_values(self) -> None:
        v = self.cabinet.display_values()
        if not v.running:
            for name in (
                "txt_temp_ext",
                "txt_humid_ext",
                "txt_humabs_ext",
                "txt_temp_meat1",
                "txt_temp_meat2",
                "txt_temp_meat3",
            ):
                await self.client.set(f"{name}.txt", NO_VALUE)
        else:
            external = v.external_sensor
            await self.client.set(
                "txt_temp_ext.txt", number(v.temperature_external if external else None)
            )
            await self.client.set(
                "txt_humid_ext.txt", number(v.humidity_external if external else None)
            )
            await self.client.set(
                "txt_humabs_ext.txt", number(v.humidity_abs_external if external else None)
            )
            meat = (*v.meat, None, None, None)
            for i in range(3):
                await self.client.set(f"txt_temp_meat{i + 1}.txt", number(meat[i]))
        weights = (*v.weights, None, None)
        await self.client.set("txt_scale1.txt", number(weights[0], 0))
        await self.client.set("txt_scale2.txt", number(weights[1], 0))

    async def update_page9_values(self) -> None:
        v = self.cabinet.display_values()
        await self.client.set("txt_temp_set.txt", number(v.temperature_setpoint))
        await self.client.set("txt_humid_set.txt", number(v.humidity_setpoint))
        if not v.running:
            await self.client.set("txt_temp.txt", NO_VALUE)
            await self.client.set("txt_humid.txt", NO_VALUE)
            await self.client.set("txt_humabs_ext.txt", NO_VALUE)
            await self.client.set("txt_humabs.txt", NO_VALUE)
        else:
            await self.client.set("txt_temp.txt", number(v.temperature))
            await self.client.set("txt_humid.txt", number(v.humidity))
            await self.client.set("txt_humabs.txt", number(v.humidity_abs))
            external = v.humidity_abs_external if v.external_sensor else None
            await self.client.set("txt_humabs_ext.txt", number(external))

    async def update_info_values(self) -> None:
        ssid, ip_address = await self.system.network()
        await self.client.set("txt_wifi_conn.txt", ssid)
        await self.client.set("txt_ip_address.txt", ip_address)

    async def update_control_values(self) -> None:
        running = self.cabinet.display_values().running
        await self.client.set("btn_piager.val", int(running))

    async def update_wifi_button(self) -> None:
        ssid, ip_address = await self.system.network()
        if not ssid and not ip_address:  # no WLAN
            picture: int | None = WIFI_NONE
        elif ssid and ip_address:  # connected to a WLAN
            picture = WIFI_CLIENT
        elif ip_address:  # hotspot
            picture = WIFI_HOTSPOT
        else:
            picture = None
        if picture is not None:
            await self.client.set("btn_wifi.pic", picture)
            await self.client.set("btn_wifi.pic2", picture)

    async def init_info_page(self) -> None:
        """Pi-Ager ``init_info_page_values`` (it also resets the light value)."""
        await self.client.set("values.displ_version.txt", self.model)
        await self.client.set("values.sw_version.txt", self.version)
        await self.client.set("values.pi_model.txt", self.system.pi_model())
        await self.client.set("values.status_light.val", 0)

    async def init_control_page(self) -> None:
        """The stored setpoints and mode on the control page (Pi-Ager ``init_page_17_19``)."""
        v = self.cabinet.display_values()
        if v.temperature_setpoint is not None:
            await self.client.set("n_temp_soll.val", round(v.temperature_setpoint))
        if v.humidity_setpoint is not None:
            await self.client.set("n_hum_soll.val", round(v.humidity_setpoint))
        if v.mode is not None:
            await self.client.set("n_mod.val", int(v.mode))

    # --- buttons ------------------------------------------------------------------------

    async def handle(self, event: Event) -> None:
        """React to an event of the display."""
        match event.type:
            case EventType.TOUCH:
                assert isinstance(event.data, Touch)
                await self.touched(event.data)
            case EventType.AUTO_WAKE:
                await self.update_light_value()
            case _:
                logger.debug("Display event %s", event)

    async def touched(self, touch: Touch) -> None:
        """A button was touched (Pi-Ager ``nextion_event_handler`` and ``button_waiter``)."""
        logger.debug("Button %d touched on page %d", touch.component_id, touch.page_id)
        self.page = touch.page_id
        if touch.page_id == Page.BOOT_FRIDGE:
            await self.go_to(GoTo(Page.MAIN_FRIDGE))
            return
        if touch.page_id == Page.BOOT_STEAK:
            await self.go_to(GoTo(Page.MAIN_STEAK))
            return
        match BUTTONS.get((touch.page_id, touch.component_id)):
            case GoTo() as goto:
                await self.go_to(goto)
            case Action.LIGHT:
                await self.toggle_light()
            case Action.THEME:
                await self.toggle_theme()
            case Action.START_STOP:
                await self.start_stop()
            case Action.SAVE:
                await self.save_control_values()

    async def go_to(self, goto: GoTo) -> None:
        if goto.prepare is Prepare.INFO:
            await self.init_info_page()
        await self.client.command(f"page {goto.page}")
        self.page = goto.page
        if goto.prepare is Prepare.CONTROL:
            await self.init_control_page()

    async def toggle_theme(self) -> None:
        if self.theme == "steak":
            self.theme = "fridge"
            await self.go_to(GoTo(Page.MENU_FRIDGE))
        else:
            self.theme = "steak"
            await self.go_to(GoTo(Page.MENU_STEAK))

    def _light_picture(self, on: bool) -> int:
        return LIGHT_PICTURES["fridge" if self.theme == "fridge" else "steak"][on]

    async def toggle_light(self) -> None:
        """Pi-Ager ``control_light_status``."""
        if self.light_on:
            logger.info("Light turned off on the display")
            self.light_on = False
            await self.client.set("btn_light.pic", self._light_picture(False))
            if self._light_timer is not None:
                self._light_timer.cancel()
            await self.cabinet.set_light(False)
            await self.client.set("values.status_light.val", 0)
        else:
            logger.info("Light turned on on the display")
            self.light_on = True
            await self.client.set("btn_light.pic", self._light_picture(True))
            self._light_timer = asyncio.create_task(self._light_timeout(), name="display_light")
            await self.cabinet.set_light(True)
            await self.client.set("values.status_light.val", 1)

    async def _light_timeout(self) -> None:
        await asyncio.sleep(LIGHT_TIMEOUT_S)
        try:
            await self.turn_off_light()
        except NextionError as exc:
            logger.warning("Display: light timeout not shown: %s", exc)

    async def turn_off_light(self) -> None:
        """Ten minutes are over (Pi-Ager ``turn_off_light``)."""
        logger.info("Light turned off after 10 minutes")
        await self.cabinet.set_light(False)
        self.light_on = False
        await self.client.set("btn_light.pic", self._light_picture(False))
        await self.client.set("values.status_light.val", 0)

    async def update_light_value(self) -> None:
        """After a wake-up, show the light button as it is (Pi-Ager ``update_light_val``)."""
        await self.client.set("values.status_light.val", int(self.light_on))
        await self.client.set("btn_light.pic", self._light_picture(self.light_on))

    async def start_stop(self) -> None:
        """Pi-Ager ``control_piager_start_stop``."""
        state = await self.client.get("btn_piager.val")
        await self.cabinet.set_running(state != 0)

    async def save_control_values(self) -> None:
        """Pi-Ager ``save_page_17_19_values``."""
        if await self.cabinet.program_running():
            await self.init_control_page()
            return
        values = [
            await self.client.get("n_temp_soll.val"),
            await self.client.get("n_hum_soll.val"),
            await self.client.get("n_mod.val"),
        ]
        numbers = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
        if len(numbers) != len(values):
            logger.warning("Display: setpoints %r are not numbers, nothing saved", values)
            return
        temperature, humidity, mode = numbers
        temperature = await self._limit(
            "n_temp_soll.val", temperature, SETPOINT_TEMPERATURE_MIN, SETPOINT_TEMPERATURE_MAX
        )
        humidity = await self._limit(
            "n_hum_soll.val", humidity, SETPOINT_HUMIDITY_MIN, SETPOINT_HUMIDITY_MAX
        )
        mode = await self._limit("n_mod.val", mode, MODE_MIN, MODE_MAX)
        if not await self.cabinet.save_setpoints(temperature, humidity, mode):
            await self.init_control_page()

    async def _limit(self, key: str, value: int, low: int, high: int) -> int:
        """``value`` limited to ``low``..``high``; a corrected value goes back to ``key``."""
        limited = min(max(value, low), high)
        if limited != value:
            await self.client.set(key, limited)
        return limited


class PiSystem:
    """Model and network of the Raspberry Pi, like Pi-Ager reads them."""

    def __init__(self, model_file: Path = Path("/proc/device-tree/model")) -> None:
        self.model_file = model_file
        self._network: tuple[str, str] = ("", "")
        self._network_until: float | None = None

    def pi_model(self) -> str:
        try:
            return self.model_file.read_text("ascii", "replace").strip("\x00\n ")
        except OSError:
            return "unknown"

    async def network(self) -> tuple[str, str]:
        now = asyncio.get_running_loop().time()
        if self._network_until is None or now >= self._network_until:
            ssid = await _output("iwgetid", "-r") or await _ssid_from_iw()
            addresses = (await _output("hostname", "-I")).split()
            self._network = (ssid, addresses[0] if addresses else "")
            self._network_until = now + NETWORK_REFRESH_S
        return self._network


async def _ssid_from_iw() -> str:
    """The WLAN name from ``iw`` (always installed), if ``iwgetid`` (wireless-tools) is not."""
    for line in (await _output("iw", "dev", "wlan0", "link")).splitlines():
        name, _, value = line.strip().partition(": ")
        if name == "SSID":
            return value.strip()
    return ""


async def _output(*command: str) -> str:
    """What ``command`` prints, ``""`` if it fails (Pi-Ager ``get_wifi_ssid`` and co.)."""
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return ""
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), COMMAND_TIMEOUT_S)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return ""
    if process.returncode != 0:
        return ""
    return stdout.decode("utf-8", "replace").strip()


class NextionDisplay:
    """The Nextion display on the UART, with ReifeOS' pages or Pi-Ager's."""

    def __init__(
        self,
        port: str = "/dev/serial0",
        baudrate: int = 9600,
        *,
        version: str,
        open_port: PortOpener = SerialPort.open,
        system: SystemInfo | None = None,
        connection_factory: ConnectionFactory | None = None,
        web_port: int | None = None,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self.version = version
        self.web_port = web_port
        """Where the web interface is, for its address on the display."""
        self.system = system or PiSystem()
        self._open_port = open_port
        self._connection_factory = connection_factory or self._nextion_client
        self.pages: Pages | None = None
        self.look: Look | None = None
        """The firmware in the display, ``None`` while there is none."""
        self._client: Connection | None = None
        self._cabinet: DisplayCabinet | None = None
        self._io = asyncio.Lock()
        """Held by the pages for each step, and by a firmware upload all along."""

    @property
    def connected(self) -> bool:
        """The display answered and the pages run (only then can firmware go over)."""
        return self._client is not None and self.pages is not None

    @property
    def info(self) -> DisplayInfo | None:
        """Model and firmware the display reported when connecting."""
        return self._client.info if self._client is not None else None

    async def upload_firmware(
        self, file: BinaryIO, size: int, progress: Callable[[int], None]
    ) -> None:
        """Send new firmware to the display; the pages wait meanwhile (step 3.5).

        Raises :class:`NextionError`. Either way it looks for the display again
        afterwards and starts the pages anew once it answers.
        """
        client = self._client
        if client is None or self.pages is None:
            raise ConnectionFailedError("Es ist kein Display verbunden.")
        async with self._io:
            try:
                await client.upload_firmware(file, size, progress=progress)
            finally:
                await self._start_again(client)

    async def _start_again(self, client: Connection) -> None:
        problem: NextionError | None = None
        for _ in range(FIRMWARE_CONNECT_ATTEMPTS):
            await asyncio.sleep(FIRMWARE_RESTART_S)
            if self._client is not client:
                return  # the service stopped the display meanwhile
            try:
                info = await client.connect()
                await self._show_pages(client)
            except NextionError as exc:
                problem = exc
                continue
            logger.info("Display answers again, firmware %s", info.firmware)
            return
        logger.warning("Display not found again after the firmware upload: %s", problem)

    async def _show_pages(self, client: Connection) -> None:
        """The pages that fit the firmware in the display, from the start."""
        look = await firmware_look(client)
        if look == "outdated":
            logger.warning(
                "The firmware in the display is from another ReifeOS version, "
                "showing Pi-Ager's pages until it is sent again"
            )
        old, cabinet = self.pages, self._cabinet
        assert cabinet is not None
        if old is not None:
            old.stop()
            if old.light_on:  # its timer is gone
                await cabinet.set_light(False)
        self.look = look
        if look == "reifeos":
            self.pages = ReifePages(
                client,
                cabinet,
                version=self.version,
                system=self.system,
                web_port=self.web_port,
            )
        else:
            self.pages = DisplayPages(
                client,
                cabinet,
                model=_model_name(client),
                version=self.version,
                system=self.system,
            )
        await self.pages.start()

    def _nextion_client(self, on_event: EventHandler) -> Connection:
        return NextionClient(self.port, self.baudrate, on_event=on_event, open_port=self._open_port)

    async def run(self, cabinet: DisplayCabinet) -> None:
        events: asyncio.Queue[Event] = asyncio.Queue()
        self._cabinet = cabinet
        client = self._client = await self._connect(events)
        try:
            async with self._io:
                await self._show_pages(client)
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._handle_events(events), name="display_buttons")
                tasks.create_task(self._refresh(), name="display_refresh")
        except asyncio.CancelledError:
            with contextlib.suppress(NextionError, TimeoutError):
                await asyncio.wait_for(self._show_offline(), OFFLINE_TIMEOUT_S)
            raise
        finally:
            self._client = None
            self.look = None
            if self.pages is not None:
                self.pages.stop()
                self.pages = None
            client.shutdown()

    async def _show_offline(self) -> None:
        if self.pages is not None:
            await self.pages.show_offline()

    async def _connect(self, events: asyncio.Queue[Event]) -> Connection:
        """Connect, and try again every minute while there is no display."""
        failures = 0
        while True:
            client = self._connection_factory(events.put_nowait)
            try:
                await client.connect()
            except NextionError as exc:
                # whatever went wrong, the port must be free for the next try (a display
                # that answered strangely once blocked it for good, cabinet 23.12.2026)
                client.shutdown()
                if not failures:
                    logger.warning(
                        "No display on %s (%s), trying again every %.0f s",
                        self.port,
                        exc,
                        RECONNECT_S,
                    )
                failures += 1
                await asyncio.sleep(RECONNECT_S)
                continue
            except BaseException:
                client.shutdown()
                raise
            if failures:
                logger.info("Display found on %s", self.port)
            return client

    async def _handle_events(self, events: asyncio.Queue[Event]) -> None:
        """Touches one after the other, and in between what the pages do by the clock."""
        loop = asyncio.get_running_loop()
        while True:
            pages = self.pages
            assert pages is not None
            # a refresh may bring the next time forward: look again after each one
            until = loop.time() + REFRESH_S
            due = pages.due()
            event: Event | None = None
            try:
                async with asyncio.timeout_at(until if due is None else min(due, until)):
                    event = await events.get()
            except TimeoutError:
                if due is None or due > loop.time():
                    continue
            try:
                async with self._io:
                    pages = self.pages or pages  # new firmware brings new pages
                    if event is None:
                        await pages.tick()
                    else:
                        await pages.handle(event)
            except NextionError as exc:
                logger.warning("Display: %s not handled: %s", event or "timer", exc)

    async def _refresh(self) -> None:
        failing = False
        while True:
            try:
                async with self._io:
                    assert self.pages is not None
                    await self.pages.refresh()
            except NextionError as exc:
                if not failing:
                    logger.warning("Display does not answer: %s", exc)
                failing = True
            else:
                if failing:
                    logger.info("Display answers again")
                failing = False
            await asyncio.sleep(REFRESH_S)


def _model_name(client: Connection) -> str:
    """``NX3224T024`` from ``NX3224T024_011R``, the name Pi-Ager shows."""
    model = client.info.model if client.info is not None else ""
    return model.partition("_")[0]
