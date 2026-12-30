"""What counts as what, for a linked phone. Plain rules, with nothing of Home Assistant's in
them, so they can be tested by themselves.

Each thing is filed by what it says it is now and by everything inside it, never by what it's
called. Whatever isn't in here is never listed and never worked: switches, relays and valves,
cameras, ovens, sirens, scripts and Home Assistant's own automations.

What it can't see is what a thing really does. A light that somebody has made out of a script
is a light to Home Assistant, whatever the script does.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .covers import may_move
from .home_link import ALARM, BLIND, GARAGE, GUARDED as NEEDS_PASS, HEATING, LIGHT, LOCK, MUSIC, SCENE

_OPENS = frozenset({"garage", "gate", "door"})
# A TV isn't one. It would say what somebody's watching, and it isn't what "music" means
_SPEAKERS = frozenset({None, "", "speaker", "receiver"})
_IN_A_SCENE = frozenset({LIGHT, MUSIC, BLIND})
_COOKS = re.compile(r"\b(?:ovens?|hobs?|cookers?|grills?|stoves?|fryers?|kettles?|kilns?|barbecues?|bbq|fridges?|freezers?)\b", re.IGNORECASE)
_A_WAY_IN = re.compile(r"\b(?:garages?|gates?|doors?|locks?)\b", re.IGNORECASE)
_A_TV = re.compile(r"\b(?:tvs?|telly|television|projector)\b", re.IGNORECASE)
_A_LAMP = re.compile(r"\b(?:lights?|lamps?|lighting|bulbs?)\b", re.IGNORECASE)
LONGEST_NAME = 60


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
    # Everything in it, if it's a group or a scene. One that can't be found is None
    parts: tuple[Seen | None, ...] | None = None


def kind_of(thing: Seen | None) -> str | None:
    """What a phone would call it, or None for one that no phone may see."""
    if thing is None:
        return None
    inside = None if thing.parts is None else [kind_of(part) for part in thing.parts]
    if thing.domain == "scene":
        return SCENE if inside and _IN_A_SCENE.issuperset(inside) else None
    kind = _by_itself(thing, inside)
    if kind is None or inside is not None and (not inside or any(each != kind for each in inside)):
        return None
    return kind


def _by_itself(thing: Seen, inside: list[str | None] | None) -> str | None:
    called = (thing.name, *thing.names)
    if thing.domain == "light":
        # A relay that opens a gate can be shown as a light, and then only its name says so
        gives_away = thing.relay and any(_A_WAY_IN.search(name) and not _A_LAMP.search(name) for name in called)
        return None if gives_away else LIGHT
    if thing.domain == "media_player":
        return MUSIC if thing.shows in _SPEAKERS and not (thing.shows in (None, "") and any(map(_A_TV.search, called))) else None
    if thing.domain == "climate":
        return HEATING if thing.heats and not any(map(_COOKS.search, called)) else None
    if thing.domain == "cover":
        if thing.shows in _OPENS:
            return GARAGE
        return BLIND if may_move(thing.shows, thing.made_as, called, None if inside is None else [each == BLIND for each in inside]) else None
    return {"lock": LOCK, "alarm_control_panel": ALARM}.get(thing.domain)


def names_apart(things: Iterable[tuple[str, str | None, str]]) -> dict[str, str]:
    """A name for each, by its id. Two with one name in one room are both told apart by their
    ids, so neither can turn into the other when one of them is taken off the list."""
    things = [(entity_id, room, name[:LONGEST_NAME].strip()) for entity_id, room, name in things]
    how_many = Counter((room, name.casefold()) for _, room, name in things)
    out, taken = {}, set()
    for entity_id, room, name in things:
        if how_many[(room, name.casefold())] > 1:
            also = f" ({entity_id.partition('.')[2].replace('_', ' ')[-28:].strip()})"
            name = f"{name[:LONGEST_NAME - len(also)].strip()}{also}"
        if (room, name.casefold()) in taken:  # a light and a speaker with everything the same
            also = f" {entity_id.partition('.')[0].replace('_', ' ')}"
            name = f"{name[:LONGEST_NAME - len(also)].strip()}{also}"
        taken.add((room, name.casefold()))
        out[entity_id] = name
    return out


__all__ = ["NEEDS_PASS", "Seen", "kind_of", "names_apart"]
