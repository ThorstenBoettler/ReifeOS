# SPDX-License-Identifier: GPL-3.0-only
"""Access data of the messages and MQTT, and a test message per channel (step 3.4).

The access data live in their own file that only the service can read, not in the
database (:mod:`reifeos.notify.credentials`). Once stored, a password, token or key is
never shown again: the answer has ``"***"`` in its place, and ``"***"`` sent back keeps
the stored one, so a form can send every field. Which events go to which channel is a
setting like the others: ``notifications`` in ``/api/settings``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel

from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.notify.channels import (
    CHANNEL_NAMES,
    Channel,
    ChannelConfig,
    EmailChannel,
    MqttChannel,
    OpenWaChannel,
    PushoverChannel,
    TelegramChannel,
)
from reifeos.notify.credentials import CredentialsError
from reifeos.notify.notifier import NotConfiguredError, Notifier
from reifeos.notify.routing import EVENT_TITLES
from reifeos.notify.send import SendError

router = APIRouter(prefix="/api/notifications", tags=["Benachrichtigungen"], responses=RESPONSES)

NOT_RUNNING = "Die Benachrichtigungen laufen nicht."


def get_notifier(cabinet: CabinetDep) -> Notifier:
    if cabinet.notifier is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_RUNNING)
    return cabinet.notifier


NotifierDep = Annotated[Notifier, Depends(get_notifier)]


class NotificationsOut(BaseModel):
    channels: dict[Channel, dict[str, Any] | None]
    """Access data per channel, secrets as ``"***"``; ``null``: not set up."""
    names: dict[Channel, str]
    """The channels by their German names."""
    events: dict[str, str]
    """The events that can go to a channel (``notifications`` in ``/api/settings``)."""
    mqtt_connected: bool | None
    """The service is connected to the broker; ``null`` without one set up."""


def _out(notifier: Notifier) -> NotificationsOut:
    channels = {}
    for channel in Channel:
        config = notifier.channels.get(channel)
        channels[channel] = config.masked() if config is not None else None
    return NotificationsOut(
        channels=channels,
        names=dict(CHANNEL_NAMES),
        events=dict(EVENT_TITLES),
        mqtt_connected=notifier.mqtt_connected,
    )


@router.get("", summary="Eingerichtete Kanäle, ohne Passwörter")
async def get_notifications(notifier: NotifierDep) -> NotificationsOut:
    return _out(notifier)


async def _configure(notifier: Notifier, channel: Channel, body: ChannelConfig) -> dict[str, Any]:
    try:
        stored = await notifier.configure(channel, body)
    except ValueError as exc:
        raise problem(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    assert stored is not None
    return stored.masked()


FILE_FAILED: dict[int | str, dict[str, Any]] = {
    500: {"description": "Die Datei mit den Zugangsdaten lässt sich nicht schreiben."}
}
PUT_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"description": "Ein Wert ist ungültig, oder „***“ ohne gespeicherten Wert."},
    **FILE_FAILED,
}
PUT_TEXT = (
    "Ersetzt die Zugangsdaten des Kanals; „***“ behält ein gespeichertes Geheimnis. Der "
    "Dienst nimmt sie sofort."
)


@router.put(
    "/email", summary="E-Mail einrichten oder ändern", description=PUT_TEXT, responses=PUT_RESPONSES
)
async def put_email(body: EmailChannel, notifier: NotifierDep) -> dict[str, Any]:
    return await _configure(notifier, Channel.EMAIL, body)


@router.put(
    "/pushover",
    summary="Pushover einrichten oder ändern",
    description=PUT_TEXT,
    responses=PUT_RESPONSES,
)
async def put_pushover(body: PushoverChannel, notifier: NotifierDep) -> dict[str, Any]:
    return await _configure(notifier, Channel.PUSHOVER, body)


@router.put(
    "/telegram",
    summary="Telegram einrichten oder ändern",
    description=PUT_TEXT,
    responses=PUT_RESPONSES,
)
async def put_telegram(body: TelegramChannel, notifier: NotifierDep) -> dict[str, Any]:
    return await _configure(notifier, Channel.TELEGRAM, body)


@router.put(
    "/openwa",
    summary="WhatsApp (OpenWA) einrichten oder ändern",
    description=PUT_TEXT,
    responses=PUT_RESPONSES,
)
async def put_openwa(body: OpenWaChannel, notifier: NotifierDep) -> dict[str, Any]:
    return await _configure(notifier, Channel.OPENWA, body)


@router.put(
    "/mqtt", summary="MQTT einrichten oder ändern", description=PUT_TEXT, responses=PUT_RESPONSES
)
async def put_mqtt(body: MqttChannel, notifier: NotifierDep) -> dict[str, Any]:
    return await _configure(notifier, Channel.MQTT, body)


@router.delete(
    "/{channel}",
    summary="Kanal entfernen",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=FILE_FAILED,
)
async def delete_channel(channel: Channel, notifier: NotifierDep) -> Response:
    try:
        await notifier.configure(channel, None)
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{channel}/test",
    summary="Testnachricht schicken",
    description="Schickt sofort eine Testnachricht über den Kanal, ohne Wiederholung, und "
    "wartet, bis der Server sie angenommen hat (bei MQTT: bestätigt, unter "
    "`<prefix>/test`).",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        409: {"description": "Der Kanal ist nicht eingerichtet."},
        502: {"description": "Der Server hat die Nachricht nicht angenommen; detail sagt warum."},
    },
)
async def test_channel(channel: Channel, notifier: NotifierDep) -> Response:
    try:
        await notifier.test(channel)
    except NotConfiguredError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    except SendError as exc:
        raise problem(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
