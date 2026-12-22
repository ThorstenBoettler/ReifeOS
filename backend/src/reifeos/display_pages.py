# SPDX-License-Identifier: GPL-3.0-only
"""ReifeOS' own pages on the cabinet display.

They need the firmware from :mod:`reifeos.display_firmware`; with Pi-Ager's own firmware
the display shows Pi-Ager's pages (:class:`reifeos.display.DisplayPages`). Here the
display only shows an empty page and reports where it is touched (``sendxy``); every
letter and button comes from ReifeOS (:mod:`reifeos.display_canvas`). So the look is part
of ReifeOS and can change without new firmware, as long as the pictures stay the same.

The pages, always with the bar at the bottom (four pages and the light):

* **Start**: temperature and humidity in large, the setpoints below, the relays, and the
  running program with its day. If the control is stopped it says so instead.
* **Werte**: weights, core temperatures, the room and the absolute humidity, whatever is
  there; more than five lines go on further screens.
* **Regelung**: setpoints and mode, saved with "Speichern" like on Pi-Ager's page (nothing
  is saved while an aging program runs, the page says why), and stopping or starting the
  control. Stopping asks once more, because it also ends the program.
* **Mehr**: the address of the web interface, also as a QR code, the WLAN, the version,
  the brightness and when the display goes dark.

A problem (:class:`~reifeos.hardware.interfaces.DisplayProblem`) covers all of them in red
and lights the display up until it is confirmed or over; afterwards it stays as a red line
on the start page.

The light button works as in Pi-Ager: on for ten minutes or until pressed again.

Going dark is up to ReifeOS too (``dim``): in the sleep of the display (``thsp``) nothing
could be drawn, and the first touch would already press a button. Here it only lights the
display up. The speed goes up to 115200 baud, which the firmware upload uses as well,
because a page takes about a hundred short instructions.
"""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from enum import Enum
from functools import lru_cache, partial
from typing import Final, Protocol

from reifeos import display_sheets, qr
from reifeos.control.settings import (
    SETPOINT_HUMIDITY_MAX,
    SETPOINT_HUMIDITY_MIN,
    SETPOINT_TEMPERATURE_MAX,
    SETPOINT_TEMPERATURE_MIN,
)
from reifeos.display_canvas import NAV_TOP, Canvas, Run
from reifeos.display_firmware import CANVAS_PAGE
from reifeos.hardware.interfaces import (
    DisplayCabinet,
    DisplayOptions,
    DisplayProblem,
    DisplayValues,
    Relay,
)
from reifeos.hardware.nextion import Event, EventType, NextionError, TouchCoordinate, Value

logger = logging.getLogger(__name__)

DRAW_BAUDRATE: Final = 115200
LIGHT_TIMEOUT_S: Final = 600.0
"""The light button turns the light off again after ten minutes, as in Pi-Ager."""
HOLD_S: Final = 0.5
"""Holding "+" or "-" this long starts to repeat it ..."""
REPEAT_S: Final = 0.12
"""... this often."""
SURE_S: Final = 5.0
"""How long the display asks whether to really stop the control."""
SAVED_S: Final = 2.5
"""How long it shows that something was saved."""
ROWS: Final = 5
"""So many values fit on one screen."""
BRIGHTNESS_STEPS: Final = (100, 75, 50, 25)
DARK_STEPS: Final = (60, 300, 900, 0)
SEGMENTS_MAX: Final = 50
"""Programs with more days show their progress as one bar, not one piece per day."""

MODES: Final = (
    "Kühlen",
    "Kühlen + Befeuchten",
    "Heizen + Befeuchten",
    "Automatik + Befeuchten",
    "Automatik + Be-/Entfeuchten",
)
"""As in the web interface (``modesShort``)."""
CHIPS: Final = (
    (Relay.COOLING, "cooling"),
    (Relay.HEATING, "heating"),
    (Relay.HUMIDIFIER, "humidifier"),
    (Relay.DEHUMIDIFIER, "dehumidifier"),
    (Relay.CIRCULATION_FAN, "circulation_fan"),
    (Relay.EXHAUST_FAN, "exhaust_fan"),
    (Relay.LIGHT, "light"),
    (Relay.UV, "uv"),
)


