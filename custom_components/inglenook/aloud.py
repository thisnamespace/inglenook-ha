"""Speaking first, on the home's own speakers. Only in a voice that runs at home.

Home Assistant would use whichever voice each speaker is set to, and that could be a cloud
one. So the words are turned into speech here, by the voice of the assistant that uses
Inglenook, and the speaker is only handed the sound.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .announce_words import Quiet
from .aloud_words import wakes_nobody
from .const import (
    CONF_ALOUD, CONF_QUIET_FROM, CONF_QUIET_ROOMS, CONF_QUIET_TO, DEFAULT_QUIET_FROM, DEFAULT_QUIET_TO, DOMAIN,
)
from .spaces import childrens_rooms
from .voice import is_local

_LOGGER = logging.getLogger(__name__)

_SATELLITE = "assist_satellite"
_ANNOUNCE = 1  # Home Assistant's own number for "can announce"
_SOUNDS_URL = "/inglenook_sounds"
ALARM_SOUND = f"{_SOUNDS_URL}/alarm.mp3"
_READY = f"{DOMAIN}_sounds_ready"
_LONGEST_SECONDS = 60
LIFE_AND_LIMB, WAKING = 0.8, 0.4  # the quietest a smoke warning, or an alarm clock, may be
_VOLUME_SET = 4  # Home Assistant's own number for "can set the volume"
_BUSY = ("listening", "processing", "responding", STATE_UNAVAILABLE)


@dataclass(frozen=True)
class Speaker:
    entity_id: str
    area_id: str | None


def quiet_times(options: Mapping[str, Any]) -> Quiet:
    """The children's rooms in the evening, until the home says otherwise."""
    kept = options.get(CONF_ALOUD, {})
    return Quiet(
        time.fromisoformat(kept.get(CONF_QUIET_FROM, DEFAULT_QUIET_FROM)),
        time.fromisoformat(kept.get(CONF_QUIET_TO, DEFAULT_QUIET_TO)),
        frozenset(kept.get(CONF_QUIET_ROOMS, childrens_rooms(options))),
    )


async def async_ready(hass: HomeAssistant) -> None:
    """Let speakers fetch the alarm sound."""
    if hass.data.get(_READY) or getattr(hass, "http", None) is None:
        return
    from homeassistant.components.http import StaticPathConfig

    hass.data[_READY] = True
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_SOUNDS_URL, str(Path(__file__).parent / "sounds"), True)]
    )


def speakers(hass: HomeAssistant, rooms: Collection[str] | None = None) -> list[Speaker]:
    """The speakers that can speak first, in these rooms or everywhere. A telephone
    counts as one in Home Assistant, and is left out."""
    registry, devices = er.async_get(hass), dr.async_get(hass)
    found = []
    for state in hass.states.async_all(_SATELLITE):
        entry = registry.async_get(state.entity_id)
        if entry is None or entry.platform == "voip" or not entry.supported_features & _ANNOUNCE:
            continue
        device = entry.device_id and devices.async_get(entry.device_id)
        area_id = entry.area_id or (device.area_id if device else None)
        if rooms is None or area_id in rooms:
            found.append(Speaker(state.entity_id, area_id))
    if rooms:  # the nearest first
        order = list(rooms)
        found.sort(key=lambda speaker: order.index(speaker.area_id))
    return found


def is_free(hass: HomeAssistant, speaker: Speaker) -> bool:
    """Announcing would cut off somebody who is talking to it, such as to say "stop"."""
    state = hass.states.get(speaker.entity_id)
    return state is not None and state.state not in _BUSY


def is_there(hass: HomeAssistant, speaker: Speaker) -> bool:
    state = hass.states.get(speaker.entity_id)
    return state is not None and state.state != STATE_UNAVAILABLE


