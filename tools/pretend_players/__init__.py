"""Speakers and a TV that make no sound, for trying the family screen. Every song, band and
film here is invented."""
from homeassistant.const import Platform
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.config_validation import empty_config_schema

DOMAIN = "pretend_players"
CONFIG_SCHEMA = empty_config_schema(DOMAIN)


async def async_setup(hass, config):
    hass.async_create_task(async_load_platform(hass, Platform.MEDIA_PLAYER, DOMAIN, {}, config))
    return True
