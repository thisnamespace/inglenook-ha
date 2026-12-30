"""What a message from a phone has to look like before anything else is done with it, and the
words home says no with.

Plain rules with nothing of Home Assistant's or of any key in them. Everything a stranger on
the network can send gets this far, so it takes nothing on trust: size first, then shape.
"""
from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .home_link import Refused

VERSION = 1
MOST_INSIDE, MOST_BYTES = 256 * 1024, 384 * 1024  # the message, and the envelope round it
MOST_TO_LINK = 8 * 1024
_MOST_BRACKETS = 20  # in an envelope, which needs one
DRIFT = 10 * 60  # seconds a phone's clock and home's may be apart
MOST_COUNT = 2**53 - 1  # the biggest whole number every kind of JSON agrees about

KINDS = ("link", "fridge", "changes", "leave", "things", "control", "ready", "secure", "automations", "steps", "charts", "spoken", "visitors", "logos", "pin", "abilities", "do")

BAD, CLOCK, CODE, NOT_LINKED, OUTSIDE = "bad_message", "clock", "code_ended", "not_linked", "outside"
NOT_ALLOWED, COUNTER, TOO_BIG, OTHER_VERSION, SLOW_DOWN = "not_allowed", "counter", "too_big", "version", "slow_down"
STATUS = {BAD: 400, CLOCK: 400, CODE: 403, NOT_LINKED: 403, OUTSIDE: 403, NOT_ALLOWED: 403, COUNTER: 409, TOO_BIG: 413, OTHER_VERSION: 426, SLOW_DOWN: 429}

_PHONE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def refused(error: str) -> Refused:
    return Refused(error, STATUS[error])


@dataclass(frozen=True)
class Envelope:
    kind: str
    phone: str
    n: int
    t: str  # exactly as it was written, since that's what was signed
    box: str
    sig: str


def read_json(raw: bytes) -> dict[str, Any]:
    """An object, and nothing Python would read that nobody else does."""

    def no(_name: str) -> None:
        raise ValueError

    try:
        found = json.loads(raw, parse_constant=no)
    except (ValueError, RecursionError) as err:  # the last is ten thousand brackets
        raise refused(BAD) from err
    if not isinstance(found, dict):
        raise refused(BAD)
    return found


def a_number(value: Any, most: int = MOST_COUNT) -> bool:
    """A whole one. True is a number to Python."""
    return type(value) is int and 0 <= value <= most


def seconds(text: Any) -> int | None:
    """Since 1970, for a time written the one way both sides write them."""
    if not isinstance(text, str) or not _TIME.fullmatch(text):
        return None
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except (ValueError, OverflowError):  # the 31st of June
        return None


def written(at: float) -> str:
    return datetime.fromtimestamp(int(at), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_a_strangers(raw: bytes, phones: Collection[str]) -> bool:
    """Whether to turn it away unread. Reading a third of a megabyte of brackets takes a while,
    and anybody on the network can send that. A linked phone's has its name in it."""
    return raw.count(b"[") + raw.count(b"{") > _MOST_BRACKETS or not any(each.encode() in raw for each in phones)


def read(raw: bytes, path_kind: str) -> Envelope:
    found = read_json(raw)
    if type(found.get("v")) is not int:
        raise refused(BAD)
    if found["v"] != VERSION:
        raise refused(OTHER_VERSION)
    kind, phone, n, t = (found.get(key) for key in ("kind", "phone", "n", "t"))
    if kind != path_kind or not isinstance(phone, str) or not _PHONE.fullmatch(phone) or not a_number(n) or n < 1 or seconds(t) is None:
        raise refused(BAD)
    if not all(isinstance(found.get(key), str) for key in ("box", "sig")):
        raise refused(BAD)
    return Envelope(kind, phone, n, t, found["box"], found["sig"])


def in_time(t: str, now: float) -> None:
    if abs(now - (seconds(t) or 0)) > DRIFT:
        raise refused(CLOCK)
