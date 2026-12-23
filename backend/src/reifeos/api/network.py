# SPDX-License-Identifier: GPL-3.0-only
"""WLAN and hotspot (step 3.5), done by the system helper through NetworkManager.

Switching the WLAN or the hotspot cuts the browser's connection when it comes over
WLAN, so those endpoints answer ``202`` first and the Pi switches a second later. If the
new WLAN or the hotspot does not come up within 45 s, the one before comes back; the
result is ``last_change`` in ``GET /api/system/network``.
"""

from typing import Any

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from reifeos.api.auth import Context
from reifeos.api.common import HELPER_RESPONSES, HelperDep, ask, checked
from reifeos.helper import checks

router = APIRouter(prefix="/api/system/network", tags=["System"], responses=HELPER_RESPONSES)

SWITCH_TEXT = (
    "Antwortet sofort mit 202, umgeschaltet wird eine Sekunde später. Kommt das neue Netz "
    "nicht binnen 45 s, kommt das vorige zurück; das Ergebnis steht dann unter "
    "`last_change` in `GET /api/system/network`."
)


class WifiState(BaseModel):
    device: str
    state: str
    """NetworkManager's state: ``connected``, ``disconnected``, ``unavailable``..."""
    connection: str
    """The profile in use, ``""`` without one (or while the hotspot runs)."""
    ssid: str
    signal: int | None
    """0 to 100."""
    addresses: list[str]
    country: str | None
    """The WLAN country (``DE``)."""


class HotspotState(BaseModel):
    configured: bool
    """A hotspot with name and password is set up (``ssid``)."""
    active: bool
    """A hotspot runs: the one set up, or the open one of the first start (``open``)."""
    ssid: str | None
    """The name of the hotspot set up; ``null``: none."""
    address: str
    """Where the Pi is in its hotspot: ``10.42.0.1``."""
    open: bool = False
    """The open hotspot of the first start („ReifeOS-Einrichtung“) runs."""
    clients: int | None = 0
    """Phones and PCs in the hotspot; ``null``: unknown."""


class EthernetState(BaseModel):
    device: str
    state: str
    addresses: list[str]


class SavedWifi(BaseModel):
    name: str
    ssid: str
    autoconnect: bool
    priority: int
    active: bool
    reifeos: bool
    """The WLAN chosen in ReifeOS (profile ``reifeos-wlan``)."""


class NetworkChange(BaseModel):
    action: str
    """``wifi`` or ``hotspot``."""
    target: str
    ok: bool
    message: str
    at: int


class NetworkStatus(BaseModel):
    wifi: WifiState | None
    """``null``: the Pi has no WLAN."""
    hotspot: HotspotState
    ethernet: list[EthernetState]
    saved: list[SavedWifi]
    """The WLANs the Pi knows (not the hotspot)."""
    last_change: NetworkChange | None
    """How the last switch went (since the last restart of the Pi)."""


class WifiNetwork(BaseModel):
    ssid: str
    signal: int
    channel: int | None
    security: str | None
    """``WPA2``, ``WPA1 WPA2``...; ``null``: open."""
    in_use: bool


class WifiIn(BaseModel):
    ssid: str
    password: str
    """8 to 63 characters, or the key as 64 hexadecimal digits."""
    country: str = "DE"
    hidden: bool = False
    """The WLAN does not show its name."""


class HotspotIn(BaseModel):
    ssid: str
    password: str


class HotspotOut(BaseModel):
    ssid: str
    active: bool


class Switching(BaseModel):
    switching: bool
    """``false``: it already was so, nothing changes."""
    address: str | None = None


@router.get("", summary="WLAN, Hotspot und Netzwerk")
async def get_network(helper: HelperDep) -> NetworkStatus:
    return NetworkStatus.model_validate(await ask(helper, "network.status"))


@router.post(
    "/scan",
    summary="Nach WLANs suchen",
    description=(
        "Dauert einige Sekunden. Während der Hotspot läuft, kann der Pi nicht suchen: Dann "
        "kommt die letzte Suche von vorher, ohne eine gibt es 409."
    ),
)
async def scan(helper: HelperDep) -> list[WifiNetwork]:
    return [WifiNetwork.model_validate(n) for n in await ask(helper, "wifi.scan")]


@router.put(
    "/wifi",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Mit einem WLAN verbinden",
    description="Das Passwort wird nie wieder angezeigt. " + SWITCH_TEXT,
)
async def put_wifi(body: WifiIn, helper: HelperDep, ctx: Context) -> Switching:
    args: dict[str, Any] = {
        "ssid": checked(checks.ssid, body.ssid),
        "password": checked(checks.wifi_password, body.password),
        "country": checked(checks.country, body.country),
        "hidden": body.hidden,
    }
    result = await ask(helper, "wifi.connect", args)
    await ctx.events.emit("network_changed", "info", f"WLAN „{body.ssid}“ gewählt (im Browser).")
    return Switching(switching=bool(result.get("switching")))


@router.delete(
    "/wifi/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Ein gespeichertes WLAN vergessen",
    description="Nicht das, über das der Pi gerade verbunden ist (409).",
)
async def delete_wifi(name: str, helper: HelperDep, ctx: Context) -> Response:
    await ask(helper, "wifi.forget", {"name": checked(checks.connection_name, name)})
    await ctx.events.emit("network_changed", "info", f"WLAN „{name}“ vergessen (im Browser).")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/hotspot",
    summary="Hotspot einrichten oder ändern",
    description=(
        "Name und Passwort des eigenen WLANs des Pi. Läuft der Hotspot, gilt beides sofort. "
        "Eingeschaltet wird er mit `POST .../hotspot/start`."
    ),
)
async def put_hotspot(body: HotspotIn, helper: HelperDep, ctx: Context) -> HotspotOut:
    args = {
        "ssid": checked(checks.ssid, body.ssid),
        "password": checked(checks.wifi_password, body.password),
    }
    result = await ask(helper, "hotspot.configure", args)
    await ctx.events.emit(
        "network_changed", "info", f"Hotspot „{body.ssid}“ eingerichtet (im Browser)."
    )
    return HotspotOut.model_validate(result)


@router.post(
    "/hotspot/start",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Hotspot einschalten",
    description=(
        "Der Pi verlässt dafür sein WLAN und ist unter 10.42.0.1 im Hotspot zu erreichen. "
        "Nach einem Neustart ist wieder das normale WLAN da, ebenso, wenn 5 Minuten niemand "
        "im Hotspot ist und der Pi ein WLAN kennt. " + SWITCH_TEXT
    ),
)
async def start_hotspot(helper: HelperDep, ctx: Context) -> Switching:
    result = await ask(helper, "hotspot.start")
    if result.get("switching"):
        await ctx.events.emit("network_changed", "info", "Hotspot eingeschaltet (im Browser).")
    return Switching.model_validate(result)


@router.post(
    "/hotspot/stop",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Hotspot ausschalten",
    description="Der Pi geht zurück in sein WLAN.",
)
async def stop_hotspot(helper: HelperDep, ctx: Context) -> Switching:
    result = await ask(helper, "hotspot.stop")
    if result.get("switching"):
        await ctx.events.emit("network_changed", "info", "Hotspot ausgeschaltet (im Browser).")
    return Switching.model_validate(result)
