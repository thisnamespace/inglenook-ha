"""A pass for one lock, garage door or alarm. It's for one phone, one thing and one act, lasts
15 seconds, and is used up on the first try, right or wrong. So a message that somebody has
held back can't be let go later to open the door.

Kept in memory only, one for each phone. The clock it's given can't be set back.
"""
from __future__ import annotations

import base64
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass

LIFE = 15
MOST_ASKED, ASKED_WITHIN = 10, 60  # nobody taps a door more often than this


@dataclass(frozen=True)
class _Pass:
    thing: str
    act: str
    kind: str
    value: bytes
    until: float


class Passes:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._held: dict[str, _Pass] = {}
        self._asked: dict[str, list[float]] = {}

    def make(self, phone: str, thing: str, act: str, kind: str) -> str | None:
        """None if it has been asked for too often."""
        now = self._clock()
        asked = self._asked[phone] = [at for at in self._asked.get(phone, ()) if now - at < ASKED_WITHIN]
        if len(asked) >= MOST_ASKED:
            return None
        asked.append(now)
        value = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=")
        self._held[phone] = _Pass(thing, act, kind, value, now + LIFE)
        return value.decode()

    def use(self, phone: str, thing: object, act: object, kind: object, given: object) -> bool:
        """Gone before it's looked at, so there's never a second try. `kind` is what the thing
        is now, which has to be what it was."""
        held = self._held.pop(phone, None)
        if held is None or type(given) is not str:
            return False
        right = hmac.compare_digest(held.value, given.encode("utf-8", "replace"))
        return right and self._clock() < held.until and (held.thing, held.act, held.kind) == (thing, act, kind)

    def spend(self, phone: str) -> None:
        """Whatever it holds is gone."""
        self._held.pop(phone, None)

    def drop(self, phone: str) -> None:
        self._held.pop(phone, None)
        self._asked.pop(phone, None)
