# SPDX-License-Identifier: GPL-3.0-only
"""In the hotspot every web page leads to ReifeOS: a captive portal (step 5.1).

A phone that joins a WLAN asks a known page (``captive.apple.com``,
``connectivitycheck.gstatic.com``...) whether it is online. In the hotspot,
NetworkManager's DNS answers every name with the Pi's address (``deploy/
reifeos-portal-dnsmasq.conf``) and a firewall rule sends port 80 there to the service
(``deploy/reifeos-portal.nft``). Here such a request, for a name that is not the Pi's
address, is sent on to ReifeOS itself. The phone sees that the WLAN wants a login and
shows the page by itself: the setup assistant at the first start, the login later.
"""

from starlette.datastructures import Headers
from starlette.responses import RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from reifeos.helper.network import HOTSPOT_ADDRESS


def asks_elsewhere(scope: Scope) -> bool:
    """A page request that came in over the hotspot for some other name."""
    server = scope.get("server")
    if scope["type"] != "http" or not server or server[0] != HOTSPOT_ADDRESS:
        return False
    if scope["method"] not in ("GET", "HEAD"):
        return False
    host = Headers(scope=scope).get("host", "")
    return host.rsplit(":", 1)[0] != HOTSPOT_ADDRESS


class PortalRedirect:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if asks_elsewhere(scope):
            port = scope["server"][1]
            response = RedirectResponse(
                f"http://{HOTSPOT_ADDRESS}:{port}/",
                status_code=302,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
