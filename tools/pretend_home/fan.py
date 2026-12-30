"""A fan with speeds, and one that's only on or off."""
from homeassistant.components.fan import FanEntity, FanEntityFeature as Can

from . import put_in

ON_OFF = Can.TURN_ON | Can.TURN_OFF


class Pretend(FanEntity):
    _attr_should_poll = False
    _attr_percentage = 0
    _attr_speed_count = 5

    def __init__(self, name, room, can):
        self._attr_name, self._attr_unique_id, self.room = name, f"pretend_{name.lower().replace(' ', '_')}", room
        self._attr_supported_features = can

    async def async_added_to_hass(self):
        put_in(self.hass, self, self.room)

    async def async_set_percentage(self, percentage):
        self._attr_percentage = percentage
        self.async_write_ha_state()

    async def async_turn_on(self, percentage=None, preset_mode=None, **kwargs):
        await self.async_set_percentage(percentage or 40)

    async def async_turn_off(self, **kwargs):
        await self.async_set_percentage(0)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Pretend("Kitchen fan", "Kitchen", ON_OFF | Can.SET_SPEED), Pretend("Study fan", "Study", ON_OFF)])
