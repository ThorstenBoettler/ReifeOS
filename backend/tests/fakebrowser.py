# SPDX-License-Identifier: GPL-3.0-only
"""A browser that asked for messages, for the tests of browser push: it has the key pair
of its push subscription and reads what ReifeOS sends (RFC 8291, the receiving side)."""

import base64
import hashlib
import hmac
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from reifeos.notify.channels import PushDevice

APPLE = "https://web.push.apple.com"
ORIGIN = "https://reifeos.example.org"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    """HKDF by hand (one block), so the test does not use the same call as the code."""
    extracted = hmac.digest(salt, secret, hashlib.sha256)
    return hmac.digest(extracted, info + b"\x01", hashlib.sha256)[:length]


class FakeBrowser:
    def __init__(self, name: str = "iPhone (App)", private: str | None = None) -> None:
        self.name = name
        self.private = (
            ec.derive_private_key(int.from_bytes(unb64(private)), ec.SECP256R1())
            if private
            else ec.generate_private_key(ec.SECP256R1())
        )
        self.public = self.private.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        self.auth = hashlib.sha256(name.encode()).digest()[:16]

    def subscription(self, path: str = "/abc", service: str = APPLE) -> dict[str, str]:
        """What ``PushSubscription`` has, as the page sends it."""
        return {"endpoint": service + path, "p256dh": b64(self.public), "auth": b64(self.auth)}

    def device(self, path: str = "/abc", service: str = APPLE) -> PushDevice:
        """On the list; ``service`` may be a fake one without TLS, which the API refuses."""
        device = PushDevice.model_validate(
            {"name": self.name, "origin": ORIGIN, **self.subscription(path)}
        )
        return device.model_copy(update={"endpoint": service + path})

    def read(self, body: bytes) -> bytes:
        """What the encrypted ``body`` says; an exception if it is not for this browser."""
        salt, size, length = body[:16], int.from_bytes(body[16:20]), body[20]
        sender, record = body[21 : 21 + length], body[21 + length :]
        assert len(record) <= size
        shared = self.private.exchange(
            ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender)
        )
        secret = _derive(self.auth, shared, b"WebPush: info\0" + self.public + sender, 32)
        key = _derive(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
        nonce = _derive(salt, secret, b"Content-Encoding: nonce\0", 12)
        text = AESGCM(key).decrypt(nonce, record, None).rstrip(b"\0")
        assert text.endswith(b"\x02")  # the last record
        return text[:-1]


def token_of(authorization: str, public_key: str) -> dict[str, Any]:
    """The claims in the ``Authorization`` header, if ``public_key`` signed them; checked as
    a push service does it."""
    scheme, _, rest = authorization.partition(" ")
    fields = dict(part.strip().split("=", 1) for part in rest.split(","))
    assert scheme == "vapid" and fields["k"] == public_key
    signed, _, signature = fields["t"].rpartition(".")
    raw = unb64(signature)
    assert len(raw) == 64
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(public_key))
    der = encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:]))
    try:
        key.verify(der, signed.encode(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise AssertionError("the token is not signed with this key") from None
    head, claims = (json.loads(unb64(part)) for part in signed.split("."))
    assert head == {"typ": "JWT", "alg": "ES256"}
    assert isinstance(claims, dict)
    return claims
