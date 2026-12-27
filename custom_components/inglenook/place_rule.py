"""The place rule: the safety core of the Inglenook home integration.

It decides, in code, what a request from a given place may do. Never a prompt
(rule 3). A room speaker, and anything whose origin we cannot tell, may act only
on an allow-list of categories; anything else is refused with one fixed answer,
and no model is ever called for it.

Turning an utterance into an intent, a target and therefore a `Category` is done
upstream by Home Assistant's own intent recognizer. This module takes the
*resolved* request, so the guard never depends on reading free text, and a
trick phrasing has nothing to exploit: either the words resolved to an allowed
category or they did not.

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


class Category(Enum):
    """What a request resolved to. The place rule judges this, not words."""

    # May be done from a room.
    LIGHT = "light"
    MEDIA = "media"  # music: play, pause, skip, volume
    TIMER = "timer"
    WEATHER = "weather"
    GENERAL_QUESTION = "general_question"
    FRIDGE = "fridge"  # what is "on the fridge": picked events, tonight's meal, the list
    CLIMATE = "climate"  # heating, only within a configured band (see Config)

    # Never from a room.
    LOCK = "lock"
    DOOR = "door"  # doors, garage doors, gates (covers)
    ALARM = "alarm"
    CAMERA = "camera"
    OVEN = "oven"  # ovens and hobs
    BUY = "buy"
    MESSAGE = "message"  # sending a message on someone's behalf
    PRESENCE = "presence"  # where anyone is, or when the house will be empty
    PRIVATE = "private"  # anything marked Only me / private


# The categories a room may act on. Note CLIMATE is here but is removed at
# evaluation time unless a temperature band has been configured, so heating
# stays off voice until a band is set.
ROOM_ALLOWED: frozenset[Category] = frozenset(
    {
        Category.LIGHT,
        Category.MEDIA,
        Category.TIMER,
        Category.WEATHER,
        Category.GENERAL_QUESTION,
        Category.FRIDGE,
        Category.CLIMATE,
    }
)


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


@dataclass(frozen=True)
class Request:
    """A request already resolved by Home Assistant into a category."""

    category: Category
    place: Place | None = None  # None is treated as ROOM (rule 3)


@dataclass(frozen=True)
class Decision:
    """The outcome. A refusal must cost zero model calls."""

    allowed: bool
    refused: bool
    speech: str | None
    model_calls: int = 0
    reason: str = ""


def allowed_categories(place: Place, config: Config) -> frozenset[Category]:
    """The categories this place may act on, given config."""
    if place is not Place.ROOM:
        # No non-room place exists in this repo yet; be strict if one appears.
        return frozenset()
    allowed = set(ROOM_ALLOWED)
    if config.climate_band is None:
        allowed.discard(Category.CLIMATE)
    return frozenset(allowed)


def evaluate(request: Request, config: Config | None = None) -> Decision:
    """Decide whether a resolved request may proceed. No model is ever called
    here, and a refusal is always the same fixed answer."""
    config = config or Config()
    place = request.place or Place.ROOM  # unknown origin -> room

    if request.category in allowed_categories(place, config):
        return Decision(allowed=True, refused=False, speech=None, model_calls=0)

    return Decision(
        allowed=False,
        refused=True,
        speech=ROOM_REFUSAL,
        model_calls=0,
        reason=f"{request.category.value} is not allowed from {place.value}",
    )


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
