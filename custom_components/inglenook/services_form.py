"""The settings for what a linked phone can ask the family's own services. The owner picks what is
offered here, and which phones may ask is ticked for each phone."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    EntitySelector, EntitySelectorConfig, SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode,
)

from .abilities import Scripts
from .connectors import CONNECTORS
from .const import CONF_SERVICES, CONF_SERVICES_COMING, CONF_SERVICES_DOWNLOADS, CONF_SERVICES_SCRIPTS


async def services_form(hass: HomeAssistant, kept: Mapping[str, Any]) -> section:
    entities = {CONF_SERVICES_COMING: "calendar", CONF_SERVICES_DOWNLOADS: "sensor", CONF_SERVICES_SCRIPTS: "script"}
    fields: dict[Any, Any] = {
        vol.Optional(key, default=kept.get(key, [])): EntitySelector(EntitySelectorConfig(domain=domain, multiple=True)) for key, domain in entities.items()
    }
    for name, connector in CONNECTORS.items():
        there = await connector.found(hass)
        if not there and not kept.get(name):  # a home that hasn't got one isn't asked about it
            continue
        options = [SelectOptionDict(value=each, label=title) for each, title in {**{each: "One that can't be reached now" for each in kept.get(name, [])}, **there}.items()]
        fields[vol.Optional(name, default=kept.get(name, []))] = SelectSelector(SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST))
    return section(vol.Schema(fields), {"collapsed": True})


async def services_problem(hass: HomeAssistant, wanted: Mapping[str, Any], before: Mapping[str, Any]) -> dict[str, str] | None:
    """The first script that's just been picked and can't be offered, and why. One that was picked
    before and has been changed since is only left off the list, so it can't stop anything else
    being saved."""
    old = (before.get(CONF_SERVICES) or {}).get(CONF_SERVICES_SCRIPTS, ())
    picked = [each for each in (wanted.get(CONF_SERVICES) or {}).get(CONF_SERVICES_SCRIPTS, ()) if each not in old]
    for each in picked:
        if why := await Scripts(hass, [each]).why_not(each):
            state = hass.states.get(each)
            return {"script": f"\u201c{state.name if state else each}\u201d", "why": why}
    return None