class View(Enum):
    START = "start"
    VALUES = "values"
    CONTROL = "control"
    MORE = "more"
    ALARM = "alarm"


NAV: Final = (View.START, View.VALUES, View.CONTROL, View.MORE)


class PagesClient(Protocol):
    """What the pages need from the connection (:class:`NextionClient`)."""

    async def command(self, command: str) -> Value | bool | None: ...

    async def get(self, key: str) -> Value | bool | None: ...

    async def change_baudrate(self, baudrate: int) -> None: ...


class Network(Protocol):
    async def network(self) -> tuple[str, str]:
        """WLAN name and the first IP address, each ``""`` if there is none."""
        ...


@dataclass(frozen=True, slots=True)
class Area:
    """A place to touch."""

    x: int
    y: int
    width: int
    height: int
    action: Callable[[], Awaitable[None]]
    repeat: str = ""
    """Goes on while held; the name of the button, which shows as pressed."""

    def holds(self, x: int, y: int) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


@dataclass(frozen=True, slots=True)
class Setpoints:
    temperature: float
    humidity: float
    mode: int


def decimal(value: float | None, digits: int = 1) -> str:
    """German number, ``--`` if there is none."""
    if value is None:
        return "--"
    text = f"{value:.{digits}f}"
    if not text.strip("-0."):
        text = text.lstrip("-")  # no "-0,0"
    return text.replace(".", ",")


def grams(value: float | None) -> str:
    return "--" if value is None else f"{round(value):,}".replace(",", ".")


def next_step(steps: tuple[int, ...], current: int) -> int:
    """The step after ``current``, or the first one if it is none of them."""
    return steps[(steps.index(current) + 1) % len(steps)] if current in steps else steps[0]


def stepped(value: float, step: int, low: float, high: float) -> float:
    """The next whole number up or down, within the limits."""
    new = math.floor(value) + 1 if step > 0 else math.ceil(value) - 1
    return float(min(max(new, low), high))


