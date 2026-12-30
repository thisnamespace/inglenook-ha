"""The letterbox. Two grown-ups' phones pass each other a sealed envelope by way of home, when
they aren't near enough to do it themselves.

Home can't open one, and doesn't know whose it is or what it's about. So they're never shown,
said, counted, logged or written down: they're only in here, and a restart loses them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .link_message import BAD, TOO_BIG, refused, seconds

MOST_PUT, MOST_ASKED, MOST_HELD, MOST_BOX = 32, 64, 64, 1024
MOST_AHEAD = 26 * 60 * 60
_MOST_N = 2**63
_MAILBOX = re.compile(r"[0-9a-f]{32}")
_FIELDS = ("v", "mailbox", "n", "until", "key", "box")
_TEXT = re.compile(r"[A-Za-z0-9_-]*")


@dataclass
class Letterbox:
    _held: dict[str, tuple[str, int, dict[str, Any]]] = field(default_factory=dict, repr=False)  # who put it, until when

    def swap(self, phone: str, body: dict[str, Any], now: float) -> dict[str, Any]:
        """Put some in and collect others, in one go."""
        putting, asking = body.get("put", []), body.get("for", [])
        if not isinstance(putting, list) or not isinstance(asking, list):
            raise refused(BAD)
        if len(putting) > MOST_PUT or len(asking) > MOST_ASKED:
            raise refused(TOO_BIG)
        self.tidy(now)
        good = [each for each in putting if _is_one(each, now)]
        mine = {name for name, (whose, *_rest) in self._held.items() if whose == phone}
        if len(mine | {each["mailbox"] for each in good if self._held.get(each["mailbox"], (phone,))[0] == phone}) > MOST_HELD:
            raise refused(TOO_BIG)
        held = []
        for each in good:
            name, before = each["mailbox"], self._held.get(each["mailbox"])
            if before is None or each["n"] > before[2]["n"]:
                self._held[name] = (phone, seconds(each["until"]) or 0, {key: each[key] for key in _FIELDS})
            elif each["n"] < before[2]["n"]:
                continue
            held.append(name)
        found = [self._held[name][2] for name in dict.fromkeys(each for each in asking if isinstance(each, str)) if name in self._held]
        return {"put": list(dict.fromkeys(held)), "found": found}

    def tidy(self, now: float) -> None:
        self._held = {name: each for name, each in self._held.items() if each[1] > now}

    def forget(self, phone: str) -> None:
        self._held = {name: each for name, each in self._held.items() if each[0] != phone}


def _is_one(each: Any, now: float) -> bool:
    if not isinstance(each, dict) or type(each.get("v")) is not int or each["v"] != 1:
        return False
    until, box, key = seconds(each.get("until")), each.get("box"), each.get("key")
    return (
        isinstance(each.get("mailbox"), str) and bool(_MAILBOX.fullmatch(each["mailbox"]))
        and type(each.get("n")) is int and 0 <= each["n"] <= _MOST_N
        and until is not None and now < until <= now + MOST_AHEAD
        and isinstance(key, str) and len(key) == 43 and bool(_TEXT.fullmatch(key))
        and isinstance(box, str) and len(box) <= MOST_BOX * 4 // 3 + 1 and bool(_TEXT.fullmatch(box))
    )
