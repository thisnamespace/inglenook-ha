"""Which room a thing is in, and everything inside a group."""
from __future__ import annotations

from collections.abc import Collection
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er


def room_of(hass: HomeAssistant, entity_id: str) -> str | None:
    if (entry := er.async_get(hass).async_get(entity_id)) is None:
        return None
    if entry.area_id or not entry.device_id:
        return entry.area_id
    device = dr.async_get(hass).async_get(entry.device_id)
    return device.area_id if device else None


def parts_of(state: State) -> list[str] | None:
    """What a group works, or a scene changes. None if it doesn't say that it's either."""
    members: list[str] | None = None
    for name in (ATTR_ENTITY_ID, "group_entities"):  # as in all_here, below
        if (found := state.attributes.get(name)) is not None:
            every = found if isinstance(found, list | tuple | set | frozenset) else [found]
            members = [*(members or []), *map(str, every)]
    return members


def everything_in(hass: HomeAssistant, entity_ids: Collection[str]) -> set[str]:
    """These, and everything in the groups among them, however deep."""
    found: set[str] = set()
    waiting = list(entity_ids)
    while waiting:
        if (each := waiting.pop()) not in found:
            found.add(each)
            waiting += (state := hass.states.get(each)) and parts_of(state) or []
    return found


def all_here(hass: HomeAssistant, domain: str, state: State, rooms: Collection[str], deep: int = 5) -> bool:
    """A group works everything in it, and in the groups in it, so all of that has to be the
    right kind of thing in the right rooms too."""
    members: list[Any] = []
    for name in (ATTR_ENTITY_ID, "group_entities"):  # an older way of saying what's in it, and Home Assistant's own
        if (found := state.attributes.get(name)) is None:
            continue
        if not isinstance(found, list | tuple | set | frozenset):
            return False
        members += found
    for each in members:
        inside = hass.states.get(str(each))
        if inside is None or inside.domain != domain or room_of(hass, inside.entity_id) not in rooms or not deep or not all_here(hass, domain, inside, rooms, deep - 1):
            return False
    return True
