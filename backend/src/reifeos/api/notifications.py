# SPDX-License-Identifier: GPL-3.0-only
"""Access data of the messages and MQTT, and a test message per channel (step 3.4).

The access data live in their own file that only the service can read, not in the
database (:mod:`reifeos.notify.credentials`). Once stored, a password, token or key is
never shown again: the answer has ``"***"`` in its place, and ``"***"`` sent back keeps
the stored one, so a form can send every field. Which events go to which channel is a
setting like the others: ``notifications`` in ``/api/settings``.

Browser push has no access data to type in: each browser puts itself on the list
(``/api/notifications/webpush/devices``), with the key from ``.../webpush/key``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from pydantic import BaseModel

from reifeos.api.common import RESPONSES, CabinetDep, problem
from reifeos.notify.channels import (
    CHANNEL_NAMES,
    Channel,
    ChannelConfig,
    EmailChannel,
    MqttChannel,
    OpenWaChannel,
    Origin,
    PushDevice,
    PushDeviceName,
    PushoverChannel,
    PushSubscription,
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


# --- browser push ----------------------------------------------------------------------------


class PushKeyOut(BaseModel):
    public_key: str
    """For ``applicationServerKey`` in ``pushManager.subscribe``, base64url."""


class PushDeviceIn(PushSubscription):
    name: PushDeviceName
    origin: Origin


class PushDeviceOut(BaseModel):
    id: str
    """The first 16 characters of the SHA-256 of the endpoint, in hex: the browser knows
    itself by it."""
    name: str
    service: str
    """Who passes the messages on: Apple, Google, Mozilla, Microsoft."""
    added: float


def _device_out(device: PushDevice) -> PushDeviceOut:
    return PushDeviceOut(id=device.id, name=device.name, service=device.service, added=device.added)


DeviceId = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]
UNKNOWN_DEVICE = "Dieses Gerät ist nicht in der Liste."
UNKNOWN_RESPONSE: dict[int | str, dict[str, Any]] = {404: {"description": UNKNOWN_DEVICE}}


@router.post(
    "/webpush/key",
    summary="Schlüssel für Browser-Push holen",
    description="Der öffentliche Schlüssel, mit dem ein Browser Nachrichten von diesem "
    "ReifeOS bestellt. Beim ersten Mal legt der Dienst das Schlüsselpaar an.",
    responses=FILE_FAILED,
)
async def push_key(notifier: NotifierDep) -> PushKeyOut:
    try:
        return PushKeyOut(public_key=await notifier.push_key())
    except (CredentialsError, SendError) as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None


@router.post(
    "/webpush/devices",
    summary="Browser-Push auf einem Gerät einschalten",
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "Noch kein Schlüssel geholt, oder die Liste ist voll."},
        **PUT_RESPONSES,
    },
)
async def add_device(body: PushDeviceIn, notifier: NotifierDep) -> PushDeviceOut:
    try:
        return _device_out(await notifier.add_device(PushDevice(**body.model_dump())))
    except ValueError as exc:
        raise problem(status.HTTP_409_CONFLICT, str(exc)) from None
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None


@router.put(
    "/webpush/devices/{device_id}",
    summary="Neue Adresse eines Geräts eintragen",
    description="Der Browser hat seine bisherige Adresse durch eine neue ersetzt "
    "(`pushsubscriptionchange` im Service Worker).",
    responses={**UNKNOWN_RESPONSE, **FILE_FAILED},
)
async def renew_device(
    device_id: DeviceId, body: PushSubscription, notifier: NotifierDep
) -> PushDeviceOut:
    try:
        device = await notifier.renew_device(device_id, body)
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    if device is None:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN_DEVICE)
    return _device_out(device)


@router.delete(
    "/webpush/devices/{device_id}",
    summary="Browser-Push auf einem Gerät ausschalten",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**UNKNOWN_RESPONSE, **FILE_FAILED},
)
async def remove_device(device_id: DeviceId, notifier: NotifierDep) -> Response:
    try:
        known = await notifier.remove_device(device_id)
    except CredentialsError as exc:
        raise problem(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    if not known:
        raise problem(status.HTTP_404_NOT_FOUND, UNKNOWN_DEVICE)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- every channel ---------------------------------------------------------------------------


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
