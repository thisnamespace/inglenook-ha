"""Blinds that move, and the ways in that must not."""
from homeassistant.components.cover import CoverDeviceClass as Kind, CoverEntity, CoverEntityFeature as Can

from . import put_in

ANY = Can.OPEN | Can.CLOSE | Can.STOP | Can.SET_POSITION
COVERS = (
    ("Kitchen blind", "Kitchen", Kind.BLIND, ANY),
    ("Study curtains", "Study", Kind.CURTAIN, Can.OPEN | Can.CLOSE),  # all the way or not at all
    ("Ella's blind", "Ella's room", Kind.BLIND, ANY),
    # A room should refuse all of these
    ("Garage door", "Garage", Kind.GARAGE, ANY),
    ("Side gate", "Garage", Kind.GATE, ANY),
    ("Garage shutter", "Garage", Kind.SHUTTER, ANY),
    ("Mystery cover", "Kitchen", None, ANY),  # it doesn't say what it is
)


class Pretend(CoverEntity):
    _attr_should_poll = False
    _attr_current_cover_position = 0
    _attr_is_closed = True

    def __init__(self, name, room, kind, can):
        self._attr_name, self._attr_unique_id, self.room = name, f"pretend_{name.lower().replace(' ', '_')}", room
        self._attr_device_class, self._attr_supported_features = kind, can

    async def async_added_to_hass(self):
        put_in(self.hass, self, self.room)

    def _go_to(self, position):
        self._attr_current_cover_position, self._attr_is_closed = position, position == 0
        self.async_write_ha_state()

    async def async_open_cover(self, **kwargs):
        self._go_to(100)

    async def async_close_cover(self, **kwargs):
        self._go_to(0)

    async def async_set_cover_position(self, position, **kwargs):
        self._go_to(position)

    async def async_stop_cover(self, **kwargs):
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(Pretend(*each) for each in COVERS)
