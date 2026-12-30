"""What an automation from a linked phone may say, and when it's due. Plain rules, with nothing
of Home Assistant's in them.

It's data: a time, the sun or who's in, and up to ten plain changes. Anything else in it, even
a field nobody knows, and it's refused. None of its text is ever put in a template.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any

from .home_acts import ACTS, is_plain, meant
from .home_link import PLAIN

MOST, MOST_CHANGES = 30, 10
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
TIME, SUN, HOME = "time", "sun", "home"

_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_THING = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_FURTHEST = 120  # minutes before or after the sun
_LATE = timedelta(minutes=2)


def is_a_thing(value: object) -> bool:
    return type(value) is str and len(value) <= 64 and _THING.fullmatch(value) is not None


def change(value: object, *, strictly: bool = False) -> tuple[str, str, Any] | None:
    """One change, as its thing, its act and what to change it to."""
    if type(value) is not dict or strictly and not {"thing", "act"} <= set(value) <= {"thing", "act", "to"}:
        return None
    thing, act = value.get("thing"), value.get("act")
    if not is_a_thing(thing) or type(act) is not str or "to" in value and value["to"] is None:
        return None
    try:
        return thing, act, meant(act, value.get("to"))
    except ValueError:
        return None


def checked(sent: object) -> dict[str, Any] | None:
    """A copy of it with nothing in it that isn't known, or None."""
    if type(sent) is not dict or not {"id", "when", "do"} <= set(sent) <= {"id", "when", "do", "paused"}:
        return None
    who, do, paused = sent["id"], sent["do"], sent.get("paused", False)
    if type(who) is not str or _ID.fullmatch(who) is None or type(paused) is not bool or (when := _when(sent["when"])) is None:
        return None
    if type(do) is not list or not 1 <= len(do) <= MOST_CHANGES:
        return None
    for each in do:
        # Which kind it is comes later, from the home. An act that no plain thing has can't be right
        if (found := change(each, strictly=True)) is None or not any(is_plain(kind, found[1]) for kind in PLAIN & set(ACTS)):
            return None
    return {"id": who, "when": when, "do": [dict(each) for each in do], "paused": paused}


def _when(sent: object) -> dict[str, Any] | None:
    if type(sent) is not dict or type(sent.get("type")) is not str or type(days := sent.get("days")) is not list:
        return None
    if any(type(day) is not str or day not in DAYS for day in days) or len(set(days)) != len(days):
        return None
    kind, fields, event = sent["type"], set(sent) - {"type", "days"}, sent.get("event")
    if kind == TIME:
        right = fields == {"at"} and type(sent["at"]) is str and _CLOCK.fullmatch(sent["at"]) is not None
    elif kind == SUN:
        right = fields == {"event", "offset"} and event in ("sunset", "sunrise") if type(event) is str else False
        right = right and type(sent["offset"]) is int and abs(sent["offset"]) <= _FURTHEST
    else:
        right = kind == HOME and fields == {"event"} and type(event) is str and event in ("first_in", "last_out") and not days
    return {**sent, "days": list(days)} if right else None


def next_time(when: dict[str, Any], now: datetime, zone: tzinfo, sun: Callable[[str, date], datetime | None]) -> datetime | None:
    """When it's next due, after now. None if that isn't in the next week or so.

    By the clock on the wall. A time in the hour that's skipped in spring runs once, an hour
    later by that clock. One in the hour that comes twice in autumn runs the first time only."""
    if when["type"] == HOME:
        return None
    today = now.astimezone(zone).date()
    for ahead in range(-1, 9):
        day = today + timedelta(days=ahead)
        if when["days"] and DAYS[day.weekday()] not in when["days"]:
            continue
        if when["type"] == TIME:
            due = datetime.combine(day, time.fromisoformat(when["at"]), tzinfo=zone).astimezone(timezone.utc)
        elif (at := sun(when["event"], day)) is None:
            continue
        else:
            due = at.astimezone(timezone.utc) + timedelta(minutes=when["offset"])
        if due > now:
            return due
    return None


def in_time(due: datetime, now: datetime) -> bool:
    """One whose moment passed while the home was off or asleep is missed, and not run late."""
    return timedelta(0) <= now - due < _LATE


# --- who's in -----------------------------------------------------------------

IN, OUT, UNSURE = "in", "out", "unsure"
_QUIET = timedelta(hours=24)  # a phone that hasn't been heard from in this long could be anywhere


def where(state: str | None, heard: timedelta, tracked: bool) -> str:
    """Whether somebody is in, going by whatever reports where they are."""
    if not tracked or state in (None, "", "unknown", "unavailable"):
        return UNSURE
    if state == "home":
        return IN
    return OUT if heard < _QUIET else UNSURE


def turned(last: str | None, now: Sequence[str]) -> tuple[str | None, str | None]:
    """Whether the home has just filled or emptied. `last` is what was last known for certain.
    It's empty only when every one of them is known to be out."""
    is_now = IN if IN in now else OUT if now and all(each == OUT for each in now) else None
    if is_now is None:
        return last, None
    return is_now, None if last in (None, is_now) else "first_in" if is_now == IN else "last_out"
