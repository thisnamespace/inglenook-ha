"""The names of everyone at home, so that none of them is sent anywhere.

Home Assistant knows the grown-ups as people, but often not the children. So the owner is
asked for the names at set-up, with a guess filled in from the children's rooms and the
calendars. Until they've answered, the names in the rooms are hidden as well.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar

from .const import CONF_CHILDREN, CONF_FAMILY, CONF_OLDER_NAMES, CONF_YOUNGER_NAMES
from .name_words import from_a_calendar, from_a_room


def _in_rooms(hass: HomeAssistant) -> list[str]:
    return [name for area in ar.async_get(hass).async_list_areas() if (name := from_a_room(area.name))]


def guessed(hass: HomeAssistant) -> list[str]:
    """To be checked by the owner, because a calendar called Arsenal isn't a person."""
    people = [state.name for state in hass.states.async_all("person")]
    calendars = [name for state in hass.states.async_all("calendar") if (name := from_a_calendar(state.name))]
    return _once([*people, *_in_rooms(hass), *calendars])


def everyone(hass: HomeAssistant, options: Mapping[str, Any]) -> list[str]:
    """Every name to hide."""
    from .link_shared import people

    kept = options.get(CONF_CHILDREN, {})
    return _once(
        [
            *(state.name for state in hass.states.async_all("person")),
            *people(hass),
            *options.get(CONF_FAMILY, _in_rooms(hass)),
            *kept.get(CONF_YOUNGER_NAMES, ()),
            *kept.get(CONF_OLDER_NAMES, ()),
        ]
    )


def _once(names: list[str]) -> list[str]:
    return list({re.sub(r"\s+", " ", name).strip().casefold(): name.strip() for name in names if name.strip()}.values())
