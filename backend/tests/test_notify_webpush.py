# SPDX-License-Identifier: GPL-3.0-only
"""Browser push: encryption, the sender's note, sending to several browsers."""

import json
import logging
import subprocess
import sys

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import ValidationError

from fakebrowser import APPLE, FakeBrowser, b64, token_of, unb64
from fakeservers import FakeHttp, HttpRequest
from reifeos.notify import webpush, webpush_crypto
from reifeos.notify.channels import PushDevice, WebPushChannel
from reifeos.notify.routing import Message, message_for
from reifeos.notify.send import SendError

NOW = 1_800_000_000.0
KEYS = webpush_crypto.new_keys()
CHANNEL = WebPushChannel.model_validate(KEYS)
MESSAGE = message_for("temperature_high", "alarm", "15,2 °C, Grenze 12 °C", "schrank", NOW)


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake server is on this machine."""
    monkeypatch.setenv("no_proxy", "127.0.0.1")


# --- the encryption ------------------------------------------------------------------------


def test_encryption_like_the_example_in_rfc_8291() -> None:
    sender = ec.derive_private_key(
        int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), ec.SECP256R1()
    )
    body = webpush_crypto.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        sender=sender,
        salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert b64(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS"
        "6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Q"
        "ulcy4a-fN"
    )


def test_only_the_browser_itself_can_read_a_message() -> None:
    browser, other = FakeBrowser("a"), FakeBrowser("b")
    body = webpush_crypto.encrypt("Käse".encode(), b64(browser.public), b64(browser.auth))
    assert browser.read(body).decode() == "Käse"
    with pytest.raises(InvalidTag):
        other.read(body)
    again = webpush_crypto.encrypt("Käse".encode(), b64(browser.public), b64(browser.auth))
    assert again != body  # a new key and salt every time


def test_the_largest_message_fits_what_push_services_take() -> None:
    browser = FakeBrowser()
    keys = b64(browser.public), b64(browser.auth)
    largest = b"x" * webpush_crypto.MAX_PAYLOAD
    body = webpush_crypto.encrypt(largest, *keys)
    assert len(body) == 4096 and browser.read(body) == largest
    with pytest.raises(ValueError, match="at most 3993"):
        webpush_crypto.encrypt(largest + b"x", *keys)


def test_the_sender_identifies_itself() -> None:
    def header(now: float) -> str:
        return webpush_crypto.authorization(
            KEYS["private_key"], APPLE, "https://reifeos.example.org", now
        )

    claims = token_of(header(NOW), KEYS["public_key"])
    assert claims["aud"] == APPLE and claims["sub"] == "https://reifeos.example.org"
    for later in range(0, 24 * 3600, 1801):
        now = NOW + later
        ends_in = token_of(header(now), KEYS["public_key"])["exp"] - now
        assert 6 * 3600 < ends_in <= 12 * 3600  # at most 24 hours are allowed
    # Apple: not a new token more than once an hour
    assert len({header(NOW + s) for s in range(0, 6 * 3600, 600)}) <= 2
    without = webpush_crypto.authorization(KEYS["private_key"], APPLE, None, NOW)
    assert "sub" not in token_of(without, KEYS["public_key"])


def test_the_service_does_not_load_the_library() -> None:
    """It takes some 13 MB, so it stays in the process that encrypts."""
    code = (
        "import sys, reifeos.service, reifeos.notify.webpush; "
        "sys.exit('cryptography' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


# --- sending ----------------------------------------------------------------------------------


async def test_new_channel_has_a_key_pair_of_its_own() -> None:
    first, second = await webpush.new_channel(), await webpush.new_channel()
    assert first.private_key != second.private_key
    raw = unb64(first.public_key)
    assert len(raw) == 65 and raw[0] == 4  # what pushManager.subscribe wants
    header = webpush_crypto.authorization(first.private_key, APPLE, None, NOW)
    token_of(header, first.public_key)  # the two belong together


async def test_every_browser_gets_its_own_message() -> None:
    phone, laptop = FakeBrowser("iPhone (App)"), FakeBrowser("Mac (Safari)")
    with FakeHttp(lambda request: (201, None)) as service:
        devices = [phone.device("/phone", service.url), laptop.device("/laptop", service.url)]
        result = await webpush.push(CHANNEL, MESSAGE, devices, NOW)
    assert result.delivered == {device.id for device in devices}
    assert not result.gone and not result.problems
    requests = {request.path: request for request in service.requests}
    request = requests["/phone"]
    assert request.method == "POST"
    assert request.headers["content-encoding"] == "aes128gcm"
    assert request.headers["ttl"] == "86400"
    assert request.headers["urgency"] == "high"
    claims = token_of(request.headers["authorization"], CHANNEL.public_key)
    assert claims["aud"] == service.url and claims["sub"] == "https://reifeos.example.org"
    content = json.loads(phone.read(request.body))
    assert content["web_push"] == 8030  # Safari shows it without the service worker
    shown = content["notification"]
    assert shown["title"] == "Temperatur zu hoch"
    assert shown["body"].startswith("15,2 °C, Grenze 12 °C\n")
    assert shown["body"].endswith(" · schrank")
    assert shown["navigate"] == "https://reifeos.example.org/events"
    assert shown["tag"] == MESSAGE.key
    assert json.loads(laptop.read(requests["/laptop"].body)) == content
    # the push service cannot read along
    assert b"Temperatur" not in request.body


async def test_no_browser_no_message() -> None:
    assert await webpush.push(CHANNEL, MESSAGE, []) == webpush.PushResult()


async def test_a_long_text_still_fits() -> None:
    browser = FakeBrowser()
    long = message_for("task_crashed", "warning", "\N{CHEESE WEDGE}" * 5000, "schrank", NOW)
    with FakeHttp(lambda request: (201, None)) as service:
        await webpush.push(CHANNEL, long, [browser.device(service=service.url)])
    [request] = service.requests
    assert len(request.body) <= 4096
    assert "…" in json.loads(browser.read(request.body))["notification"]["body"]


async def test_info_need_not_wake_the_phone() -> None:
    info = message_for("program_phase", "info", "Phase 2", "schrank", NOW)
    with FakeHttp(lambda request: (201, None)) as service:
        await webpush.push(CHANNEL, info, [FakeBrowser().device(service=service.url)])
    assert service.requests[0].headers["urgency"] == "normal"


def answers(request: HttpRequest) -> tuple[int, object]:
    return {
        "/ok": (201, None),
        "/gone": (410, {"reason": "Unregistered"}),
        "/unknown": (404, None),
        "/clock": (403, {"reason": "BadJwtToken"}),
        "/busy": (503, None),
    }[request.path]


async def test_what_the_push_service_answers(caplog: pytest.LogCaptureFixture) -> None:
    with FakeHttp(answers) as service:
        devices = {
            path: FakeBrowser(path).device(path, service.url)
            for path in ("/ok", "/gone", "/unknown", "/clock", "/busy")
        }
        result = await webpush.push(CHANNEL, MESSAGE, list(devices.values()))
    assert result.delivered == {devices["/ok"].id}
    assert result.gone == {devices["/gone"].id, devices["/unknown"].id}
    assert result.problems == {
        devices["/clock"].id: ("127.0.0.1 meldet 403: BadJwtToken (stimmt die Uhrzeit des Pi?)"),
        devices["/busy"].id: "127.0.0.1 meldet 503: unbekannter Fehler",
    }


async def test_one_bad_browser_does_not_stop_the_others() -> None:
    with FakeHttp(lambda request: (201, None)) as service:
        good = FakeBrowser("a").device("/a", service.url)
        off_curve = b64(b"\x04" + bytes(64))
        bad = FakeBrowser("b").device("/b", service.url).model_copy(update={"p256dh": off_curve})
        nowhere = FakeBrowser("c").device("/c", "http://127.0.0.1:9")
        result = await webpush.push(CHANNEL, MESSAGE, [bad, nowhere, good])
    assert result.delivered == {good.id}
    assert "bitte neu einschalten" in result.problems[bad.id]
    assert "nicht erreichbar" in result.problems[nowhere.id]


async def test_a_failure_in_the_other_process_is_named(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(SendError, match="gescheitert, siehe Protokoll"):
        await webpush.push(
            CHANNEL.model_copy(update={"private_key": ""}), MESSAGE, [FakeBrowser().device()]
        )
    [record] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert "ValueError" in record.getMessage()

    monkeypatch.setattr(webpush, "CRYPTO_TIMEOUT_S", 0.0)
    with pytest.raises(SendError, match="zu lange"):
        await webpush.new_channel()

    monkeypatch.setattr(sys, "executable", "/nirgends/python")
    with pytest.raises(SendError, match="startet nicht"):
        await webpush.new_channel()


# --- the list of browsers ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"endpoint": "http://web.push.apple.com/x"}, "endpoint"),
        ({"endpoint": "https://web.push.apple.com"}, "endpoint"),
        ({"p256dh": "abc"}, "P-256"),
        ({"auth": "abc"}, "16 Bytes"),
        ({"origin": "https://reifeos.example.org/seite"}, "origin"),
        ({"origin": "javascript:alert(1)"}, "origin"),
        ({"name": "  "}, "name"),
    ],
)
def test_only_a_whole_subscription(change: dict[str, str], reason: str) -> None:
    good = FakeBrowser().device().model_dump()
    PushDevice.model_validate(good)
    with pytest.raises(ValidationError, match=reason):
        PushDevice.model_validate(good | change)


@pytest.mark.parametrize(
    ("host", "name"),
    [
        ("web.push.apple.com", "Apple"),
        ("fcm.googleapis.com", "Google"),
        ("updates.push.services.mozilla.com", "Mozilla"),
        ("wns2-db5p.notify.windows.com", "Microsoft"),
        ("push.example.org", "push.example.org"),
        ("notapple.com", "notapple.com"),
    ],
)
def test_who_passes_the_message_on(host: str, name: str) -> None:
    assert FakeBrowser().device(service=f"https://{host}").service == name


def test_the_list_shows_nothing_to_send_with() -> None:
    device = FakeBrowser().device().model_copy(update={"added": NOW})
    shown = CHANNEL.model_copy(update={"devices": [device]}).masked()
    assert shown == {
        "devices": [{"id": device.id, "name": "iPhone (App)", "service": "Apple", "added": NOW}]
    }


def test_the_text_of_a_message() -> None:
    assert isinstance(MESSAGE, Message)
    text = webpush.payload(MESSAGE, FakeBrowser().device())
    assert "°C" in text  # not \u00b0: the place is limited
