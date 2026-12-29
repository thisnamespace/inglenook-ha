"""A box for each room. What's typed there is asked as if somebody had said it in that room,
and the answer shows beside it."""
from homeassistant.components import conversation
from homeassistant.components.text import TextEntity
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

from . import ROOMS
from .assist_satellite import device


class Say(TextEntity):
    _attr_should_poll = False
    _attr_native_value = ""
    _attr_icon = "mdi:account-voice"

    def __init__(self, room, entry):
        self._attr_name, self._attr_unique_id = f"Say in {room}", f"pretend_say_{room.lower()}"
        self._attr_device_info, self.room, self.entry = device(room), room, entry
        self.entity_id = f"text.say_in_{slugify(room)}"

    async def async_set_value(self, value):
        self._attr_native_value = value
        self.async_write_ha_state()
        agents = [e.entity_id for e in er.async_get(self.hass).entities.values() if e.platform == "inglenook" and e.domain == "conversation"]
        if not agents:
            self.entry.runtime_data[self.room].show("Set up Inglenook first")
            return
        answer = await conversation.async_converse(
            self.hass, value, None, Context(), language="en", agent_id=agents[0], device_id=self.device_entry.id)
        self.entry.runtime_data[self.room].show(answer.response.speech.get("plain", {}).get("speech") or "(nothing)")


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(Say(room, entry) for room in ROOMS)
