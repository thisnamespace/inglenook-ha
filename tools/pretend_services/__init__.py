"""Invented services, for trying what a linked phone can ask home: a calendar of programmes on the
way, how some downloads are doing, and somewhere to ask for a film. Nothing's got from anywhere.

Add one line to configuration.yaml, `pretend_services:`, and restart. With tools/pretend_photos
beside it, this also sets up the photo library that made.
"""
import json
from pathlib import Path

import voluptuous as vol
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.discovery import async_load_platform

DOMAIN = "pretend_services"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
MADE = "pretend_photos.json"  # tools/pretend_photos/make.py leaves it beside configuration.yaml


async def async_setup(hass, config):
    if DOMAIN not in config:
        return True
    asked = hass.data[DOMAIN] = []

    async def request(call):
        title = call.data["title"].strip()
        if title.casefold() in (each.casefold() for each in asked):
            return {"text": f"{title} has been asked for already."}
        asked.append(title)
        return {"text": f"Asked for {title}. It usually takes a day."}

    hass.services.async_register(DOMAIN, "request_film", request, vol.Schema({vol.Required("title"): cv.string}), SupportsResponse.OPTIONAL)
    for platform in (Platform.CALENDAR, Platform.SENSOR):
        hass.async_create_task(async_load_platform(hass, platform, DOMAIN, {}, config))

    async def photos(_event):
        made = Path(hass.config.path(MADE))
        if hass.config_entries.async_entries("immich") or not await hass.async_add_executor_job(made.is_file):
            return
        its = json.loads(await hass.async_add_executor_job(made.read_text))
        await hass.config_entries.flow.async_init("immich", context={"source": SOURCE_USER}, data={"url": its["url"], "api_key": its["key"], "verify_ssl": False})

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, photos)
    return True
