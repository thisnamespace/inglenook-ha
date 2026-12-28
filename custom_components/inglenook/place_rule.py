"""The place rule: the safety core of the Inglenook home integration.

The rule is that where a request came from decides what it may do, never the voice, and
never a prompt (rule 3). This holds what the rule goes by: the place, what the owner has
ticked, the heating limits, and the one answer a room gives to anything else.

It's enforced in routing.py, which judges what Home Assistant made of the words and drops
everything that isn't on the allow-list in controls.py. guard_check.py tests that each time
Inglenook starts.

The phone, the private half where a person is signed in, lives in the app, not
here. Everything this integration sees arrives from a room-class satellite.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite

from .controls import DEFAULT_CONTROLS

# The one answer a room ever gives to a forbidden request, whether or not there
# is anything to tell, so it gives nothing away.
ROOM_REFUSAL = "Ask me that on your phone"


class Place(Enum):
    """Where a request came from. Only room-class places exist in this repo."""

    ROOM = "room"  # a room speaker, or the locked kitchen iPad


@dataclass(frozen=True)
class Config:
    """Settings the place rule needs. All conservative by default.

    climate_band: (min_c, max_c) in degrees Celsius. While it is None, heating
    is not offered by voice at all. It stays off until a band is set, so a
    heating request can never slip through before the limits exist.
    """

    climate_band: tuple[float, float] | None = None
    # The kinds of control the owner has ticked, and the scenes they have picked
    controls: frozenset[str] = DEFAULT_CONTROLS
    scenes: frozenset[str] = frozenset()


def valid_band(low: object, high: object) -> tuple[float, float] | None:
    """The heating band as typed on the machine, or None if it makes no sense:
    an end missing, not a number, or the ends the wrong way round. No band means
    heating stays off voice."""
    try:
        band = (float(low), float(high))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not all(map(isfinite, band)) or band[0] >= band[1]:
        return None
    return band


def clamp_temperature(celsius: float, config: Config) -> float:
    """Hold a requested heating temperature inside the configured band.

    Raises if heating is not yet offered by voice (no band set), so a climate
    request can never slip through before the limits exist.
    """
    if config.climate_band is None:
        raise ValueError("heating is not offered by voice until a band is set")
    low, high = config.climate_band
    return max(low, min(high, celsius))
