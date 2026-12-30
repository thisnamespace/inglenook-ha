"""How a linked phone and home talk so that nobody between them can read or change it.

Home Assistant is often plain http on the home network, so nothing here leans on the
connection. Every message is sealed to the one it's for and signed by the one it's from:

- **Sealed** with HPKE (RFC 9180), base mode: X25519, HKDF-SHA256, ChaCha20-Poly1305.
- **Signed** with Ed25519, by a second key. One key can't safely do both jobs.
- **Tied to where it belongs.** Six lines say which way it's going, what it is, whose phone,
  its number and when. They go in as HPKE's `info` and are signed too, so a message that's
  moved, renumbered or turned round doesn't open.

`cryptography` has had HPKE since 47. Home Assistant 2026.12 pins 50.0.2. Nothing here is
home-made: this file only says what goes in, in which order.
"""
from __future__ import annotations

import base64

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

_SUITE = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.CHACHA20_POLY1305)
_NAME = "inglenook-home-link/1"
TO_HOME, TO_PHONE = "to-home", "to-phone"


class NotOpened(Exception):
    """It wasn't for us, or wasn't from them, or has been changed. It never says which."""


def header(way: str, kind: str, phone: str, n: int, t: str) -> bytes:
    """What a message is, one thing to a line, exactly as it's written on the outside."""
    lines = [_NAME, way, kind, phone, str(n), t]
    if any("\n" in line for line in lines):
        raise NotOpened  # or two different messages could be written the same way
    return "\n".join(lines).encode()


def to_text(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def from_text(text: object, exactly: int | None = None) -> bytes:
    if not isinstance(text, str) or not text.isascii() or set(text) & set("+/="):
        raise NotOpened
    try:
        raw = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except ValueError as err:
        raise NotOpened from err
    if exactly is not None and len(raw) != exactly:
        raise NotOpened
    return raw


class HomeKeys:
    """Home's own two keys. They're made once, kept in Home Assistant's private storage and
    never leave it."""

    def __init__(self, seal: bytes | None = None, sign: bytes | None = None) -> None:
        self._seal = X25519PrivateKey.from_private_bytes(seal) if seal else X25519PrivateKey.generate()
        self._sign = Ed25519PrivateKey.from_private_bytes(sign) if sign else Ed25519PrivateKey.generate()

    def kept(self) -> dict[str, str]:
        return {"seal": to_text(self._seal.private_bytes_raw()), "sign": to_text(self._sign.private_bytes_raw())}

    @classmethod
    def from_kept(cls, kept: dict[str, str]) -> HomeKeys:
        return cls(from_text(kept["seal"], 32), from_text(kept["sign"], 32))

    @property
    def seal(self) -> bytes:
        return self._seal.public_key().public_bytes_raw()

    @property
    def sign(self) -> bytes:
        return self._sign.public_key().public_bytes_raw()

    def open(self, box: bytes, about: bytes) -> bytes:
        try:
            return _SUITE.decrypt(box, self._seal, info=about)
        except (InvalidTag, ValueError) as err:
            raise NotOpened from err

    def signed(self, box: bytes, about: bytes) -> bytes:
        return self._sign.sign(about + b"\n" + box)


def is_from(key: bytes, signature: bytes, box: bytes, about: bytes) -> None:
    """Raises unless this key signed it."""
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, about + b"\n" + box)
    except (InvalidSignature, ValueError) as err:
        raise NotOpened from err


def seal_to(key: bytes, said: bytes, about: bytes) -> bytes:
    """Only whoever holds the other half of this key can open it, and not whoever sealed it."""
    try:
        return _SUITE.encrypt(said, X25519PublicKey.from_public_bytes(key), info=about)
    except ValueError as err:  # a key that isn't one, such as all noughts
        raise NotOpened from err
