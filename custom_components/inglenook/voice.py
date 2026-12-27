"""Voices and hearing that run at home, or nothing.

Home Assistant turns speech into text before this integration sees it, and text into
speech after. If either is a cloud service, words have left the house whatever is
done here. So a voice assistant with a cloud engine gets one fixed reply.
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

NOT_AT_HOME = (
    "I only work with a voice and speech recognition that run at home. One of mine "
    "doesn't. Change it in Home Assistant, under Voice assistants"
)


async def async_speech_is_at_home(hass: HomeAssistant, agent_id: str) -> bool:
    """True if every voice assistant that uses this agent hears and speaks with
    local engines, or has none because it's typed. A request doesn't say which
    assistant it came through, so one cloud engine counts against them all."""
    if "assist_pipeline" not in hass.config.components:
        return True
    from homeassistant.components.assist_pipeline import async_get_pipelines

    engines = {
        engine
        for pipeline in async_get_pipelines(hass)
        if pipeline.conversation_engine == agent_id
        for engine in (pipeline.stt_engine, pipeline.tts_engine)
        if engine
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
