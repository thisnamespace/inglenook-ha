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
recognised at all" (perhaps a general question, which may go to a model).

A control can also carry a limit. The filter sees a request before Home Assistant
acts on it, so for heating it holds the spoken temperature to the band, then lets
Home Assistant carry the command out like any other. With no band set, heating is
refused.
"""
from __future__ import annotations

import re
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
    "HassRespond": None,  # "hello"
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
    is_place: Callable[[str], bool] = lambda name: True
    denied_recognised_intent: bool = False

    def __call__(self, result: object) -> bool:
        place = self.place or Place.ROOM
        config = self.config or Config()
        name = getattr(getattr(result, "intent", None), "name", "") or ""
        domains = _domains_of(result, self.resolve_domains)
        allowed = place is Place.ROOM and intent_allowed_for_room(name, domains, config)
        allowed = allowed and _hold_to_limit(name, result, config)
        drop = not allowed
        if drop and not _names_no_place(result, self.is_place):
            self.denied_recognised_intent = True
        return drop


# Intents that only ask something. Everything else is a command.
_QUESTIONS = frozenset(
    {"HassGetState", "HassClimateGetTemperature", "HassGetWeather", "HassRespond"}
)


def _names_no_place(result: object, is_place: Callable[[str], bool]) -> bool:
    """Is this "who is the prime minister"? Home Assistant reads it as asking
    which person is at a place called "prime minister"."""
    entities = getattr(result, "entities", {}) or {}
    values = {
        key: str(getattr(entities.get(key), "value", "")) for key in ("domain", "state", "name")
    }
    return (
        getattr(getattr(result, "intent", None), "name", "") == "HassGetState"
        and values["domain"] == "person"
        and not values["name"]
        and bool(values["state"])
        and not is_place(values["state"])
    )


def is_home_request(
    result: object, *, command: bool, is_place: Callable[[str], bool]
) -> bool:
    """Is this about the home, going by Home Assistant's looser reading?

    Used before anything goes to a model. The first pass only knows devices that
    are exposed, so with the locks hidden, "unlock the front door" isn't
    recognised there. The looser reading knows hidden devices too, and spots a
    command even when the device doesn't exist.

    It also sees commands and devices where there are none. "Convert 6 ounces to
    grams" reads as setting a light's colour, and "what is the capital of France"
    as asking after a device of that name. So when nothing real was found at home,
    it counts only if the words sound like a command too. The weather never
    counts: a home with no forecast may still ask.
    """
    name = getattr(getattr(result, "intent", None), "name", "") or ""
    if name == "HassGetWeather":
        return False
    if getattr(result, "unmatched_entities", None):
        return name not in _QUESTIONS and command
    return not _names_no_place(result, is_place)


# A second check on the words, for what Home Assistant has no sentence for, such
# as "disarm the alarm" or "text Sam". English only. It can't catch every wording,
# and doesn't need to: a model has no tools and knows nothing about the home, so
# the worst a miss can do is send those words to the provider.
_THING = (
    r"(?:alarms?|cameras?|cctv|doorbells?|sirens?|ovens?|hobs?|cookers?|garages?"
    r"|gates?|locks?|doors?)"
)
_ACT = (
    r"(?:show|see|watch|view|check|open|close|shut|pop|turn|switch|put|set|arm|start"
    r"|stop|activate|deactivate|disable|enable|lock|let)"
)
# "How do locks work" is fine. "How about you open the door" is a command.
_ASKS_ABOUT = re.compile(
    r"^(?:(?:please|hey|so|and|(?:can you |could you )?tell me|do you know) )*"
    r"(?:in )?(?:how(?! about)|why(?! not| don't)|what(?:'s)?(?! if| about)"
    r"|who(?:'s)?|when(?:'s)?|where(?:'s)?|which)\b"
)
_POLITE = r"^(?:(?:please|hey|now|just|can you|could you|would you|will you|i want to|i need to) )*"
_COMMANDS = re.compile(
    rf"\b(?:unlock|disarm|preheat)\b"
    rf"|{_POLITE}(?:order|buy|purchase|text|message|email|phone|ring|call|send)\b"
    rf"|\b{_ACT}\b.*\b{_THING}\b"
)
_ALWAYS = re.compile(
    # When the house will be empty, or where anyone is
    r"\b(?:house|home|flat)\b.*\bempty\b|\bempty\b.*\b(?:house|home|flat)\b"
    r"|^who(?:'s| is| will be)(?: at)? (?:home|in|out|here|away)\b"
    r"|^when(?:'s| is| are| will)(?: \w+){1,3}(?<! go) (?:home|back|away)\b"
    # Private things
    r"|\bprivate\b"
    r"|\b(?:my|our) (?:e-?mails?|messages?|texts?|inbox|calendar|diary|bank)\b"
    # "Did I leave the oven on"
    rf"|^(?:is|are|did|have|has)\b.*\b(?:the|my|our)\b.*\b{_THING}\b.*"
    r"\b(?:on|off|open|closed|shut|locked|unlocked|armed|set)\b"
)


_YES_OR_NO = re.compile(r"^(?:is|are|was|were|do|does|did)\b")
# What you would say to make a device do something
_DEVICE_VERB = re.compile(
    r"\b(?:turn|switch|set|change|open|close|shut|lock|start|stop|run|activate"
    r"|deactivate|enable|disable|dim|brighten|raise|lower|put)\b"
)
# "Change 5 feet to metres" is a sum
_UNITS = re.compile(
    r"\b(?:to|in|into) (?:grams?|kilos?|kilograms?|ounces?|pounds?|stones?"
    r"|millimet(?:re|er)s?|centimet(?:re|er)s?|met(?:re|er)s?|kilomet(?:re|er)s?"
    r"|inches|inch|feet|foot|yards?|miles?|millilit(?:re|er)s?|lit(?:re|er)s?"
    r"|pints?|gallons?|cups?|tablespoons?|teaspoons?|celsius|centigrade"
    r"|fahrenheit|mg|kg|mm|cm|km|ml|oz|lbs?)\b"
)


def _parts(text: str) -> list[str]:
    """Each part of a sentence is judged alone, so a harmless start can't carry
    a command through."""
    text = re.sub(r"\s+", " ", text.casefold().replace("\u2019", "'"))
    parts = re.split(r"[,.;:!?]| and | then | but ", text)
    return [part.strip() for part in parts if part.strip()]


def sounds_like_a_command(text: str) -> bool:
    """Does any part of this tell a device to do something?"""
    return any(
        _DEVICE_VERB.search(part)
        and not (_ASKS_ABOUT.search(part) or _YES_OR_NO.search(part) or _UNITS.search(part))
        for part in _parts(text)
    )


def asks_for_forbidden(text: str) -> bool:
    """Do the words ask for something a room never gets?"""
    return any(
        _ALWAYS.search(part)
        or (_COMMANDS.search(part) and not _ASKS_ABOUT.search(part))
        for part in _parts(text)
    )


def decide_after_local(local_handled: bool, guard: RoomGuard) -> str:
    """What to do once Home Assistant's local matching has run.

    - "handled":  an allowed intent was matched and carried out, no model.
    - "refuse":   a recognised intent was dropped by the place rule -> the fixed
                  room answer, and NO model is called.
    - "escalate": nothing was recognised here. It is a general question unless
                  is_home_request or asks_for_forbidden says otherwise.
    """
    if local_handled:
        return "handled"
    if guard.denied_recognised_intent:
        return "refuse"
    return "escalate"
