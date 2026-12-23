# SPDX-License-Identifier: GPL-3.0-only
"""The encryption of browser push, in a process of its own (``python -m`` this module).

A push service (Apple, Google, Mozilla) passes a message on without being able to read it:

- The message is encrypted for the one browser that asked for it (RFC 8291: a key agreed
  on P-256, then AES-128-GCM, RFC 8188).
- A signed note says who sends (VAPID, RFC 8292), with the key the browser was given when
  it asked for messages. The push service turns everybody else away.

``cryptography`` takes some 13 MB of memory once it is loaded and never gives them back,
a fifth of the whole service, for a message every few days. So the service starts this
module for each message instead: it reads one JSON object from stdin, writes one to stdout
and ends. Nothing secret is on the command line.
"""

import base64
import json
import os
import sys
from typing import Any, Final

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

CURVE: Final = ec.SECP256R1()
RECORD_SIZE: Final = 4096
MAX_PAYLOAD: Final = RECORD_SIZE - 86 - 16 - 1
"""Bytes of a message at most: every push service takes a body of 4096 bytes, of which the
header has 86, the check sum 16 and the end mark 1."""
TOKEN_STEP_S: Final = 6 * 3600


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _load_private(key: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(unb64(key)), CURVE)


def new_keys() -> dict[str, str]:
    private = ec.generate_private_key(CURVE)
    return {
        "private_key": b64(private.private_numbers().private_value.to_bytes(32)),
        "public_key": b64(_public_bytes(private.public_key())),
    }


def authorization(private_key: str, audience: str, subject: str | None, now: float) -> str:
    """The ``Authorization`` header for the push service at ``audience``.

    The same for six hours at a time (a fixed end and a signature without chance): Apple
    wants a token used again, not a new one for every message. It ends 6 to 12 hours from
    now; 24 are allowed.
    """
    private = _load_private(private_key)
    claims: dict[str, Any] = {
        "aud": audience,
        "exp": (int(now) // TOKEN_STEP_S + 2) * TOKEN_STEP_S,
    }
    if subject is not None:
        claims["sub"] = subject
    head, body = (
        b64(json.dumps(part, separators=(",", ":")).encode())
        for part in ({"typ": "JWT", "alg": "ES256"}, claims)
    )
    signed = f"{head}.{body}"
    der = private.sign(signed.encode(), ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = decode_dss_signature(der)
    token = f"{signed}.{b64(r.to_bytes(32) + s.to_bytes(32))}"
    return f"vapid t={token}, k={b64(_public_bytes(private.public_key()))}"


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(
    message: bytes,
    p256dh: str,
    auth: str,
    *,
    sender: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """``message`` as the body for the push service (``Content-Encoding: aes128gcm``).

    ``sender`` and ``salt`` are new for every message; only the test gives them, to
    compare with the example in RFC 8291.
    """
    if len(message) > MAX_PAYLOAD:
        raise ValueError(f"message of {len(message)} bytes, at most {MAX_PAYLOAD}")
    sender = sender or ec.generate_private_key(CURVE)
    salt = salt or os.urandom(16)
    browser = unb64(p256dh)
    own = _public_bytes(sender.public_key())
    shared = sender.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(CURVE, browser)
    )
    secret = _hkdf(unb64(auth), shared, b"WebPush: info\0" + browser + own, 32)
    key = _hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)
    header = salt + RECORD_SIZE.to_bytes(4) + bytes([len(own)]) + own
    return header + AESGCM(key).encrypt(nonce, message + b"\x02", None)


def seal(job: dict[str, Any]) -> list[dict[str, str]]:
    """Header and body for each message of the job (:func:`reifeos.notify.webpush.push`),
    or ``error``: one browser's bad key must not keep the message from the others."""
    sealed = []
    for item in job["messages"]:
        try:
            body = encrypt(item["payload"].encode(), item["p256dh"], item["auth"])
        except ValueError as exc:
            sealed.append({"error": str(exc)})
            continue
        header = authorization(job["private_key"], item["audience"], item["subject"], job["now"])
        sealed.append({"authorization": header, "body": b64(body)})
    return sealed


def main() -> None:
    job = json.load(sys.stdin)
    json.dump(new_keys() if job["task"] == "keys" else seal(job), sys.stdout)


if __name__ == "__main__":
    main()
