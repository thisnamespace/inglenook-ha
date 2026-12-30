"""How some downloads are getting on. They never move."""
from homeassistant.components.sensor import SensorEntity


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    async_add_entities([Figure("Moon Harbour", 62, "%"), Figure("Waiting to download", 3, None), Figure("Space left for films", 412, "GB")])


class Figure(SensorEntity):
    def __init__(self, name, value, unit):
        self._attr_name, self._attr_native_value, self._attr_native_unit_of_measurement = name, value, unit
        self._attr_unique_id = f"pretend_{name.lower().replace(' ', '_')}"
