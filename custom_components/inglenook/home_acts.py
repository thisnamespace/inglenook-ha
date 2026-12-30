"""What a linked phone may ask of each kind of thing, and how to tell that it was done. Plain
rules, with nothing of Home Assistant's in them.

A phone sends every value as text. Only the plainest numbers are taken, because Home Assistant
and Python between them would make something of "1e2", "٥" or "nan".
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from math import ceil, floor, isfinite
from typing import Any

from .home_link import ALARM, BLIND, GARAGE, HEATING, LIGHT, LOCK, MUSIC, PLAIN, SCENE

ACTS: Mapping[str, tuple[str, ...]] = {
    LIGHT: ("on", "off", "brightness", "colour"),
    MUSIC: ("play", "pause", "next", "volume"),
    HEATING: ("temperature",),
    BLIND: ("open", "close", "stop", "position"),
    SCENE: ("start",),
    LOCK: ("lock", "unlock"),
    GARAGE: ("open", "close"),
    ALARM: ("arm_home", "arm_away", "disarm"),
}
# Nothing certain to look for afterwards, so for these it's enough that nothing went wrong
NOTHING_TO_SEE = frozenset({"next", "stop", "start"})
COLDEST, HOTTEST = 5.0, 35.0
_NEAR = {"brightness": 3, "volume": 3, "position": 4}
_NEAR_COLOUR = 40  # each lamp makes its own best of a colour
_NEAR_WARMTH = 0.06

_WHOLE = re.compile(r"(?:0|[1-9][0-9]{0,2})")
_WARMTH = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,2})?")
_COLOUR = re.compile(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})")
_LOWEST = {"brightness": 1, "volume": 0, "position": 0}
_THERE = ("unavailable", "unknown")


def is_plain(kind: str, act: str) -> bool:
    """May this be done straight away, with no pass?"""
    return kind in PLAIN and act in ACTS.get(kind, ())


def meant(act: str, to: object = None) -> Any:
    """What the text stands for. ValueError if it's anything odd, or it isn't wanted."""
    if act not in ("brightness", "volume", "position", "temperature", "colour"):
        if to is not None:
            raise ValueError
        return None
    if type(to) is not str or len(to) > 10:
        raise ValueError
    if act == "colour":
        if (match := _COLOUR.fullmatch(to)) is None:
            raise ValueError
        return tuple(int(each, 16) for each in match.groups())
    if act == "temperature":
        if _WARMTH.fullmatch(to) is None:
            raise ValueError
        return float(to)
    if _WHOLE.fullmatch(to) is None or not _LOWEST[act] <= int(to) <= 100:
        raise ValueError
    return int(to)


def _number(value: object) -> float | None:
    return float(value) if type(value) in (int, float) and isfinite(value) else None


def limits(band: tuple[float, float] | None, lowest: object, highest: object, step: object) -> tuple[float, float] | None:
    """The home's own limits, the thermostat's, and 5 to 35, whichever is tightest. None if
    that leaves nothing."""
    by = _number(step) or 0.5
    by = by if by > 0 else 0.5
    low = max(COLDEST, *(each for each in ((band or (None,))[0], _number(lowest)) if each is not None), COLDEST)
    high = min(HOTTEST, *(each for each in ((band or (None,))[-1], _number(highest)) if each is not None), HOTTEST)
    low, high = round(ceil(low / by - 0.001) * by, 2), round(floor(high / by + 0.001) * by, 2)
    return (low, high) if low < high else None


def held(to: float, within: tuple[float, float], step: object) -> float:
    by = _number(step) or 0.5
    return max(within[0], min(within[1], round(round(to / by) * by, 2)))


def is_there(state: str) -> bool:
    return state not in _THERE


def percent(value: object, whole: float) -> int | None:
    found = _number(value)
    return None if found is None else max(0, min(100, round(found * 100 / whole)))


def is_so(kind: str, act: str, to: Any, state: str, attributes: Mapping[str, Any]) -> bool:
    """Is it as it was asked to be? A lock that's still turning isn't, and nor is a garage
    door on its way down or an alarm counting to when it sets. One of those could still stop."""
    if not is_there(state):
        return False
    if kind == LIGHT:
        if act == "off" or state != "on":
            return act == state == "off"
        if act == "brightness":
            now = percent(attributes.get("brightness"), 255)
            return now is not None and abs(now - to) <= _NEAR[act]
        if act == "colour":
            now = attributes.get("rgb_color")
            return isinstance(now, list | tuple) and len(now) == 3 and all(_number(a) is not None and abs(a - b) <= _NEAR_COLOUR for a, b in zip(now, to, strict=True))
        return act == "on"
    if kind == MUSIC:
        playing = state in ("playing", "buffering")
        if act == "volume":
            now = percent(attributes.get("volume_level"), 1)
            return now is not None and abs(now - to) <= _NEAR[act]
        return playing if act == "play" else not playing
    if kind == HEATING:
        now = _number(attributes.get("temperature"))
        return now is not None and abs(now - to) <= _NEAR_WARMTH
    if kind == BLIND:
        if act == "position":
            now = _number(attributes.get("current_position"))
            return state in ("opening", "closing") or now is not None and abs(now - to) <= _NEAR[act]
        return state in ("opening", "open") if act == "open" else state in ("closing", "closed")
    if kind == LOCK:
        return state == "locked" if act == "lock" else state in ("unlocked", "open")
    if kind == GARAGE:  # not shut any more, or shut
        return state in ("opening", "open") if act == "open" else state == "closed"
    if kind == ALARM:
        return state == {"arm_home": "armed_home", "arm_away": "armed_away", "disarm": "disarmed"}[act]
    return False