async def _in_a_home_voice(hass: HomeAssistant, words: str) -> str | None:
    """The words as sound, or None if this home has no voice of its own."""
    words = wakes_nobody(words)
    if "assist_pipeline" not in hass.config.components:
        return None
    from homeassistant.components import tts
    from homeassistant.components.assist_pipeline import async_get_pipelines

    agent = er.async_get(hass)
    ours = {entry.entity_id for entry in agent.entities.values() if entry.platform == DOMAIN and entry.domain == "conversation"}
    for pipeline in async_get_pipelines(hass):
        if pipeline.conversation_engine in ours and pipeline.tts_engine and await is_local(hass, pipeline.tts_engine):
            options = {"voice": pipeline.tts_voice} if pipeline.tts_voice else None
            try:
                return tts.generate_media_source_id(
                    hass, words, engine=pipeline.tts_engine, language=pipeline.tts_language, options=options,
                    cache=False,  # or Home Assistant keeps a recording of every reminder
                )
            except Exception:  # noqa: BLE001  a voice that's missing or half set up
                _LOGGER.warning("The voice for announcements isn't working")
    return None


async def async_say(
    hass: HomeAssistant, speaker: Speaker, words: str, *, sound: str | None = None, at_least: float | None = None
) -> bool:
    """Say this on one speaker, after a sound. True once it has been played. With no
    voice at home, or one that's broken, it plays the sound alone if there is one."""
    turned_up = await _turn_up(hass, speaker, at_least) if at_least else None
    try:
        if await _announce(hass, speaker, words, sound):
            return True
        return bool(words and sound) and await _announce(hass, speaker, "", sound)
    finally:
        if turned_up:
            await _set_volume(hass, *turned_up)


def _player(hass: HomeAssistant, speaker: Speaker) -> tuple[str, float] | None:
    """The part of the speaker that has a volume, and what it's at."""
    registry = er.async_get(hass)
    entry = registry.async_get(speaker.entity_id)
    if entry is None or entry.device_id is None:
        return None
    for other in er.async_entries_for_device(registry, entry.device_id):
        state = hass.states.get(other.entity_id) if other.domain == "media_player" else None
        level = state and state.attributes.get("volume_level")
        if isinstance(level, (int, float)) and state.attributes.get("supported_features", 0) & _VOLUME_SET:
            return other.entity_id, float(level)
    return None


async def _turn_up(hass: HomeAssistant, speaker: Speaker, at_least: float) -> tuple[str, float] | None:
    """Turned down for the night is too quiet for a smoke alarm. What to put it back to."""
    found = _player(hass, speaker)
    if found is None or found[1] >= at_least:
        return None
    await _set_volume(hass, found[0], at_least)
    return found


async def _set_volume(hass: HomeAssistant, player: str, level: float) -> None:
    try:
        async with asyncio.timeout(5):
            await hass.services.async_call(
                "media_player", "volume_set", {"entity_id": player, "volume_level": level}, blocking=True
            )
    except Exception:  # noqa: BLE001  too quiet is better than not at all
        _LOGGER.warning("The volume of %s couldn't be changed", player)


async def _announce(hass: HomeAssistant, speaker: Speaker, words: str, sound: str | None) -> bool:
    speech = await _in_a_home_voice(hass, words) if words else None
    if speech is None and sound is None:
        return False
    what = {"media_id": speech or sound, "preannounce": bool(speech)}
    if speech:
        what["message"] = words
        if sound:
            what["preannounce_media_id"] = sound
    try:
        async with asyncio.timeout(_LONGEST_SECONDS):
            await hass.services.async_call(
                _SATELLITE, "announce", {"entity_id": speaker.entity_id, **what}, blocking=True
            )
    except Exception:  # noqa: BLE001  each kind of speaker fails in its own way
        _LOGGER.warning("%s couldn't be spoken on", speaker.entity_id)
        return False
    return True


async def async_say_everywhere(hass: HomeAssistant, chosen: Collection[Speaker], words: str, *, sound: str | None = None) -> int:
    """All at once. How many it was played on."""
    done = await asyncio.gather(*(async_say(hass, speaker, words, sound=sound) for speaker in chosen))
    return sum(done)
