"""Looks up what a scene changes, for the options form and the agent."""
from __future__ import annotations

from collections.abc import Iterable

from homeassistant.core import HomeAssistant

from .controls import scene_is_safe
from .groups import everything_in, parts_of


def unsafe_scenes(hass: HomeAssistant, scenes: Iterable[str]) -> list[str]:
    """The scenes a room may not run, because of what they change or because
    they don't say. A group is judged by everything in it."""
    return [
        scene
        for scene in scenes
        if (state := hass.states.get(scene)) is None
        or not scene_is_safe(everything_in(hass, parts_of(state) or ()))
    ]
