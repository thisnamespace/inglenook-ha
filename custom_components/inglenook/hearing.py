"""Works out whether a child is speaking, in any room, from a sensor that runs at home.

This doesn't listen to anyone. Another service on the home's own machine does that, and
puts what it heard in a sensor on the speaker it heard it from: a name it has been
taught, or just "child" or "adult". This reads that one word.

- Only a sensor on the same speaker counts, and only if it's fresh.
- Very short words can't be told apart, so once a child has been heard, the next couple
  of minutes at that speaker are treated as theirs, until an adult is heard.
- What was heard is never stored, logged or sent anywhere.
"""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .manner import ADULT, listener_heard

FRESH_SECONDS = 30
STAYS_SECONDS = 2 * 60


@dataclass
class Hearing:
    """What each speaker last heard. In memory only."""

    _last: dict[str, tuple[str, float]] = field(default_factory=dict)

    def listener(self, speaker: str, heard: str | None, now: float) -> str | None:
        """A child, or None for anyone else. `heard` is None if it couldn't tell."""
        if heard is None:
            child, at = self._last.get(speaker, (None, 0.0))
            if child is None or now - at >= STAYS_SECONDS:
                self._last.pop(speaker, None)
                return None
            return child  # not counted as hearing them again, or it would never end
        if heard == ADULT:
            self._last.pop(speaker, None)
            return None
        self._last[speaker] = (heard, now)
        return heard


def heard_at(
    hass: HomeAssistant,
    device_id: str | None,
    sensors: Collection[str],
    younger: Collection[str],
    older: Collection[str],
) -> str | None:
    """What the chosen sensor on this speaker has just heard."""
    if device_id is None:
        return None
    registry = er.async_get(hass)
    for sensor in sensors:
        entry, state = registry.async_get(sensor), hass.states.get(sensor)
        if entry is None or entry.device_id != device_id or state is None:
            continue
        if (dt_util.utcnow() - state.last_reported).total_seconds() <= FRESH_SECONDS:
            return listener_heard(state.state, younger, older)
    return None


def has_a_sensor(hass: HomeAssistant, device_id: str | None, sensors: Collection[str]) -> bool:
    """Whether one of the chosen sensors is on this speaker, so not knowing means something."""
    registry = er.async_get(hass)
    return device_id is not None and any((entry := registry.async_get(each)) and entry.device_id == device_id for each in sensors)
