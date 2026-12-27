"""Does the voice run at home?

Home Assistant hands the words of a reply to a text-to-speech engine. If that's a
cloud service, a calendar read aloud has left the house, whatever this integration
does. So the day ahead is read out only by a voice that says it runs locally.
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

NOT_AT_HOME = (
    "I can't read that out, because my voice runs on someone else's computers. "
    "Choose a voice that runs at home in Home Assistant's settings"
)


async def async_voice_is_at_home(hass: HomeAssistant, agent_id: str) -> bool:
    """True if every voice assistant that uses this agent speaks with a local
    engine, or has no voice. A request doesn't say which assistant it came through,
    so one with a cloud voice counts against them all."""
    if "assist_pipeline" not in hass.config.components:
        return True
    from homeassistant.components.assist_pipeline import async_get_pipelines

    engines = {
        pipeline.tts_engine
        for pipeline in async_get_pipelines(hass)
        if pipeline.conversation_engine == agent_id and pipeline.tts_engine
    }
    return all([await _is_local(hass, engine) for engine in engines])


async def _is_local(hass: HomeAssistant, engine: str) -> bool:
    """Going by what the engine's integration declares. If it doesn't, no."""
    entry = er.async_get(hass).async_get(engine)
    domain = entry.platform if entry else engine.split(".")[-1]
    try:
        integration = await async_get_integration(hass, domain)
    except Exception:  # noqa: BLE001  not found, or broken
        return False
    return (integration.iot_class or "").startswith("local")
