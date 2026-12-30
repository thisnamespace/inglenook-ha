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
    from homeassistant.helpers.start import async_at_started

    from .aloud import async_ready
    from .detectors import DETECTORS, Detectors
    from .reminders import REMINDERS, Reminders
    from .showing import SCREENS, Screens
    from .spaces import within_reach
    from .frames import async_open_frames
    from .guest_desk import async_open_guests
    from .guest_heat import HEAT
    from .home_link_door import async_open_link
    from .welcome import WELCOME, Welcome

    # The detectors first, so nothing that goes wrong below can leave them unwatched
    if left := hass.data.pop(DETECTORS, None):
        await left.async_stop()
    detectors = hass.data[DETECTORS] = Detectors(hass, entry.options)
    detectors.async_start()
    # Then what's kept, before there's an assistant to add to it
    kept = hass.data[REMINDERS] = Reminders(hass, entry.entry_id, lambda room: within_reach(room, entry.options))
    await kept.async_load()

    hass.data.setdefault(SCREENS, {})[entry.entry_id] = Screens(hass, entry)
    await async_open_screen(hass, entry)
    await async_open_frames(hass, entry)
    await async_open_guests(hass, entry)
    await async_open_link(hass, entry)
    await async_ready(hass)
    welcome = hass.data[WELCOME] = Welcome(hass, entry.options)
    # Last, so there's no assistant left half working if any of that fails
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))

    async def started(_hass: "HomeAssistant") -> None:
        detectors.async_look_round()
        welcome.async_start()
        await kept.async_start()
        hass.data[HEAT].async_start()

    entry.async_on_unload(async_at_started(hass, started))
    entry.runtime_data = _settings(entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _platforms(entry: "ConfigEntry") -> list[str]:
    """What this is loaded with. `runtime_data` holds the settings it started with, since
    the options have already changed by the time it's unloaded."""
    options = entry.runtime_data[1] if getattr(entry, "runtime_data", None) else entry.options
    screen = options.get(CONF_SCREEN, {})
    if not screen.get(CONF_SCREEN_ON):
        return ["button", "conversation", "sensor"]
    return ["button", "conversation", "sensor", "timer_list", *(["image"] if screen.get(CONF_SCREEN_PICTURE) else [])]


async def async_unload_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> bool:
    from .board import async_close_screen
    from .detectors import DETECTORS
    from .frames import async_close_frames
    from .guest_desk import async_close_guests
    from .home_link_door import async_close_link
    from .reminders import REMINDERS
    from .showing import SCREENS
    from .welcome import WELCOME

    await hass.data[SCREENS][entry.entry_id].hide_all()
    done = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    if done:
        async_close_screen(hass)
        await async_close_link(hass)  # before the frames, which hold the family's own stickers
        await async_close_frames(hass)
        await async_close_guests(hass, entry)
        await hass.data.pop(REMINDERS).async_stop()
        await hass.data.pop(DETECTORS).async_stop()
        hass.data.pop(WELCOME).async_stop()
        hass.data[SCREENS].pop(entry.entry_id)
    return done


async def async_remove_entry(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    """Removing Inglenook removes everything it kept."""
    from homeassistant.helpers.storage import Store

    from .detectors import DETECTORS
    from .frames import async_forget_stickers
    from .guest_heat import async_forget_heat
    from .guests import async_forget_guests
    from .home_link_door import async_forget_link
    from .links import async_forget_links
    from .board import async_forget_hooks
    from .connectors import async_forget_services
    from .pins import async_forget
    from .reminders import async_forget_reminders
    from .sending import async_forget_sent
    from .timer_list import forget_timers

    forget_timers(hass)
    if left := hass.data.pop(DETECTORS, None):  # still watching, if it never finished setting up
        await left.async_stop()
    await Store(hass, 1, count_store_key(entry.entry_id)).async_remove()
    await async_forget(hass, entry.entry_id)
    await async_forget_links(hass, entry.entry_id)
    await async_forget_hooks(hass, entry.entry_id)
    await async_forget_reminders(hass, entry.entry_id)
    await async_forget_stickers(hass, entry.entry_id)
    await async_forget_sent(hass, entry.entry_id)
    await async_forget_guests(hass, entry.entry_id)
    await async_forget_heat(hass, entry.entry_id)
    await async_forget_services(hass, entry.entry_id)
    await async_forget_link(hass, entry)


def _settings(entry: "ConfigEntry") -> tuple[dict, dict]:
    options = {key: value for key, value in entry.options.items() if key not in LEARNED}
    return dict(entry.data), options


async def _async_reload(hass: "HomeAssistant", entry: "ConfigEntry") -> None:
    """Start again with the new settings. Not when it has only learned something,
    which would end the talk it learned it in."""
    from .frames import FRAMES
    from .home_link_door import async_tidy

    await async_tidy(hass, entry)
    if frames := hass.data.get(FRAMES):  # a child may have been taken out
        await frames.async_tidy()
    # None if it's being loaded again already, which will read the new settings
    if getattr(entry, "runtime_data", None) in (None, _settings(entry)):
        return
    await hass.config_entries.async_reload(entry.entry_id)
