"""Finds the blinds and fans that a request means, and works the ones Home Assistant has no
sentence for. What may move is decided in covers.py and routing.py.

Nothing about a cover is remembered. What it is gets looked up each time, so one that turns
out to be a door stops moving that minute.
"""
from __future__ import annotations

import logging
from collections.abc import Collection
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.cover import CoverEntityFeature
from homeassistant.components.fan import FanEntityFeature
from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, intent

from .covers import FASTER, SLOWER, STOP, may_move

_LOGGER = logging.getLogger(__name__)

SET_POSITION = CoverEntityFeature.SET_POSITION
SET_SPEED = FanEntityFeature.SET_SPEED
_DOES = {
    STOP: ("cover", "stop_cover", CoverEntityFeature.STOP),
    FASTER: ("fan", "increase_speed", SET_SPEED),
    SLOWER: ("fan", "decrease_speed", SET_SPEED),
}


@callback
def async_may_move(hass: HomeAssistant, entity_id: str, _inside: frozenset[str] = frozenset()) -> bool:
    """Is this one a blind, by everything Home Assistant knows about it?"""
    state, entry = hass.states.get(entity_id), er.async_get(hass).async_get(entity_id)
    if state is None or state.domain != "cover" or entity_id in _inside:
        return False
    # A group says what's in it in one of two ways, by who made it
    inside = [state.attributes[key] for key in (ATTR_ENTITY_ID, "group_entities") if key in state.attributes]
    parts = None if not inside else [each for found in inside for each in ([found] if isinstance(found, str) else found or [])]
    names = intent.async_get_entity_aliases(hass, entry, state=state)
    return may_move(
        state.attributes.get(ATTR_DEVICE_CLASS),
        entry.original_device_class if entry else None,
        [state.name, *names],
        None if parts is None else [async_may_move(hass, part, _inside | {entity_id}) for part in parts],
    )


@callback
def async_meant(hass: HomeAssistant, result: Any, near: str | None = None) -> set[str]:
    """Everything this request could reach, found the way Home Assistant will find it. It
    may then narrow them down by room, so this can only be too many."""
    slots = {name: slot.value for name, slot in result.entities.items()}
    match = intent.async_match_targets(
        hass,
        intent.MatchTargetsConstraints(
            name=slots.get("name"),
            area_name=slots.get("area"),
            floor_name=slots.get("floor"),
            domains=_as_set(slots.get("domain")),
            device_classes=_as_set(slots.get("device_class")),
            assistant=conversation.DOMAIN,
            allow_duplicate_names=near is None,
        ),
        intent.MatchTargetsPreferences(area_id=near),
    )
    return {state.entity_id for state in match.states} if match.is_match else set()


def _as_set(value: Any) -> set[str] | None:
    return None if value is None else {value} if isinstance(value, str) else set(value)


@callback
def async_can(hass: HomeAssistant, entity_ids: Collection[str], feature: int) -> bool:
    """Can every one of them do this?"""
    states = [hass.states.get(each) for each in entity_ids]
    return bool(states) and all(state and state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & feature for state in states)


async def async_change(hass: HomeAssistant, do: str, entity_ids: Collection[str]) -> bool | None:
    """Stop the blinds, or make the fan faster. None if they can't, and False if it failed."""
    domain, service, feature = _DOES[do]
    if any(each.split(".")[0] != domain for each in entity_ids) or not async_can(hass, entity_ids, feature):
        return None
    try:
        await hass.services.async_call(domain, service, {ATTR_ENTITY_ID: sorted(entity_ids)}, blocking=True)
    except Exception:  # noqa: BLE001  each kind fails in its own way
        _LOGGER.warning("A request to %s didn't work", service)
        return False
    return True
