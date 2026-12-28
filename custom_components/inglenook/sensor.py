"""One sensor for each room with a dashboard that may show a camera. It says which
camera to show, or "none", and the dashboard does the rest."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .showing import SCREENS, Screens

NOTHING = "none"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    screens, areas = hass.data[SCREENS][entry.entry_id], ar.async_get(hass)
    sensors = [
        CameraOnScreen(screens, entry.entry_id, area)
        for area_id in screens.dashboards
        if (area := areas.async_get_area(area_id))
    ]
    wanted, registry = {sensor.unique_id for sensor in sensors}, er.async_get(hass)
    for old in er.async_entries_for_config_entry(registry, entry.entry_id):
        if old.domain == "sensor" and old.unique_id not in wanted:
            registry.async_remove(old.entity_id)
    async_add_entities(sensors)


class CameraOnScreen(SensorEntity):
    """The camera to show in this room."""

    _attr_should_poll = False
    _attr_icon = "mdi:cctv"

    def __init__(self, screens: Screens, entry_id: str, area: ar.AreaEntry) -> None:
        self._screens, self._area_id = screens, area.id
        self._attr_name = f"Inglenook {area.name} screen"
        self._attr_unique_id = f"{entry_id}-screen-{area.id}"

    @property
    def native_value(self) -> str:
        return self._screens.on_screen(self._area_id) or NOTHING

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._screens.listen(self.async_write_ha_state))
