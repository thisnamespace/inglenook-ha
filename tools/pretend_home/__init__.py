"""An invented home with nothing real in it, for trying Inglenook by typing: blinds, locks, an
alarm and a garage door that have to refuse, fans, speakers with music and radio, a TV with a series on, and a
room speaker in each room with a box to type what somebody says there.

Add one line to configuration.yaml, `pretend_home:`, and restart.
"""
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import Platform
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.config_validation import empty_config_schema

DOMAIN = "pretend_home"
CONFIG_SCHEMA = empty_config_schema(DOMAIN)
PLATFORMS = [
    Platform.ALARM_CONTROL_PANEL, Platform.ASSIST_SATELLITE, Platform.COVER, Platform.FAN, Platform.LOCK, Platform.MEDIA_PLAYER, Platform.SENSOR, Platform.TEXT, Platform.TTS,
]
ROOMS = ("Kitchen", "Study", "Den", "Ella's room")


async def async_setup(hass, config):
    if DOMAIN in config:
        hass.async_create_task(hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}))
    return True


async def async_setup_entry(hass, entry):
    entry.runtime_data = {}  # the sensor in each room, by room
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def put_in(hass, entity, room):
    """Puts something in its room, unless somebody has moved it."""
    registry = er.async_get(hass)
    if registry.async_get(entity.entity_id).area_id is None:
        registry.async_update_entity(entity.entity_id, area_id=ar.async_get(hass).async_get_or_create(room).id)
