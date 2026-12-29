"""Turn the place rule into the filter Home Assistant actually calls.

`conversation.async_handle_intents(..., intent_filter=...)` calls the filter for
each recognised intent and, per Home Assistant, **drops the result when the
filter returns True** (it keeps `result for result in results if not
intent_filter(result)`). So the filter answers "should this be dropped?".

For a room this is **default-deny**: a room's request is kept only when it is on
the allow-list in controls.py and its box is ticked; everything else, and anything
new, is dropped. An incomplete allow-list can therefore only ever be too strict
(a light command dropped), never too loose (a lock command kept).

The guard also records whether it dropped a *recognised* intent, so the entity
can tell "recognised but not allowed here" (refuse, no model) from "not
recognised at all" (perhaps a general question, which may go to a model).

A control can also carry a limit. The filter sees a request before Home Assistant
acts on it, so for heating it holds the spoken temperature to the band, then lets
Home Assistant carry the command out like any other. With no band set, heating is
refused.

A blind and a garage door are the same type of device to Home Assistant. So for those the
guard finds every one that a request could reach, as they are at that moment, and drops it
unless each is a blind (covers.py). If it hasn't been told how to look, it drops it.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from math import isfinite

from .controls import allowed_domains
from .covers import MAY_MOVE
from .place_rule import Config, Place, clamp_temperature

_SET_TEMPERATURE = "HassClimateSetTemperature"
_TURN_ON = "HassTurnOn"


def _value(result: object, slot_name: str) -> str:
    slot = (getattr(result, "entities", {}) or {}).get(slot_name)
    return str(getattr(slot, "value", None) or "")


def _targets_allowed(
    result: object,
    domains: frozenset[str],
    scenes: frozenset[str],
    resolve_targets: Callable[[str], Collection[str]] | None,
    may_move: Callable[[str], bool],
) -> bool:
    """Is everything this intent could act on allowed?

    With no name ("turn off the lights"), the `domain` slot settles it. A name is
    resolved, and one name can belong to several devices: a light and a lock may
    both be called "Side". Home Assistant picks between them by area after this
    guard has run, so all of them count. An unknown target isn't allowed.
    """
    domain, name = _value(result, "domain"), _value(result, "name")
    if not name:
        return domain in domains
    if resolve_targets is None:
        return False
    targets = set(resolve_targets(name))
    if domain:
        targets = {target for target in targets if target.split(".")[0] == domain}
    return bool(targets) and all(
        target in scenes
        or target.split(".")[0] in domains and (not target.startswith("cover.") or may_move(target))
        for target in targets
    )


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
    resolve_targets: Callable[[str], Collection[str]] | None = None
    is_place: Callable[[str], bool] = lambda name: True
    covers_meant: Callable[[object], Collection[str]] | None = None
    may_move: Callable[[str], bool] = lambda entity_id: False
    denied_recognised_intent: bool = False
    nothing_there: bool = False  # it was about blinds, and there are none

    def __call__(self, result: object) -> bool:
        place = self.place or Place.ROOM
        config = self.config or Config()
        name = getattr(getattr(result, "intent", None), "name", "") or ""
        allowed = (
            place is Place.ROOM
            and self._allowed(name, result, config)
            and _hold_to_limit(name, result, config)
        )
        drop = not allowed
        if drop and not _names_no_place(result, self.is_place):
            self.denied_recognised_intent = True
        return drop

    def _allowed(self, name: str, result: object, config: Config) -> bool:
        if name == _SET_TEMPERATURE and config.climate_band is None:
            return False
        domains = allowed_domains(name, config.controls)
        if domains is None:
            return True
        if "cover" in domains and not _value(result, "name") and _value(result, "domain") == "cover":
            return self._blinds_only(result)
        scenes = config.scenes if name == _TURN_ON else frozenset()
        return _targets_allowed(result, domains, scenes, self.resolve_targets, self.may_move)

    def _blinds_only(self, result: object) -> bool:
        """"Close the curtains", with none of them named."""
        if _value(result, "device_class") not in MAY_MOVE or self.covers_meant is None:
            return False
        found = self.covers_meant(result)
        self.nothing_there = not found
        return bool(found) and all(map(self.may_move, found))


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
    r"(?:show|see|watch|view|check|open|close|shut|pop|raise|lift|lower|roll|wind|pull|slide|turn|switch|put|set|arm|start"
    r"|stop|cancel|silence|mute|reset|clear|activate|deactivate|disable|enable|lock|let)"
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
    # "Order of the planets" and "Call of Duty" aren't
    rf"|{_POLITE}(?:order|buy|purchase|text|message(?! in a bottle)|email|phone|ring|call|send)\b(?! (?:of|a ring|numbers? in))"
    rf"|\b{_ACT}\b.*\b{_THING}\b"
    rf"|{_POLITE}(?:(?:the|my|our) )?(?:\w+ ){{0,2}}?{_THING} (?:up|down|open|closed?|shut|half ?way|unlocked|off|on)(?: please)?$"
)
_ALWAYS = re.compile(
    # When the house will be empty, or where anyone is
    r"\b(?:house|home|flat)\b.*\bempty\b|\bempty\b.*\b(?:house|home|flat)\b"
    r"|^who(?:'s| is| will be)(?: at)? (?:home|in|out|here|away)\b"
    # "When are the swallows coming back" isn't about anybody here
    r"|^when(?:'s| is| are| will) (?:(?!the\b|my\b|our\b|a\b|it\b|summer\b|spring\b)\w+"
    r"|(?:the|my|our) (?:kids|children|boys|girls|family|others|rest|lot|mum|dad|husband|wife|partner|son|daughter|brother|sister|parents|neighbours?|nan|gran|grandad|\w+(?='s )))"
    r"(?: (?:be|coming|getting|going|due|arriving|expected)){0,2}(?<! go) (?:home|back|away)\b"
    # Private things
    r"|\b(?:my|our|his|her|their|\w+'s) private\b|\bprivate (?:messages?|chats?|photos?|pictures?|notes?|calendar|diary|emails?|stuff|things|files?|documents?|list)\b"
    r"|\b(?:my|our) (?:e-?mails?|messages?|texts?|inbox|calendar|diary|bank)\b"
    # "Did I leave the oven on"
    rf"|^(?:is|are|did|have|has)\b.*\b(?:the|my|our)\b.*\b{_THING}\b.*"
    r"\b(?:on|off|open|closed|shut|locked|unlocked|armed|set)\b"
)


# What isn't said in another room, whoever asks for it. The speaker there would do nothing,
# but a guest in the kitchen could be telling a child to open the front door. "Shut the
# door", "turn the oven off" and "ring Gran" are all right: those are for a person to do.
_NOT_PASSED_ON = re.compile(
    r"\b(?:unlock|disarm|preheat)\b"
    r"|\b(?:open|pop)\b.*\b(?:doors?|garages?|gates?|locks?)\b|\b(?:leave|put|prop)\b.*\b(?:doors?|garages?|gates?)\b.*\b(?:open|up|unlocked)\b"
    r"|\b(?:turn|switch|put)\b.*\bon\b.*\b(?:ovens?|hobs?|cookers?)\b|\b(?:turn|switch|put)\b.*\b(?:ovens?|hobs?|cookers?)\b.*\bon\b"
    r"|\b(?:turn|switch)\b.*\boff\b.*\b(?:alarms?|cameras?|cctv)\b|\b(?:turn|switch)\b.*\b(?:alarms?|cameras?|cctv)\b.*\boff\b"
)


def not_passed_on(words: str) -> bool:
    """Is this something a message to another room may not say?"""
    return any(_ALWAYS.search(part) or _NOT_PASSED_ON.search(part) for part in _parts(words))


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


# How people start a follow-up: "ok, and is the front door locked"
_LEAD_IN = re.compile(
    r"^\W*(?:(?:and|also|but|now|oh|ok|okay|right|so|then|well)\b\W*)+(?=\w)", re.IGNORECASE
)


def without_lead_in(text: str) -> str:
    return _LEAD_IN.sub("", text)


def _parts(text: str) -> list[str]:
    """Each part of a sentence is judged alone, so a harmless start can't carry
    a command through."""
    text = re.sub(r"\s+", " ", text.casefold().replace("\u2019", "'"))
    parts = re.split(r"[,.;:!?]| and | then | but ", text)
    return [part for part in (without_lead_in(part.strip()).strip() for part in parts) if part]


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


_WHICH_THING = re.compile(rf"{_POLITE}(?:turn|switch|set|dim|make|put) (?:it|that|them|this)\b")


def says_only_it(text: str) -> bool:
    """"Turn it on." It has no way to know what "it" is."""
    return bool(_WHICH_THING.search(without_lead_in(text.casefold())))


_GENERAL = re.compile(r"^(?:how (?:do|to|long|often|much|many)|why do)\b")


def names_a_device(text: str, names: Collection[str]) -> bool:
    """Does this speak of one of the home's own things, in words Home Assistant has
    no sentence for? "The pond pump, is it on" stays here. "What's the best washing
    machine" isn't about ours, and nor is "how do I clean the washing machine".

    Only names of two words or more count. "The oven" is in too many recipes."""
    if _GENERAL.search(without_lead_in(text.casefold())):
        return False
    said = " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())
    return any(
        re.search(rf"\b(?:the|my|our) {re.escape(name)}\b", said)
        for name in map(str.casefold, names)
        if " " in name and name in said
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
