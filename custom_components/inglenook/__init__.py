"""Inglenook: the family's private assistant as a Home Assistant conversation
entity. The place rule (place_rule.py, routing.py) gates every request in code
before any model is called. Rule 3: code enforces this, never a prompt.

Home Assistant imports are kept inside the functions so the pure-logic modules
and their tests can be imported without Home Assistant installed.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .const import CONF_SCREEN, CONF_SCREEN_ON, CONF_SCREEN_PICTURE, DOMAIN, LEARNED, count_store_key  # noqa: F401  (DOMAIN is for Home Assistant)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> bool:
    from .board import async_open_screen
    from .showing import SCREENS, Screens

    hass.data.setdefault(SCREENS, {})[entry.entry_id] = Screens(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    await async_open_screen(hass, entry)
    entry.runtime_data = _settings(entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _platforms(entry: "ConfigEntry") -> list[str]:
    """What this is loaded with. `runtime_data` holds the settings it started with, since
    the options have already changed by the time it's unloaded."""
    options = entry.runtime_data[1] if getattr(entry, "runtime_data", None) else entry.options
    screen = options.get(CONF_SCREEN, {})
    if not screen.get(CONF_SCREEN_ON):
        return ["conversation", "sensor"]
    return ["conversation", "sensor", "timer_list", *(["image"] if screen.get(CONF_SCREEN_PICTURE) else [])]


async def async_unload_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> bool:
    from .board import async_close_screen
    from .showing import SCREENS

    await hass.data[SCREENS][entry.entry_id].hide_all()
    done = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    if done:
        async_close_screen(hass)
        hass.data[SCREENS].pop(entry.entry_id)
    return done


async def async_remove_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    """Removing Inglenook removes everything it kept."""
    from homeassistant.helpers.storage import Store

    from .links import async_forget_links
    from .pins import async_forget

    await Store(hass, 1, count_store_key(entry.entry_id)).async_remove()
    await async_forget(hass, entry.entry_id)
    await async_forget_links(hass, entry.entry_id)


def _settings(entry: "ConfigEntry") -> tuple[dict, dict]:
    options = {key: value for key, value in entry.options.items() if key not in LEARNED}
    return dict(entry.data), options


async def _async_reload(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    """Start again with the new settings. Not when it has only learned something,
    which would end the talk it learned it in."""
    if entry.runtime_data == _settings(entry):
        return
    await hass.config_entries.async_reload(entry.entry_id)
