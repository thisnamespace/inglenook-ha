"""One button, to find out whether the phones will make a noise when it matters."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .detectors import DETECTORS


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([TestAlert(entry.entry_id)])


class TestAlert(ButtonEntity):
    __test__ = False  # not a test, whatever its name says
    _attr_name = "Inglenook test alert"
    _attr_icon = "mdi:bell-ring"

    def __init__(self, entry_id: str) -> None:
        self._attr_unique_id = f"{entry_id}-test-alert"

    async def async_press(self) -> None:
        told = await self.hass.data[DETECTORS].async_test()
        if not told:
            raise HomeAssistantError("No phones have been chosen yet. Pick them in Inglenook's settings, under Safety")
        if failed := [phone for phone, done in told.items() if not done]:
            raise HomeAssistantError(f"These phones couldn't be told: {', '.join(failed)}")
