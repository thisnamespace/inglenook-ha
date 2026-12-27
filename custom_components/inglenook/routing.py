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

A control can also carry a limit. The filter sees a request before Home Assistant
acts on it, so for heating it holds the spoken temperature to the band, then lets
Home Assistant carry the command out like any other. With no band set, heating is
refused.
"""
from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from math import isfinite

from .place_rule import Config, Place, clamp_temperature

_SET_TEMPERATURE = "HassClimateSetTemperature"

# Allow-list for a room: intent name -> allowed target domains, or None when the
# target doesn't need checking: either there isn't one (timers, weather), or Home
# Assistant's own handler can only ever reach media players (music). Verify names
# against the home-assistant-intents installed on the machine; any name not here
# stays denied, which is safe.
_ROOM_ALLOW: dict[str, frozenset[str] | None] = {
    # Lights
    "HassTurnOn": frozenset({"light", "media_player"}),
    "HassTurnOff": frozenset({"light", "media_player"}),
    "HassToggle": frozenset({"light"}),
    "HassLightSet": frozenset({"light"}),
    # Music. No domain check, so "pause" works without naming a player.
    "HassMediaPause": None,
    "HassMediaUnpause": None,
    "HassMediaNext": None,
    "HassMediaPrevious": None,
    "HassSetVolume": None,
    # Heating. The handler reaches only climate devices, and _hold_to_limit sets
    # the number. Refused until a band is set.
    _SET_TEMPERATURE: None,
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
    # Harmless, and answered at home with no model
    "HassGetCurrentTime": None,
    "HassGetCurrentDate": None,
    "HassNevermind": None,
}


def _domains_of(
    result: object, resolve_domains: Callable[[str], Collection[str]] | None
) -> frozenset[str]:
    """Every domain a recognised intent could act on.

    An explicit `domain` slot ("turn off the lights") settles it. Otherwise the
    name is resolved, and one name can belong to several devices: a light and a
    lock may both be called "Side". Home Assistant picks between them by area
    after this guard has run, so all of them count. Empty means unknown.
    """
    entities = getattr(result, "entities", {}) or {}
    slot = entities.get("domain")
    if slot is not None and getattr(slot, "value", None):
        return frozenset({str(slot.value)})
    name_slot = entities.get("name")
    if resolve_domains is not None and name_slot is not None and getattr(name_slot, "value", None):
        return frozenset(resolve_domains(str(name_slot.value)))
    return frozenset()


def intent_allowed_for_room(
    intent_name: str,
    domains: Collection[str],
    config: Config,
) -> bool:
    """Is this recognised intent allowed from a room? Every domain it could act
    on must be allowed, and an unknown target is denied. Heating also
    needs a band in the config."""
    if intent_name not in _ROOM_ALLOW:
        return False
    if intent_name == _SET_TEMPERATURE and config.climate_band is None:
        return False
    allowed_domains = _ROOM_ALLOW[intent_name]
    if allowed_domains is None:
        return True
    return bool(domains) and allowed_domains.issuperset(domains)


def _hold_to_limit(intent_name: str, result: object, config: Config) -> bool:
    """Hold a limited control's number inside its limit, before Home Assistant
    acts on it. Returns False if there is no usable number, so it is dropped.

    Home Assistant takes the value from `entities_list` and speaks the text from
    `entities`. They are the same objects today, but both are set in case that
    changes, so the limit can't be missed and the reply can't misstate it.
    """
    if intent_name != _SET_TEMPERATURE:
        return True
    slots = [
        *(getattr(result, "entities", None) or {}).values(),
        *(getattr(result, "entities_list", None) or []),
    ]
    slots = [slot for slot in slots if slot.name == "temperature"]
    for slot in slots:
        try:
            asked = float(slot.value)
        except (TypeError, ValueError):
            return False
        if not isfinite(asked):
            return False
        slot.value = clamp_temperature(asked, config)
        slot.text = f"{slot.value:g}"
    return bool(slots)


@dataclass
class RoomGuard:
    """An intent filter for a room. `__call__` returns True when the result
    should be DROPPED (Home Assistant's convention). Build one per request; it
    records whether it dropped a recognised intent."""

    place: Place | None = None
    config: Config | None = None
    resolve_domains: Callable[[str], Collection[str]] | None = None
    denied_recognised_intent: bool = False

    def __call__(self, result: object) -> bool:
        place = self.place or Place.ROOM
        config = self.config or Config()
        name = getattr(getattr(result, "intent", None), "name", "") or ""
        domains = _domains_of(result, self.resolve_domains)
        allowed = place is Place.ROOM and intent_allowed_for_room(name, domains, config)
        allowed = allowed and _hold_to_limit(name, result, config)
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
