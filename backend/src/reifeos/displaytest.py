# SPDX-License-Identifier: GPL-3.0-only
"""``reifeos display``: ask the Nextion display directly, for wiring and testing on the Pi.

It opens the port set in ``[hardware]`` (``display_port``, ``display_baudrate``), finds
the speed like the service does and prints what the display tells about itself. With
``--watch`` it then prints every touch, sleep and wake-up of the display until Ctrl+C,
with what the button does in Pi-Ager's firmware or, with ReifeOS' own firmware, where
it was touched. The pages do not change meanwhile:
that is the service's work. While the service talks to the display, the port is busy
(``sudo systemctl stop reifeos`` first).
"""

import asyncio
import errno
from collections.abc import Callable
from datetime import datetime
from typing import TextIO

from reifeos.display import (
    BUTTONS,
    Action,
    Connection,
    ConnectionFactory,
    GoTo,
    Page,
    firmware_look,
)
from reifeos.display_firmware import CANVAS_PAGE, Look
from reifeos.hardware.nextion import (
    ConnectionFailedError,
    Event,
    EventHandler,
    EventType,
    NextionClient,
    NextionError,
    Touch,
    TouchCoordinate,
)

ACTIONS = {
    Action.LIGHT: "Licht an/aus",
    Action.THEME: "anderes Aussehen (Kühlschrank/Steak)",
    Action.START_STOP: "Regelung starten/anhalten",
    Action.SAVE: "Sollwerte speichern",
}

LOOKS: dict[Look, str] = {
    "reifeos": "ReifeOS",
    "outdated": "ReifeOS (andere Version, bitte neu aufspielen)",
    "pi_ager": "Classic Pi-Ager",
}


def button_text(page: int, button: int) -> str:
    """What button ``button`` on page ``page`` does, as the service handles it."""
    target = BUTTONS.get((page, button))
    if isinstance(target, GoTo):
        return f"zur Seite {int(target.page)} ({target.page.name.lower()})"
    if isinstance(target, Action):
        return ACTIONS[target]
    return "ohne Aufgabe"


def page_text(page: object) -> str:
    if page == CANVAS_PAGE:
        return f"{CANVAS_PAGE} (leer, dort zeichnet ReifeOS)"
    try:
        return f"{int(str(page))} ({Page(int(str(page))).name.lower()})"
    except ValueError:
        return str(page)


def event_text(event: Event) -> str:
    if isinstance(event.data, Touch):
        touch = event.data
        if not touch.touch_event:
            return f"Seite {touch.page_id}, Taste {touch.component_id} losgelassen"
        what = button_text(touch.page_id, touch.component_id)
        return f"Seite {touch.page_id}, Taste {touch.component_id} gedrückt: {what}"
    if isinstance(event.data, TouchCoordinate):
        at = event.data
        what = "Berührt" if at.touch_event else "Losgelassen"
        return f"{what} bei {at.x}, {at.y}"
    texts = {
        EventType.AUTO_SLEEP: "Das Display schläft (nach 60 s ohne Berührung).",
        EventType.AUTO_WAKE: "Das Display ist aufgewacht.",
        EventType.STARTUP: "Das Display ist neu gestartet.",
    }
    return texts.get(event.type, f"Ereignis {event.type.name}")


def failure_hints(exc: ConnectionFailedError, port: str) -> list[str]:
    cause = exc.__cause__
    code = cause.errno if isinstance(cause, OSError) else None
    if code == errno.ENOENT:
        return [
            f"{port} gibt es nicht: ist der UART eingeschaltet (enable_uart=1 in "
            "/boot/firmware/config.txt, siehe docs/test-am-pi.md)?"
        ]
    if code == errno.EBUSY:
        return ["Der Anschluss ist belegt. Läuft der Dienst? Dann: sudo systemctl stop reifeos"]
    if code == errno.EACCES:
        return ["Keine Rechte: der Benutzer braucht die Gruppe dialout."]
    return [
        "Das Display antwortet auf keiner Geschwindigkeit. Bitte prüfen:",
        "  - Strom: 5 V und GND am Display",
        "  - TX des Pi (GPIO 14, Pin 8) an RX des Displays, RX (GPIO 15, Pin 10) an TX",
        "  - in /boot/firmware/config.txt: enable_uart=1 und dtoverlay=miniuart-bt",
        "  - keine Konsole auf der seriellen Schnittstelle (raspi-config, Interface Options)",
    ]


async def show(
    port: str,
    baudrate: int,
    *,
    watch: bool,
    out: TextIO,
    connection_factory: ConnectionFactory | None = None,
    until: asyncio.Event | None = None,
) -> bool:
    """Print what the display says, then its events while ``watch`` (until ``until`` or
    Ctrl+C). ``False`` if there is no display."""
    events: asyncio.Queue[Event] = asyncio.Queue()
    factory: Callable[[EventHandler], Connection] = connection_factory or (
        lambda handler: NextionClient(port, baudrate, on_event=handler)
    )
    client = factory(events.put_nowait)
    try:
        try:
            info = await client.connect()
        except ConnectionFailedError as exc:
            print(f"Kein Display an {port}: {exc}", file=out)
            for line in failure_hints(exc, port):
                print(line, file=out)
            return False
        print(f"Display an {port}, {info.baudrate} Baud", file=out)
        print(f"  Modell:        {info.model or '-'}", file=out)
        print(f"  Version:       {info.firmware or '-'}", file=out)
        print(f"  Seriennummer:  {info.serial_number or '-'}", file=out)
        print(f"  Speicher:      {info.flash_size or '-'} Byte", file=out)
        try:
            print(f"  Firmware:      {LOOKS[await firmware_look(client)]}", file=out)
            page = await client.get("dp")
            print(f"  Seite:         {page_text(page)}", file=out)
        except NextionError as exc:
            print(f"  Seite:         unbekannt ({exc})", file=out)
        if not watch:
            return True
        print("Tasten drücken, Ende mit Ctrl+C. Die Seiten wechseln dabei nicht.", file=out)
        stop = until or asyncio.Event()
        waiting = asyncio.create_task(stop.wait())
        try:
            while not stop.is_set():
                getting = asyncio.create_task(events.get())
                done, _ = await asyncio.wait(
                    {getting, waiting}, return_when=asyncio.FIRST_COMPLETED
                )
                if getting not in done:
                    getting.cancel()
                    break
                at = datetime.now().strftime("%H:%M:%S")
                print(f"{at}  {event_text(getting.result())}", file=out, flush=True)
        finally:
            waiting.cancel()
        return True
    finally:
        client.shutdown()


def run(port: str, baudrate: int, *, watch: bool, out: TextIO) -> bool:
    try:
        return asyncio.run(show(port, baudrate, watch=watch, out=out))
    except KeyboardInterrupt:
        print(file=out)
        return True
