"""A room speaker in each room. What it's asked to say shows as words in that room."""
from homeassistant.components.assist_satellite import AssistSatelliteConfiguration, AssistSatelliteEntity, AssistSatelliteEntityFeature
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo

from . import DOMAIN, ROOMS


def device(room):
    return DeviceInfo(identifiers={(DOMAIN, room)}, name=f"{room} room speaker")


class RoomSpeaker(AssistSatelliteEntity):
    _attr_should_poll = False
    _attr_supported_features = AssistSatelliteEntityFeature.ANNOUNCE

    def __init__(self, room, entry):
        self._attr_name, self._attr_unique_id = f"{room} room speaker", f"pretend_satellite_{room.lower()}"
        self._attr_device_info, self.room, self.entry = device(room), room, entry

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        devices = dr.async_get(self.hass)
        if self.device_entry.area_id is None:
            devices.async_update_device(self.device_entry.id, area_id=ar.async_get(self.hass).async_get_or_create(self.room).id)

    def async_get_configuration(self):
        return AssistSatelliteConfiguration([], [], 1)

    async def async_set_configuration(self, config):
        pass

    def on_pipeline_event(self, event):
        pass

    async def async_announce(self, announcement):
        self.entry.runtime_data[self.room].show(announcement.message or "(a sound)")


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(RoomSpeaker(room, entry) for room in ROOMS)
