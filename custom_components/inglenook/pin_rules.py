"""What a phone may pin to a screen, and what it takes to be a picture. Plain rules, with nothing
of Home Assistant's in them.

A linked phone is trusted to say what it wants up, and not to say what a file is. So a picture is
looked at before it's unpacked, and drawn again from its pixels or not used.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from io import BytesIO
from typing import Any

from .planner import shown

MOST = 12  # up at once, all the phones together
MOST_BYTES, MOST_SIDE = 180_000, 1600  # of what's sent
MOST_KEPT = 180_000  # of what's drawn, so it always fits in an answer
_MOST_SCANS = 64  # an ordinary one has a dozen at most
_LONGEST_TITLE, _LONGEST_WRITTEN, _MOST_DAYS = 40, 400, 366
NOT_CLEAR, NOT_ALLOWED, FULL, TOO_BIG, NOT_A_PICTURE = "not_clear", "not_allowed", "full", "too_big", "not_a_picture"

_ID = re.compile(r"pin-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_DAY = re.compile(r"\d{4}-\d\d-\d\d", re.ASCII)
_JOINS = "\u200d"  # several little pictures into one


class CannotPin(Exception):
    """Why not, in one word for the app."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Asked:
    id: str
    title: str  # "" for none
    until: str | None  # the last day it's up
    screens: tuple[str, ...]


def is_an_id(said: Any) -> bool:
    return isinstance(said, str) and bool(_ID.fullmatch(said))


def _long(title: str) -> int:
    """How many characters somebody sees, which is how the phone counts them. A family in one
    little picture is five to Python."""
    seen, joined = 0, False
    for each in title:
        seen += not (joined or unicodedata.category(each) in ("Mn", "Me", "Cf") or "\U0001f3fb" <= each <= "\U0001f3ff")
        joined = each == _JOINS
    return seen


def a_put(body: Mapping[str, Any], there: Collection[str], today: date) -> Asked:
    """What it's asking for. `there` is every screen it may choose from."""
    its, title, until, screens = (body.get(key) for key in ("id", "title", "until", "screens"))
    if not is_an_id(its) or not isinstance(title, str | None) or len(title or "") > _LONGEST_WRITTEN or _long(title or "") > _LONGEST_TITLE:
        raise CannotPin(NOT_CLEAR)
    if until is not None and not _is_a_day(until, today):
        raise CannotPin(NOT_CLEAR)
    if screens is None and len(there) == 1:
        screens = list(there)
    if not isinstance(screens, list) or not all(isinstance(each, str) for each in screens) or len(set(screens)) != len(screens):
        raise CannotPin(NOT_CLEAR)
    if not (known := set(screens) & set(there)):
        raise CannotPin(NOT_CLEAR)
    if len(known) < len(screens):
        raise CannotPin(NOT_ALLOWED)  # up on some of them isn't what was asked for
    return Asked(its, shown(title or "", _LONGEST_WRITTEN), until, tuple(screens))


def _is_a_day(said: Any, today: date) -> bool:
    if not isinstance(said, str) or not _DAY.fullmatch(said):
        return False
    try:
        return today <= date.fromisoformat(said) <= today + timedelta(days=_MOST_DAYS)
    except ValueError:  # the 30th of February
        return False


def is_over(until: str | None, today: date) -> bool:
    return until is not None and until < today.isoformat()


def next_down(untils: Iterable[str | None]) -> date | None:
    """The first day that something has to be down by."""
    days = [each for each in untils if each]
    return date.fromisoformat(min(days)) + timedelta(days=1) if days else None


def draw(raw: bytes) -> bytes:
    """A JPEG made from its pixels. Whatever else was in the file is lost: where it was taken, a
    smaller copy, words, or anything hidden after the end. Run where it can take its time."""
    from PIL import Image

    if len(raw) > MOST_BYTES:
        raise CannotPin(TOO_BIG)
    # Each of these goes over every dot again, and a small file can ask for it thousands of times
    if raw.count(b"\xff\xda") > _MOST_SCANS:
        raise CannotPin(NOT_A_PICTURE)
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as sent:
            # What it says it is, before it's unpacked. A few bytes can claim to be enormous
            if max(sent.size) > MOST_SIDE:
                raise CannotPin(TOO_BIG)
            plain = Image.new("RGB", sent.size, "white")
            plain.paste(sent.convert("RGB"))
        for side, quality in ((MOST_SIDE, 88), (MOST_SIDE, 78), (1280, 74), (1024, 68), (800, 60), (480, 50)):
            small = plain.copy()
            small.thumbnail((side, side), Image.Resampling.LANCZOS)
            out = BytesIO()
            small.save(out, "JPEG", quality=quality, optimize=True)
            if out.tell() <= MOST_KEPT:
                return out.getvalue()
    except CannotPin:
        raise
    except Image.DecompressionBombError as err:  # so enormous that it isn't even looked at
        raise CannotPin(TOO_BIG) from err
    except Exception as err:  # noqa: BLE001  a broken file can fail in any way
        raise CannotPin(NOT_A_PICTURE) from err
    raise CannotPin(TOO_BIG)
