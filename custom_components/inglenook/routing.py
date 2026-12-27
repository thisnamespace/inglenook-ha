"""Turn the place rule into the guard Home Assistant actually calls.

`conversation.async_handle_intents(..., intent_filter=...)` takes a predicate
over each recognised intent and only handles the ones it approves. This module
builds that predicate for a room: **default-deny**. A room gets through only on
an explicit allow-list of (intent, target domain); everything else, and anything
new, is refused. So an incomplete allow-list can only ever be too strict (a
light command gets refused), never too loose (a lock command slips through).

The guard also records whether it *denied a recognised intent*, so the entity
can tell "recognised but not allowed here" (refuse, no model) apart from "not
recognised at all" (a general question, which may go to a model that itself only
holds the allowed tools).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .place_rule import Config, Place

# Allow-list for a room: intent name -> allowed target domains, or None for "any
# domain / no domain needed" (timers, weather). Names should be verified against
# the home-assistant-intents installed on the machine; any name not here stays
# denied, which is safe. Climate intents are allowed only when a band is set
# (checked below), never from this table alone.
_ROOM_ALLOW: dict[str, frozenset[str] | None] = {
    # Lights
    "HassTurnOn": frozenset({"light", "media_player"}),
    "HassTurnOff": frozenset({"light", "media_player"}),
    "HassToggle": frozenset({"light"}),
    "HassLightSet": frozenset({"light"}),
    # Music
    "HassMediaPause": frozenset({"media_player"}),
    "HassMediaUnpause": frozenset({"media_player"}),
    "HassMediaNext": frozenset({"media_player"}),
    "HassMediaPrevious": frozenset({"media_player"}),
    "HassSetVolume": frozenset({"media_player"}),
    # Timers (no target domain)
    "HassStartTimer": None,
    "HassCancelTimer": None,
    "HassCancelAllTimers": None,
    "HassPauseTimer": None,
    "HassUnpauseTimer": None,
    "HassIncreaseTimer": None,
    "HassDecreaseTimer": None,
    "HassTimerStatus": None,
    # Weather
    "HassGetWeather": None,
    # Shopping list / the fridge
    "HassListAddItem": None,
    "HassShoppingListAddItem": None,
    "HassShoppingListLastItems": None,
}

# Heating: allowed only when a band is configured. Kept apart so the band check
# is the single gate.
_CLIMATE_INTENTS: frozenset[str] = frozenset(
    {"HassClimateSetTemperature", "HassClimateGetTemperature"}
)


def _domain_of(result: object, resolve_domain: Callable[[str], str | None] | None) -> str | None:
    """Best-effort target domain of a recognised intent.

    Prefer an explicit `domain` slot ("turn off the lights"). Otherwise try to
    resolve a named entity ("turn on the kitchen lamp") to its domain via the
    supplied resolver. If neither gives a domain, return None, and the allow-list
    then denies anything that requires a known domain (safe).
    """
    entities = getattr(result, "entities", {}) or {}
    slot = entities.get("domain")
    if slot is not None and getattr(slot, "value", None):
        return str(slot.value)
    name_slot = entities.get("name")
    if resolve_domain is not None and name_slot is not None and getattr(name_slot, "value", None):
        return resolve_domain(str(name_slot.value))
    return None


def intent_allowed_for_room(
    intent_name: str,
    domain: str | None,
    config: Config,
) -> bool:
    """Is this recognised intent + target allowed from a room?"""
    if intent_name in _CLIMATE_INTENTS:
        return config.climate_band is not None
    if intent_name not in _ROOM_ALLOW:
        return False
    allowed_domains = _ROOM_ALLOW[intent_name]
    if allowed_domains is None:
        return True
    return domain is not None and domain in allowed_domains


@dataclass
class RoomGuard:
    """An intent filter for a room, with a record of whether it denied a
    recognised intent. Build one per request; it is stateful."""

    place: Place | None = None
    config: Config | None = None
    resolve_domain: Callable[[str], str | None] | None = None
    denied_recognised_intent: bool = False

    def __call__(self, result: object) -> bool:
        place = self.place or Place.ROOM
        config = self.config or Config()
        if place is not Place.ROOM:
            self.denied_recognised_intent = True
            return False
        name = getattr(getattr(result, "intent", None), "name", "") or ""
        domain = _domain_of(result, self.resolve_domain)
        ok = intent_allowed_for_room(name, domain, config)
        if not ok:
            self.denied_recognised_intent = True
        return ok


def decide_after_local(local_handled: bool, guard: RoomGuard) -> str:
    """What to do once Home Assistant's local matching has run.

    - "handled":  an allowed intent was matched and carried out, no model.
    - "refuse":   a recognised intent was denied by the place rule -> the fixed
                  room answer, and NO model is called.
    - "escalate": nothing was recognised -> a general question, which may go to
                  a model (holding only the allowed tools).
    """
    if local_handled:
        return "handled"
    if guard.denied_recognised_intent:
        return "refuse"
    return "escalate"
