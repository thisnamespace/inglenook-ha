"""Room speakers and a voice that run at home, for tests. They're real Home Assistant
entities, so what they're asked to play is what a real one would be."""
import asyncio

from homeassistant.components import assist_pipeline
from homeassistant.components.assist_satellite import (
    AssistSatelliteConfiguration,
    AssistSatelliteEntity,
    AssistSatelliteEntityFeature,
)
from homeassistant.components.tts import TextToSpeechEntity
from homeassistant.config_entries import ConfigFlow
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockPlatform,
    mock_config_flow,
    mock_integration,
    mock_platform,
)

from custom_components.inglenook.const import DOMAIN


class Speaker(AssistSatelliteEntity):
    _attr_supported_features = AssistSatelliteEntityFeature.ANNOUNCE
    _attr_should_poll = False

    def __init__(self, room):
        self._attr_unique_id = f"speaker-{room.lower()}"
        self._attr_name = f"{room} speaker"
        self._attr_device_info = DeviceInfo(identifiers={("homevoice", room)}, name=room)
        self.room, self.played, self.broken, self.slow = room, [], False, 0
        self.device_id = None

    @property
    def words(self):
        return [each.message for each in self.played if each.message]

    def async_get_configuration(self):
        return AssistSatelliteConfiguration([], [], 1)

    async def async_set_configuration(self, config):
        pass

    def on_pipeline_event(self, event):
        pass

    async def async_announce(self, announcement):
        if self.broken:
            raise RuntimeError("no network")
        self.played.append(announcement)
        await asyncio.sleep(self.slow)


class Voice(TextToSpeechEntity):
    _attr_name = "Home voice"
    _attr_unique_id = "voice"
    _attr_supported_languages = ["en"]
    _attr_default_language = "en"

    async def async_get_tts_audio(self, message, language, options):
        return "mp3", b"sound"


async def put_speakers_in(hass, *rooms, cloud=False):
    """A speaker in each room, by room, all using Inglenook with one voice."""
    made = {room: Speaker(room) for room in rooms}
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "media_source", {})
    assert await async_setup_component(hass, "assist_pipeline", {})

    async def setup(hass, entry):
        await hass.config_entries.async_forward_entry_setups(entry, ["tts", "assist_satellite"])

    class Flow(ConfigFlow):
        pass

    mock_integration(
        hass,
        MockModule(
            "homevoice", async_setup_entry=setup,
            partial_manifest={"iot_class": "cloud_push" if cloud else "local_push"},
        ),
    )

    def platform(*entities):
        async def add(hass, entry, async_add_entities):
            async_add_entities(entities)

        return MockPlatform(async_setup_entry=add)

    mock_platform(hass, "homevoice.config_flow", None)
    mock_platform(hass, "homevoice.tts", platform(Voice()))
    mock_platform(hass, "homevoice.assist_satellite", platform(*made.values()))
    with mock_config_flow("homevoice", Flow):
        entry = MockConfigEntry(domain="homevoice")
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    for room, speaker in made.items():
        speaker.device_id = er.async_get(hass).async_get(speaker.entity_id).device_id
        dr.async_get(hass).async_update_device(speaker.device_id, area_id=ar.async_get(hass).async_get_or_create(room).id)
    registry = er.async_get(hass)
    ours = next(e.entity_id for e in registry.entities.values() if e.platform == DOMAIN and e.domain == "conversation")
    voice = next(e.entity_id for e in registry.entities.values() if e.platform == "homevoice" and e.domain == "tts")
    await assist_pipeline.async_update_pipeline(
        hass, assist_pipeline.async_get_pipeline(hass), conversation_engine=ours, tts_engine=voice, tts_language="en"
    )
    await hass.async_block_till_done()
    return made


def area(hass, room):
    return ar.async_get(hass).async_get_or_create(room).id


class Clock:
    """The clock on the wall, moved by hand. Waiting still takes real time, which freezing
    the whole of Python's clock would stop."""

    def __init__(self, monkeypatch):
        self.at = dt_util.utcnow()
        monkeypatch.setattr(dt_util, "utcnow", lambda: self.at)
        monkeypatch.setattr(dt_util, "now", lambda zone=None: self.at.astimezone(zone or dt_util.get_default_time_zone()))

    def move_to(self, when):
        self.at = dt_util.as_utc(when)

    def tick(self, gone):
        self.at += gone
