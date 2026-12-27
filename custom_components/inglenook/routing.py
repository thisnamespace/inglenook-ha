"""Turn the place rule into the filter Home Assistant actually calls.

`conversation.async_handle_intents(..., intent_filter=...)` calls the filter for
each recognised intent and, per Home Assistant, **drops the result when the
filter returns True** (it keeps `result for result in results if not
intent_filter(result)`). So the filter answers "should this be dropped?".

For a room this is **default-deny**: a room's request is kept only when it is on
an explicit allow-list of (intent, target domain); everything else, and anything
new, is dropped. An incomplete allow-list can therefore only ever be too strict
(a light command dropped), never too loose (a lock command kept).

The guard also records whether it dropped a *recognised* intent, so the entity
can tell "recognised but not allowed here" (refuse, no model) from "not
recognised at all" (a general question, which may go to a model that itself
holds only the allowed tools).

Heating by voice is not handled here yet: the requested temperature must be
clamped to the band before it is applied, which needs its own handler (place_rule
has the clamp and its tests ready). Until that commit, climate intents are not on
the allow-list, so a room request for heating is refused.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .place_rule import Config, Place

# Allow-list for a room: intent name -> allowed target domains, or None for "any
# domain / no domain needed" (timers, weather). Verify names against the
# home-assistant-intents installed on the machine; any name not here stays
# denied, which is safe.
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


def _domain_of(result: object, resolve_domain: Callable[[str], str | None] | None) -> str | None:
    """Best-effort target domain of a recognised intent.

    Prefer an explicit `domain` slot ("turn off the lights"); otherwise resolve a
    named entity ("the kitchen lamp") to its domain via the supplied resolver.
    If neither gives a domain, return None, and the allow-list then denies
    anything that needs a known domain (safe).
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
    """Is this recognised intent + target allowed from a room? (config is
    reserved for the coming climate handler.)"""
    if intent_name not in _ROOM_ALLOW:
        return False
    allowed_domains = _ROOM_ALLOW[intent_name]
    if allowed_domains is None:
        return True
    return domain is not None and domain in allowed_domains


@dataclass
class RoomGuard:
    """An intent filter for a room. `__call__` returns True when the result
    should be DROPPED (Home Assistant's convention). Build one per request; it
    records whether it dropped a recognised intent."""

    place: Place | None = None
    config: Config | None = None
    resolve_domain: Callable[[str], str | None] | None = None
    denied_recognised_intent: bool = False

    def __call__(self, result: object) -> bool:
        place = self.place or Place.ROOM
        config = self.config or Config()
        name = getattr(getattr(result, "intent", None), "name", "") or ""
        domain = _domain_of(result, self.resolve_domain)
        allowed = place is Place.ROOM and intent_allowed_for_room(name, domain, config)
        drop = not allowed
        if drop:
            self.denied_recognised_intent = True
        return drop


def decide_after_local(local_handled: bool, guard: RoomGuard) -> str:
    """What to do once Home Assistant's local matching has run.

    - "handled":  an allowed intent was matched and carried out, no model.
    - "refuse":   a recognised intent was dropped by the place rule -> the fixed
                  room answer, and NO model is called.
    - "escalate": nothing was recognised -> a general question, which may go to
                  a model (holding only the allowed tools).
    """
    if local_handled:
        return "handled"
    if guard.denied_recognised_intent:
        return "refuse"
    return "escalate"
