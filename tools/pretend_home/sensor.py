"""The last thing said out loud in each room."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.util import slugify

from . import ROOMS
from .assist_satellite import device


class Said(SensorEntity):
    _attr_should_poll = False
    _attr_native_value = "Nothing yet"
    _attr_icon = "mdi:speaker-message"

    def __init__(self, room):
        self._attr_name, self._attr_unique_id = f"Heard in {room}", f"pretend_heard_{room.lower()}"
        self._attr_device_info = device(room)
        self.entity_id = f"sensor.heard_in_{slugify(room)}"

    def show(self, words):
        self._attr_native_value = words[:255]
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    entry.runtime_data.update({room: Said(room) for room in ROOMS})
    async_add_entities(entry.runtime_data.values())
