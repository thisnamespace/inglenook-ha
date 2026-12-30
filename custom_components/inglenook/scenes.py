"""Looks up what a scene changes, for the options form and the agent."""
from __future__ import annotations

from collections.abc import Iterable

from homeassistant.core import HomeAssistant

from .groups import parts_of
from .scene_rules import may_change
from .things_seen import seen


def unsafe_scenes(hass: HomeAssistant, scenes: Iterable[str]) -> list[str]:
    """The scenes a room may not run, because of what they change or because
    they don't say. A group is judged by everything in it."""
    return [
        scene
        for scene in scenes
        if (state := hass.states.get(scene)) is None
        or not (parts := parts_of(state))
        or not all(may_change(seen(hass, part)) for part in parts)
    ]
