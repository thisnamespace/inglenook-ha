"""One pretend phone: its keys, and how it writes to home and reads the answer.

This is the app's half of the home link, version 1, in as few lines as it takes. It shares no
code with the integration, so if the two agree it's because both follow the same contract. It
needs only Python and `cryptography` 47 or later.

Nothing here goes on the network: `write` gives the bytes to post, and `read` takes what came back.
"""
from __future__ import annotations

import base64
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

SUITE = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.CHACHA20_POLY1305)
PATH = "/api/inglenook/phone/"


class HomeSaidNo(Exception):
    """A refusal. It isn't signed, so take no lasting notice of it: anybody could have sent it."""

    def __init__(self, status: int, said: dict[str, Any]) -> None:
        super().__init__(said.get("error", status))
        self.status, self.why, self.said = status, said.get("error"), said


class NotFromHome(Exception):
    """Something answered, and it can't be shown to be home."""


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def un64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def when(at: float | None = None) -> str:
    return datetime.fromtimestamp(int(time.time() if at is None else at), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def header(way: str, kind: str, phone: str, n: int, t: str) -> bytes:
    return "\n".join(["inglenook-home-link/1", way, kind, phone, str(n), t]).encode()


def read_code(text: str) -> dict[str, Any]:
    code = json.loads(text)
    if code.get("inglenook") != "home-link" or code.get("v") != 1:
        raise ValueError("That isn't a code from Inglenook at home")
    return code


class Phone:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file
        self.kept: dict[str, Any] = json.loads(file.read_text()) if file and file.exists() else {}

    @property
    def linked(self) -> bool:
        return self.kept.get("linked", False)

    def save(self) -> None:
        if self.file:
            self.file.parent.mkdir(mode=0o700, exist_ok=True)
            self.file.touch(mode=0o600)
            self.file.write_text(json.dumps(self.kept))

    def begin(self, code: dict[str, Any]) -> None:
        """New keys, and a new name for this phone, for each link."""
        self.kept = {
            "phone": str(uuid.uuid4()), "n": 0, "since": 0, "home": {key: code[key] for key in ("name", "address", "seal", "sign")}, "code": code["code"],
            "seal": b64(X25519PrivateKey.generate().private_bytes_raw()), "sign": b64(Ed25519PrivateKey.generate().private_bytes_raw()),
        }
        self.save()

    def link_body(self, name: str) -> dict[str, Any]:
        seal, sign = X25519PrivateKey.from_private_bytes(un64(self.kept["seal"])), Ed25519PrivateKey.from_private_bytes(un64(self.kept["sign"]))
        return {"code": self.kept["code"], "phone_name": name, "seal": b64(seal.public_key().public_bytes_raw()), "sign": b64(sign.public_key().public_bytes_raw())}

    def key(self, which: str) -> Any:
        return X25519PrivateKey.from_private_bytes(un64(self.kept["seal"])) if which == "seal" else Ed25519PrivateKey.from_private_bytes(un64(self.kept["sign"]))

    def open_said(self, each: dict[str, Any]) -> dict[str, Any]:
        """One question asked aloud, and its answer. It's sealed to this phone inside the answer."""
        about = header("to-phone", "said", self.kept["phone"], each["id"], each["at"])
        return {"at": each["at"], **json.loads(SUITE.decrypt(un64(each["box"]), self.key("seal"), info=about))}

    def write(self, kind: str, body: dict[str, Any], *, n: int | None = None, t: str | None = None) -> bytes:
        self.kept["n"] = self.kept["n"] + 1 if n is None else n
        self.save()  # before it's sent
        n, t = self.kept["n"], t or when()
        about = header("to-home", kind, self.kept["phone"], n, t)
        box = SUITE.encrypt(json.dumps(body, ensure_ascii=False).encode(), X25519PublicKey.from_public_bytes(un64(self.kept["home"]["seal"])), info=about)
        sig = Ed25519PrivateKey.from_private_bytes(un64(self.kept["sign"])).sign(about + b"\n" + box)
        return json.dumps({"v": 1, "kind": kind, "phone": self.kept["phone"], "n": n, "t": t, "box": b64(box), "sig": b64(sig)}).encode()

    def read(self, kind: str, status: int, came: bytes) -> dict[str, Any]:
        try:
            said = json.loads(came)
        except ValueError as err:
            raise NotFromHome from err
        if status != 200:
            raise HomeSaidNo(status, said)
        try:
            if (said["kind"], said["phone"], said["n"]) != (kind, self.kept["phone"], self.kept["n"]):
                raise NotFromHome  # an answer to something else
            about, box = header("to-phone", kind, said["phone"], said["n"], said["t"]), un64(said["box"])
            Ed25519PublicKey.from_public_bytes(un64(self.kept["home"]["sign"])).verify(un64(said["sig"]), about + b"\n" + box)
            return json.loads(SUITE.decrypt(box, X25519PrivateKey.from_private_bytes(un64(self.kept["seal"])), info=about))
        except NotFromHome:
            raise
        except Exception as err:  # noqa: BLE001  whatever's wrong with it, it isn't home's
            raise NotFromHome from err
