"""Looks up what a scene changes, for the options form and the agent."""
from __future__ import annotations

from collections.abc import Iterable

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant

from .controls import scene_is_safe


def unsafe_scenes(hass: HomeAssistant, scenes: Iterable[str]) -> list[str]:
    """The scenes a room may not run, because of what they change or because
    they don't say."""
    return [
        scene
        for scene in scenes
        if (state := hass.states.get(scene)) is None
        or not scene_is_safe(state.attributes.get(ATTR_ENTITY_ID))
    ]
