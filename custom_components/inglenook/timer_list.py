"""Timers started by touch on the family's screen. Kept in memory, like a speaker's own."""
from __future__ import annotations

from homeassistant.components.timer_list import InMemoryTimerListEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .timers import OURS


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ScreenTimers(entry.entry_id)])


class ScreenTimers(InMemoryTimerListEntity):
    _attr_name = "Inglenook screen timers"
    _attr_icon = "mdi:timer-outline"

    def __init__(self, entry_id: str) -> None:
        super().__init__()
        self._attr_unique_id = f"{entry_id}-screen-timers"
        self.rooms: dict[str, str | None] = {}  # which room each was started in

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.hass.data[OURS] = self

    async def async_will_remove_from_hass(self) -> None:
        self.hass.data.pop(OURS, None)
        await super().async_will_remove_from_hass()
