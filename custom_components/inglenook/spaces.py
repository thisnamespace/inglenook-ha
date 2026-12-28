"""Rooms that are really one space, such as a kitchen that opens onto a family room.

Home Assistant keeps them as separate rooms, which is right for lights and heating. For
screens and TVs it isn't: somebody at the hob can see the TV at the other end. So those
are looked for in the speaker's own room first, and then in the rest of the space.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from .const import CONF_CHILDREN, CONF_OLDER, CONF_SHARED, CONF_YOUNGER


def childrens_rooms(options: Mapping[str, Any]) -> set[str]:
    kept = options.get(CONF_CHILDREN, {})
    return {*kept.get(CONF_YOUNGER, ()), *kept.get(CONF_OLDER, ())}


def within_reach(area_id: str | None, options: Mapping[str, Any]) -> tuple[str, ...]:
    """This room, then the ones that share its space in the order they were picked. A
    child's room never shares one, whatever was picked."""
    if not area_id:
        return ()
    children = childrens_rooms(options)
    space: Sequence[str] = [each for each in options.get(CONF_SHARED, ()) if each not in children]
    return (area_id, *(each for each in space if each != area_id)) if area_id in space else (area_id,)


_TV = re.compile(r"\b(?:tv|telly|television)\b", re.IGNORECASE)
_PLAYING = re.compile(
    r"^(?:(?:please|can you|could you) )*(?:"
    r"(?:pause|resume|unpause|unmute|mute|louder|quieter)(?: (?:it|that|this|the (?:film|movie|programme|show|sound)))?"
    r"|(?:turn|put) (?:it|the volume|the sound) (?:up|down)(?: .+)?"
    r"|turn (?:up|down) the (?:volume|sound)(?: .+)?"
    r"|(?:set|turn|put) the volume to .+"
    r")(?: please)?[.!]?$",
    re.IGNORECASE,
)


_ANOTHER_THING = re.compile(
    r"\b(?:lights?|lamps?|heating|heater|radiators?|temperature|blinds?|curtains?|fan|plug|switch|everything|all)\b",
    re.IGNORECASE,
)


def about_the_tv(text: str) -> bool:
    """And nothing else, or the lights at the wrong end would go off with it."""
    return bool(_TV.search(text)) and not _ANOTHER_THING.search(text)


def about_what_is_playing(text: str) -> bool:
    return bool(_PLAYING.match(text.strip()))