class ReifePages:
    """The pages of one connected display; everything runs one after the other."""

    def __init__(
        self,
        client: PagesClient,
        cabinet: DisplayCabinet,
        *,
        version: str,
        system: Network,
        web_port: int | None,
    ) -> None:
        self.client = client
        self.cabinet = cabinet
        self.version = version
        self.system = system
        self.web_port = web_port
        """``None`` if the web interface is turned off."""
        self.view = View.START
        self.options = DisplayOptions()
        self.dark = False
        self.canvas = Canvas(client.command, display_sheets.load())
        self._open = False
        """The empty page shows and what the canvas remembers is right."""
        self._layout: object = None
        """What the page looks like apart from its values; if it changes, start empty."""
        self._areas: list[Area] = []
        self._touched_at = 0.0
        self._swallow = False
        """This touch only lit the display up."""
        self._held: Area | None = None
        self._repeat_at: float | None = None
        self._light_until: float | None = None
        self._sure_until: float | None = None
        self._saved_until: float | None = None
        self._saved_text = ""
        self._edited: Setpoints | None = None
        """Setpoints changed on the page but not saved yet."""
        self._screen = 0
        """Which part of the values shows."""
        self._probes: set[int] = set()
        """Meat probes that had a value once, so a failed one shows as "--"."""
        self._problem: DisplayProblem | None = None
        self._confirmed = ""
        """The kind of problem that was confirmed."""

    # --- what the display task calls ----------------------------------------------------

    @property
    def light_on(self) -> bool:
        """The light is on because of the button here."""
        return self._light_until is not None

    async def start(self) -> None:
        self.options = await self.cabinet.display_options()
        self._touched_at = self._now()
        await self._guarded(self._begin)

    async def refresh(self) -> None:
        await self._guarded(self._refresh)

    async def handle(self, event: Event) -> None:
        match event.type:
            case EventType.TOUCH_COORDINATE | EventType.TOUCH_IN_SLEEP:
                assert isinstance(event.data, TouchCoordinate)
                await self._guarded(partial(self._touched, event.data))
            case EventType.STARTUP | EventType.TOUCH:
                # it started again, or shows one of Pi-Ager's pages: only those have buttons
                await self._guarded(self._begin)
            case _:
                logger.debug("Display event %s", event)

    def due(self) -> float | None:
        """When :meth:`tick` wants to be called (event loop time)."""
        if not self._open:
            return self._light_until  # the rest has to wait for the display
        times = [
            time
            for time in (
                self._dark_at(),
                self._repeat_at,
                self._light_until,
                self._sure_until,
                self._saved_until,
            )
            if time is not None
        ]
        return min(times, default=None)

    async def tick(self) -> None:
        await self._guarded(self._tick)

    async def show_offline(self) -> None:
        """The service stops: say so, and stay bright."""
        await self._command(f"dim={self.options.brightness}")
        await self.canvas.clear_all("bg")
        await self.canvas.text("strong", "ReifeOS ist beendet", 20, 92, 280, "center")
        await self.canvas.text("text", "Alle Geräte im Schrank sind aus.", 20, 118, 280, "center")
        self._open = False

    def stop(self) -> None:
        self._open = False

    # --- the display itself -------------------------------------------------------------

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def _command(self, command: str) -> None:
        await self.client.command(command)

    async def _guarded(self, step: Callable[[], Awaitable[None]]) -> None:
        try:
            await step()
        except NextionError:
            # nobody knows what the display shows now
            self._open = False
            raise

    async def _begin(self) -> None:
        """Set the display up and draw everything: at the start, after a power cut, ..."""
        self._open = False
        self._release()
        await self._command("sleep=0")
        await self._command("thsp=0")
        await self.client.change_baudrate(DRAW_BAUDRATE)
        await self._command(f"page {CANVAS_PAGE}")
        await self._command("tm0.en=0")  # it would load the page again every second
        await self._command("sendxy=1")
        await self._command(f"dim={0 if self.dark else self.options.brightness}")
        await self.canvas.clear_all("bg")
        self._layout = None
        self._open = True
        await self._look_for_problem()
        await self._draw()

    async def _refresh(self) -> None:
        if not self._open or await self.client.get("dp") != CANVAS_PAGE:
            logger.info("Drawing the display from the start")
            await self._begin()
            return
        await self._look_for_problem()
        await self._draw()

    def _dark_at(self) -> float | None:
        if self.dark or not self.options.dark_after_s:
            return None
        return self._touched_at + self.options.dark_after_s

    async def _light_up(self) -> None:
        self._touched_at = self._now()
        if self.dark:
            self.dark = False
            await self._command(f"dim={self.options.brightness}")

    async def _look_for_problem(self) -> None:
        problem = self.cabinet.display_values().problem
        kind = problem.kind if problem is not None else ""
        news = kind not in ("", self._confirmed) and (
            self._problem is None or self._problem.kind != kind
        )
        if kind != self._confirmed:
            self._confirmed = ""  # it is over; the next time it is news again
        self._problem = problem
        if news:
            self._release()
            await self._light_up()

    async def _tick(self) -> None:
        now = self._now()

        def over(until: float | None) -> bool:
            return until is not None and now >= until

        if over(self._light_until):
            logger.info("Light turned off after 10 minutes")
            self._light_until = None
            await self.cabinet.set_light(False)
        if not self._open:
            return
        if over(self._sure_until):
            self._sure_until = None
        if over(self._saved_until):
            self._saved_until = None
        if over(self._repeat_at) and self._held is not None:
            self._repeat_at = now + REPEAT_S
            self._touched_at = now
            await self._held.action()
        elif over(self._dark_at()):
            self.dark = True
            self._go(View.START)  # whoever comes next finds the start page
            await self._command("dim=0")
        await self._draw()

    # --- touches ------------------------------------------------------------------------

    async def _touched(self, touch: TouchCoordinate) -> None:
        if not self._open:
            return  # the next refresh draws the page first
        if not touch.touch_event:
            self._swallow = False
            if self._held is not None:
                self._release()
                await self._draw()
            return
        was_dark = self.dark
        await self._light_up()
        if was_dark:
            self._swallow = True
        if self._swallow:
            return
        self._release()
        area = next((area for area in self._areas if area.holds(touch.x, touch.y)), None)
        if area is None or area.action != self._start_or_stop:
            self._sure_until = None
        if area is None:
            await self._draw()
            return
        if area.repeat:
            self._held = area
            self._repeat_at = self._now() + HOLD_S
        await area.action()
        await self._draw()

    def _release(self) -> None:
        self._held = None
        self._repeat_at = None

    def _go(self, view: View) -> None:
        self.view = view
        self._screen = 0
        self._edited = None
        self._sure_until = None
        self._saved_until = None
        self._release()

    async def _open_view(self, view: View) -> None:
        self._confirm_problem()
        again = view is View.VALUES and self.view is View.VALUES
        screen = self._screen
        self._go(view)
        if again:
            self._screen = screen + 1  # the page itself starts over after the last one

    async def _next_screen(self) -> None:
        self._screen += 1

    async def _toggle_light(self) -> None:
        on = not self.cabinet.display_values().light
        logger.info("Light turned %s on the display", "on" if on else "off")
        self._light_until = self._now() + LIGHT_TIMEOUT_S if on else None
        await self.cabinet.set_light(on)

    def _confirm_problem(self) -> None:
        if self._problem is not None:
            self._confirmed = self._problem.kind

    async def _dismiss(self) -> None:
        self._confirm_problem()
        self._go(View.START)

    async def _show_problem(self) -> None:
        self._confirmed = ""

    async def _step(self, name: str, step: int) -> None:
        now = self._setpoints()
        if now is None:
            return
        if name == "temperature":
            new = replace(
                now,
                temperature=stepped(
                    now.temperature, step, SETPOINT_TEMPERATURE_MIN, SETPOINT_TEMPERATURE_MAX
                ),
            )
        else:
            new = replace(
                now,
                humidity=stepped(now.humidity, step, SETPOINT_HUMIDITY_MIN, SETPOINT_HUMIDITY_MAX),
            )
        if new == now:
            self._repeat_at = None  # at the limit
        self._edit(new)

    async def _next_mode(self) -> None:
        now = self._setpoints()
        if now is not None:
            self._edit(replace(now, mode=(now.mode + 1) % len(MODES)))

    def _edit(self, new: Setpoints) -> None:
        self._edited = new if new != stored_setpoints(self.cabinet.display_values()) else None
        self._saved_until = None

    def _setpoints(self) -> Setpoints | None:
        """As the page shows them: edited, or the stored ones."""
        return self._edited or stored_setpoints(self.cabinet.display_values())

    async def _save(self) -> None:
        if self._edited is None:
            return
        new, self._edited = self._edited, None
        saved = await self.cabinet.save_setpoints(new.temperature, new.humidity, new.mode)
        self._saved_text = "Gespeichert" if saved else "Nicht gespeichert"
        self._saved_until = self._now() + SAVED_S

    async def _start_or_stop(self) -> None:
        if not self.cabinet.display_values().running:
            await self.cabinet.set_running(True)
        elif self._sure_until is None:
            self._sure_until = self._now() + SURE_S
        else:
            self._sure_until = None
            await self.cabinet.set_running(False)

    async def _next_brightness(self) -> None:
        brightness = next_step(BRIGHTNESS_STEPS, self.options.brightness)
        await self._use(replace(self.options, brightness=brightness))

    async def _next_dark(self) -> None:
        dark = next_step(DARK_STEPS, self.options.dark_after_s)
        await self._use(replace(self.options, dark_after_s=dark))

    async def _use(self, options: DisplayOptions) -> None:
        self.options = options
        await self._command(f"dim={options.brightness}")
        await self.cabinet.save_display_options(options)

    # --- drawing ------------------------------------------------------------------------

    async def _draw(self) -> None:
        """Bring the display up to date; the canvas leaves out what is there already."""
        if not self._open:
            return
        v = self.cabinet.display_values()
        if not v.light:
            self._light_until = None  # turned off in the browser meanwhile
        ssid, address = await self.system.network()
        self._areas = []
        if self._problem is not None and not self._confirmed:
            await self._draw_alarm(self._problem)
            shown = View.ALARM
        else:
            shown = self.view
            match self.view:
                case View.VALUES:
                    await self._draw_values(v)
                case View.CONTROL:
                    await self._draw_control(v)
                case View.MORE:
                    await self._draw_more(ssid, address)
                case _:
                    await self._draw_start(v, online=bool(address))
        await self._draw_nav(shown, v)

    async def _empty(self, layout: object, color: str = "bg") -> None:
        """Start from an empty page unless it has this layout already."""
        if layout != self._layout:
            self._layout = None
            await self.canvas.clear(color)
            self._layout = layout

    async def _draw_nav(self, shown: View, v: DisplayValues) -> None:
        for i, view in enumerate(NAV):
            on = view is shown or (view is View.START and shown is View.ALARM)
            await self.canvas.sprite(f"nav_{view.value}_{int(on)}", 64 * i, NAV_TOP)
            self._areas.append(Area(64 * i, NAV_TOP, 64, 44, partial(self._open_view, view)))
        await self.canvas.sprite(f"nav_light_{int(v.light)}", 256, NAV_TOP)
        self._areas.append(Area(256, NAV_TOP, 64, 44, self._toggle_light))

    # start

    async def _draw_start(self, v: DisplayValues, *, online: bool) -> None:
        c = self.canvas
        if self._problem is not None:
            head = "problem"
        elif not v.running:
            head = "stopped"
        elif v.program is not None:
            head = f"program of {v.program.days} days"
        else:
            head = "mode"
        await self._empty((View.START, head))
        if self._problem is not None:
            await c.fill(0, 0, 320, 32, "alarm")
            await c.text("alarm", self._problem.title, 10, 5, 300)
            self._areas.append(Area(0, 0, 320, 40, self._show_problem))
        else:
            await c.sprite(f"wifi_{int(online)}", 294, 8)
            if not v.running:
                await c.text("strong", "Regelung angehalten", 10, 7, 274)
                await c.fill(10, 31, 300, 4, "accent")
                self._areas.append(Area(0, 0, 320, 40, partial(self._open_view, View.CONTROL)))
            elif v.program is not None:
                day, days = v.program.day, v.program.days
                room = c.letters("text", f"Tag {days} von {days}").width
                await c.text("strong", v.program.name, 10, 7, 266 - room)
                await c.text("text", f"Tag {day} von {days}", 284 - room, 7, room, "right")
                await self._draw_progress(day, days)
            elif v.mode is not None:
                await c.text("text", MODES[v.mode], 10, 7, 274)

        degrees = c.symbol("unit_c", down=13, space=3)
        percent = c.symbol("unit_percent", down=13, space=3)
        temperature = c.letters("big", decimal(v.temperature))
        humidity = c.letters("big", decimal(v.humidity, 0))
        await c.line([temperature, degrees], 6, 40, 172, 88, "big")
        parts = [humidity, percent] if humidity.width + percent.width <= 134 else [humidity]
        await c.line(parts, 184, 40, 134, 88, "big")

        await c.fill(10, 145, 12, 4, "temp")
        await c.text("text", f"Soll {decimal(v.temperature_setpoint)} °C", 28, 136, 140)
        await c.fill(188, 145, 12, 4, "hum")
        await c.text("text", f"Soll {decimal(v.humidity_setpoint, 0)} %", 206, 136, 104)

        for i, (relay, name) in enumerate(CHIPS):
            await c.sprite(f"relay_{name}_{int(v.relays.get(relay, False))}", 10 + 38 * i, 160)

    async def _draw_progress(self, day: int, days: int) -> None:
        """One piece per day of the program: over, today, to come."""
        c, left, width = self.canvas, 10, 300
        if days > SEGMENTS_MAX:
            done = min(round(width * (day - 1) / days), width - 4)
            await c.fill(left, 31, done, 4, "ink3")
            await c.fill(left + done, 31, 4, 4, "accent")
            await c.fill(left + done + 4, 31, width - done - 4, 4, "line")
            return
        for i in range(days):
            start, end = (round(at * (width + 2) / days) for at in (i, i + 1))
            color = "ink3" if i + 1 < day else "accent" if i + 1 == day else "line"
            await c.fill(left + start, 31, end - start - 2, 4, color)

    # values

    async def _draw_values(self, v: DisplayValues) -> None:
        c = self.canvas
        rows = self._rows(v)
        size = ROWS if len(rows) <= ROWS else ROWS - 1
        screens = math.ceil(len(rows) / size)
        self._screen %= screens
        rows = rows[self._screen * size : (self._screen + 1) * size]
        labels = tuple(label for label, _, _ in rows)
        await self._empty((View.VALUES, self._screen, screens, labels))
        for i, (label, value, unit) in enumerate(rows):
            top = 39 * i
            await c.text("text", label, 12, top + 10, 196)
            runs = [
                c.letters("value", value),
                Run((), 5),
                c.letters("text", unit, down=8),
            ]
            await c.line(runs, 208, top + 4, 100, 32, "value", "right")
            if i < size - 1 or screens > 1:
                await c.fill(12, top + 38, 296, 1, "line")
        if screens > 1:
            await c.text("strong", "Weitere Werte", 12, 166, 200)
            await c.text("text", f"{self._screen + 1} von {screens}", 208, 166, 100, "right")
            self._areas.append(Area(0, 0, 320, NAV_TOP, self._next_screen))

    def _rows(self, v: DisplayValues) -> list[tuple[str, str, str]]:
        """Label, value and unit of everything the cabinet measures besides the climate."""
        rows = [(f"Waage {i}", grams(weight), "g") for i, weight in enumerate(v.weights, 1)]
        for i, core in enumerate(v.meat, 1):
            if core is not None:
                self._probes.add(i)
            if i in self._probes:
                rows.append((f"Kern {i}", decimal(core), "°C"))
        if v.external_sensor:
            rows += [
                ("Raum", decimal(v.temperature_external), "°C"),
                ("Luftfeuchte im Raum", decimal(v.humidity_external, 0), "%"),
            ]
        rows.append(("Absolute Feuchte", decimal(v.humidity_abs), "g/m³"))
        if v.external_sensor:
            rows.append(("Absolute Feuchte im Raum", decimal(v.humidity_abs_external), "g/m³"))
        return rows

    # control

    async def _draw_control(self, v: DisplayValues) -> None:
        c = self.canvas
        shown = self._setpoints()
        locked = v.program is not None
        if locked:
            self._edited = None
            shown = stored_setpoints(v)
        await self._empty((View.CONTROL, locked, shown is None))
        for name, label, unit, color, top in (
            ("temperature", "Temperatur", "unit_c", "temp", 8),
            ("humidity", "Luftfeuchte", "unit_percent", "hum", 62),
        ):
            await c.fill(10, top + 23, 12, 4, color)
            await c.text("text", label, 28, top + 14, 100)
            value = getattr(shown, name) if shown is not None else None
            whole = value is None or value == round(value)
            text = decimal(value, 0 if whole else 1)
            number = c.letters("step", text) if whole else c.letters("value", text, down=4)
            symbol = c.symbol(unit, down=14, space=1)
            if locked or shown is None:
                await c.line([number, symbol], 212, top + 4, 100, 40, "step", "right")
                continue
            await c.line([number, symbol], 188, top + 4, 72, 40, "step", "center")
            for sign, step, left in (("minus", -1, 136), ("plus", 1, 260)):
                button = f"{name} {sign}"
                pressed = self._held is not None and self._held.repeat == button
                await c.sprite(f"{sign}_{int(pressed)}", left, top)
                self._areas.append(
                    Area(left - 4, top - 4, 60, 56, partial(self._step, name, step), button)
                )
        mode = MODES[shown.mode] if shown is not None else ""
        if locked or shown is None:
            await c.text("text", mode, 10, 122, 300)
        else:
            await c.sprite("field", 8, 116)
            await c.text("strong", mode, 20, 122, 280)
            self._areas.append(Area(8, 114, 304, 36, self._next_mode))

        button = "go" if not v.running else "stop" if self._sure_until is None else "stop_sure"
        await c.sprite(button, 8, 154)
        self._areas.append(Area(0, 152, 160, 44, self._start_or_stop))
        if locked:
            sure = self._sure_until is not None
            lines = (
                ("Beendet auch das", "Reifeprogramm.")
                if sure
                else ("Sollwerte kommen", "vom Reifeprogramm.")
            )
            for i, line in enumerate(lines):
                await c.text("text", line, 166, 154 + 19 * i, 150)
        elif self._saved_until is not None:
            await c.fill(164, 154, 148, 38, "bg")
            await c.text("strong", self._saved_text, 164, 163, 148, "center")
        elif shown is not None:
            await c.sprite(f"save_{int(self._edited is not None)}", 164, 154)
            self._areas.append(Area(160, 152, 160, 44, self._save))

    # more

    async def _draw_more(self, ssid: str, address: str) -> None:
        c = self.canvas
        web = f"{address}:{self.web_port}" if address and self.web_port is not None else ""
        await self._empty((View.MORE, web))
        left = 158
        if web:
            await c.text("strong", "Im Browser öffnen", left, 10, 156)
            await c.text("text", web, left, 30, 156)
        elif not address:
            left = 12
            await c.text("strong", "Kein Netzwerk", left, 10, 296)
            await c.text("text", "Prüfe das WLAN oder das Netzwerkkabel.", left, 30, 296)
        else:
            left = 12
            await c.text("strong", "Die Weboberfläche ist ausgeschaltet", left, 10, 296)
        await c.text("text", "WLAN", left, 58, 156)
        await c.text("strong", ssid or "nicht verbunden", left, 78, 156)
        await c.text("text", "Version", left, 106, 156)
        await c.text("strong", f"ReifeOS {self.version}", left, 126, 156)

        brightness, dark = self.options.brightness, self.options.dark_after_s
        await c.sprite("half", 8, 150)
        await c.text("text", f"Helligkeit {brightness} %", 14, 162, 136, "center")
        self._areas.append(Area(4, 148, 154, 48, self._next_brightness))
        await c.sprite("half", 164, 150)
        text = f"Dunkel nach {round(dark / 60)} min" if dark else "Immer an"
        await c.text("text", text, 170, 162, 136, "center")
        self._areas.append(Area(162, 148, 154, 48, self._next_dark))
        if web:
            await self._draw_code(f"http://{web}")

    async def _draw_code(self, text: str) -> None:
        """The QR code: dark points of 4 x 4 on a light field."""
        await self.canvas.fill(10, 8, 136, 136, "white")
        for x, y, width, height in code(text):
            await self.canvas.fill(20 + 4 * x, 18 + 4 * y, 4 * width, 4 * height, "chipInk")

    # alarm

    async def _draw_alarm(self, problem: DisplayProblem) -> None:
        c = self.canvas
        titles = c.sheets.fonts["title"].lines(problem.title, 232, 2)
        texts = c.sheets.fonts["alarm"].lines(problem.text, 292, 3)
        await self._empty((View.ALARM, problem.kind, len(titles), len(texts)), "alarm")
        await c.sprite("warning", 14, 12)
        for i, line in enumerate(titles):
            await c.text("title", line, 74, (9 if len(titles) > 1 else 22) + 26 * i, 236)
        for i, line in enumerate(texts):
            await c.text("alarm", line, 14, 70 + 23 * i, 296)
        await c.sprite("dismiss", 14, 144)
        self._areas.append(Area(0, 138, 320, 56, self._dismiss))


@lru_cache(maxsize=1)
def code(text: str) -> list[tuple[int, int, int, int]]:
    """The QR code for ``text`` in few rectangles; the address hardly ever changes."""
    return qr.bars(qr.matrix(text))


def stored_setpoints(v: DisplayValues) -> Setpoints | None:
    if v.temperature_setpoint is None or v.humidity_setpoint is None or v.mode is None:
        return None
    return Setpoints(v.temperature_setpoint, v.humidity_setpoint, v.mode)
