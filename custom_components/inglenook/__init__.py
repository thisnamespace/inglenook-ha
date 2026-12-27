"""Inglenook: the family's private assistant as a Home Assistant conversation
entity. The place rule (place_rule.py, routing.py) gates every request in code
before any model is called. Rule 3: code enforces this, never a prompt.

Home Assistant imports are kept inside the functions so the pure-logic modules
and their tests can be imported without Home Assistant installed.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .const import DOMAIN, count_store_key  # noqa: F401  (re-exported for Home Assistant)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> bool:
    from homeassistant.const import Platform

    await hass.config_entries.async_forward_entry_setups(entry, [Platform.CONVERSATION])
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> bool:
    from homeassistant.const import Platform

    return await hass.config_entries.async_unload_platforms(
        entry, [Platform.CONVERSATION]
    )


async def async_remove_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    """Removing Inglenook removes everything it kept."""
    from homeassistant.helpers.storage import Store

    await Store(hass, 1, count_store_key(entry.entry_id)).async_remove()


async def _async_reload(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    await hass.config_entries.async_reload(entry.entry_id)
