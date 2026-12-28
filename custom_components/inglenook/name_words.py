"""Finds a likely name in what a home has called its rooms and calendars."""
from __future__ import annotations

import re

_ORDINARY = frozenset(
    "everyone everybody family home house work school nursery college uni university office personal private shared"
    " birthday birthdays holiday holidays anniversaries bin bins recycling dinner dinners meal meals food menu tea lunch"
    " chore chores job jobs task tasks sport sports football rugby cricket gym club clubs garden cleaning appointments"
    " reminders events calendar main new test kids children guest guests spare master main living dining bed bath play"
    " boys girls mens womens ladies men's women's drivers travel trips tv weather moon todo music".split()
)
_ROOM = re.compile(r"^([^\W\d_]{2,}?)(?:['\u2019]s|s['\u2019]?) (?:bed ?|play ?|bath ?)?room$", re.IGNORECASE)
_THEIRS = re.compile(r"^([^\W\d_]{2,})['\u2019]s\b", re.IGNORECASE)


def from_a_room(room: str) -> str | None:
    """"Pip's bedroom" and "Pips room" are both Pip's."""
    match = _ROOM.match(room.strip())
    return _name(match[1]) if match else None


def from_a_calendar(calendar: str) -> str | None:
    """"Ella" and "Ella's clubs", but not "Dinners"."""
    match = _THEIRS.match(calendar.strip())
    if match:
        return _name(match[1])
    return _name(calendar.strip()) if re.fullmatch(r"[^\W\d_]{2,}", calendar.strip()) else None


def _name(word: str) -> str | None:
    said = word.casefold()
    return None if said in _ORDINARY or f"{said}s" in _ORDINARY or f"{said}'s" in _ORDINARY else word
