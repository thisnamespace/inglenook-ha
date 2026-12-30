"""A porch door, and a back door that needs a code. A room should refuse both. A linked phone
can work the ones an administrator has ticked for it."""
from homeassistant.components.lock import LockEntity

from . import put_in


class Pretend(LockEntity):
    _attr_should_poll = False
    _attr_is_locked = True

    def __init__(self, name, its_id, room, code=None):
        self._attr_name, self._attr_unique_id, self.room = name, its_id, room
        self._attr_code_format = code

    async def async_added_to_hass(self):
        put_in(self.hass, self, self.room)

    async def async_lock(self, **kwargs):
        self._attr_is_locked = True
        self.async_write_ha_state()

    async def async_unlock(self, **kwargs):
        self._attr_is_locked = False
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    # The first was the front door until the trial turned out to have one. It keeps its old id, so
    # a trial that has it already changes its name and doesn't gain another
    async_add_entities([Pretend("Porch door", "pretend_front_door", "Hall"), Pretend("Back door", "pretend_back_door", "Kitchen", r"^\d{4}$")])
