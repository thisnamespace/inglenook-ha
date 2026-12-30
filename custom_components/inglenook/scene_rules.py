"""What a scene may change and still be run from a room, or from a linked phone. Plain rules,
with nothing of Home Assistant's in them.

A scene is chosen by the owner and may change whatever it needs to: lights, blinds, heating,
TVs, speakers, fans and plugs. What it may never touch is a way into the house, an alarm, a
siren or anything that cooks, whoever picked it. That goes by what each thing says it is, by
everything inside a group, and by what it's called, because a relay on a gate is a switch.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .covers import may_move

COOKS = re.compile(r"\b(?:ovens?|hobs?|cookers?|grills?|stoves?|fryers?|kettles?|kilns?|barbecues?|bbq|fridges?|freezers?)\b", re.IGNORECASE)
A_WAY_IN = re.compile(r"\b(?:garages?|gates?|doors?|locks?)\b", re.IGNORECASE)
A_LAMP = re.compile(r"\b(?:lights?|lamps?|lighting|bulbs?)\b", re.IGNORECASE)
_OPENS_ONE = re.compile(r"\b(?:unlock|latch|strike|entry|barrier|shutters?|intercom|buzzer)\b", re.IGNORECASE)
_NEVER = re.compile(r"\b(?:sirens?|alarms?|heaters?|boiler|immersion|irons?|valves?|pumps?|medical|oxygen)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Seen:
    """One thing, as Home Assistant has it at this moment."""

    domain: str
    name: str = ""
    names: tuple[str, ...] = ()  # and whatever else it answers to
    shows: str | None = None  # the kind it says it is
    made_as: str | None = None  # the kind its maker says, if somebody has changed it
    heats: bool = False
    relay: bool = False  # it's a switch, shown as something else
    by_a_way_in: bool = False  # it's part of a lock, a garage door or an alarm
    # Everything in it, if it's a group or a scene. One that can't be found is None
    parts: tuple[Seen | None, ...] | None = None


def may_change(thing: Seen | None) -> bool:
    """May this be in a scene that a room or a phone runs? None is one that can't be found."""
    if thing is None or thing.parts is not None and not (thing.parts and all(map(may_change, thing.parts))):
        return False
    called = (thing.name, *thing.names)
    if thing.domain == "cover":
        return may_move(thing.shows, thing.made_as, called, None if thing.parts is None else [True])
    if thing.domain == "light":
        # A relay that opens a gate can be shown as a light, and then only its name says so
        return not (thing.relay and any(A_WAY_IN.search(name) and not A_LAMP.search(name) for name in called))
    if thing.domain == "switch":
        return any(called) and not thing.by_a_way_in and not any(
            COOKS.search(name) or _NEVER.search(name) or (A_WAY_IN.search(name) or _OPENS_ONE.search(name)) and not A_LAMP.search(name)
            for name in called
        )
    if thing.domain == "climate":
        return not any(map(COOKS.search, called))
    return thing.domain in ("media_player", "fan") or thing.domain == "group" and thing.parts is not None
