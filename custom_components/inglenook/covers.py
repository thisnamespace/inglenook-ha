"""Which blinds a room may move, and everyday words for blinds and fans. Pure code.

To Home Assistant, a garage door, a gate and a bedroom blind are all "covers". What tells
them apart is the kind each one says it is, so only a blind, a curtain, a shade or an awning
may move. One that says it's anything else stays put, and so does one that doesn't say.

**A shutter doesn't count.** Home Assistant uses the one word for a slatted shutter indoors
and for a steel one that locks up a shop, and there's no telling which it has. A home with
the indoor sort can show it as a blind, on that shutter's own page in Home Assistant.
"""
from __future__ import annotations

import re
from collections.abc import Collection

MAY_MOVE = frozenset({"awning", "blind", "curtain", "shade"})
# What it was before somebody chose to show it as one of those
_MAY_BE_SHOWN_AS_ONE = MAY_MOVE | {"shutter"}

_A_WAY_IN = re.compile(r"\b(?:garages?|gates?|doors?)\b", re.IGNORECASE)
_THING = r"(?:blinds?|curtains?|shades?|awnings?)"
_A_BLIND = re.compile(rf"\b{_THING}\b", re.IGNORECASE)


def may_move(
    kind: str | None, made_as: str | None = None, names: Collection[str] = (), parts: Collection[bool] | None = None
) -> bool:
    """May a room move this one? `kind` is what it says it is now, and `made_as` what its
    maker said, if somebody has changed it since. `parts` is for a group: may each thing in
    it move?

    Some add-ons call everything they work a blind. So one that's called a garage, a gate
    or a door stays put as well, unless its name says it's the blind on it."""
    if kind not in MAY_MOVE or (made_as and made_as not in _MAY_BE_SHOWN_AS_ONE):
        return False
    if any(_A_WAY_IN.search(name) and not _A_BLIND.search(name) for name in names):
        return False
    return parts is None or (bool(parts) and all(parts))


# --- the words --------------------------------------------------------------

_POLITE = r"^(?:(?:please|can you|could you|will you|would you|now|just) )*"
_ALL = r"(?:all (?:of )?)?(?:(?:the|my|our) )?"
_IN = r"(?: in (?:the |my |our )?[\w' ]+?)?"
_WHICH = rf"(?P<which>(?:(?!(?:open|close|shut|set|put|pull|draw|stop|half|do|how|what|which|are|is|why)\b)[\w']+ ){{0,4}}?{_THING}{_IN})"
_THE = rf"{_ALL}{_WHICH}"
_END = r"(?: please)?$"
_PART = {
    "halfway": 50, "half way": 50, "half": 50, "a half": 50,
    "a quarter": 25, "quarter": 25, "a third": 33, "two thirds": 67, "three quarters": 75,
}
_HOW_FAR = rf"(?P<part>{'|'.join(sorted(_PART, key=len, reverse=True))})(?: of the way)?"
_TO_A_PART = re.compile(
    rf"{_POLITE}(?:(?P<do>open|close|shut|raise|lower|lift|put|set|move|pull|have) )?(?:up |down )?{_THE} (?:to )?(?:about )?{_HOW_FAR}(?: (?P<way>open|up|closed|shut|down))?{_END}"
)
_HALF_FIRST = re.compile(rf"{_POLITE}half[ -](?:open|close|shut|raise|lower) {_THE}{_END}")
_TO_A_NUMBER = re.compile(rf"{_POLITE}{_THE} (?:to |at )?(?P<number>\d{{1,3}}) ?(?:percent|per cent|%){_END}")
_UP_OR_DOWN = re.compile(
    rf"{_POLITE}(?:(?:put|pull|wind|roll|let|bring|leave) )?{_THE} (?P<way>up|down|open|closed|shut|out|in|back in){_END}"
    rf"|{_POLITE}(?:put|pull|wind|roll|let|bring) (?P<way2>up|down) {_THE.replace('?P<which>', '?P<which2>')}{_END}"
)
_DRAW = re.compile(rf"{_POLITE}draw (?P<back>back )?{_THE}(?P<open> back| open)?{_END}")
_EVERY = re.compile(rf"{_POLITE}(?P<do>open|close|shut) all (?:of )?(?:the |my |our )?{_WHICH}{_END}")
_STOP = re.compile(rf"{_POLITE}(?:stop|freeze|hold) {_THE}(?: there| moving| now)?{_END}")

_FAN = r"(?P<fan>(?:(?!(?:a|big|turn|make|put|set|the|my|our)\b)[\w']+ ){0,3}?fans?)"
_SPEED = {"full": 100, "top": 100, "max": 100, "maximum": 100, "high": 100, "medium": 66, "low": 33}
_FAN_AT = re.compile(
    rf"{_POLITE}(?:(?:turn|put|set|make|have) )?(?:(?:the|my|our) )?{_FAN} (?:speed )?(?:on |onto |to |at )*(?:(?P<speed>{'|'.join(_SPEED)})(?: speed| power)?|(?P<number>\d{{1,3}}) ?(?:percent|per cent|%)){_END}"
)
_FASTER = r"(?:up|faster|higher|stronger|quicker)"
_SLOWER = r"(?:down|slower|lower|gentler|weaker)"
_A_BIT = r"(?: (?:a (?:bit|little|touch|notch)(?: more)?|more))?"
_FAN_BY = re.compile(
    rf"{_POLITE}(?:(?:turn|put|make|set|speed|slow|have) )?(?:(?:the|my|our) )?{_FAN} (?:to |a bit |a little |go |run )*(?:(?P<up>{_FASTER})|(?P<down>{_SLOWER})){_A_BIT}{_END}"
)
_FAN_FIRST = re.compile(
    rf"{_POLITE}(?:(?P<up>(?:turn|speed) up|increase)|(?P<down>(?:turn|slow) down|decrease)) (?:the speed of )?(?:(?:the|my|our) )?{_FAN}{_A_BIT}{_END}"
)

STOP, FASTER, SLOWER = "stop", "faster", "slower"


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w'% -]+", " ", text.casefold().replace("\u2019", "'")).split())


def reworded(text: str) -> str | None:
    """The same thing in Home Assistant's words, or None if there's no need. Which blinds,
    and whether they may move, is still for Home Assistant and the guard."""
    said = _plain(text)
    if match := _HALF_FIRST.match(said):
        return f"set the {match['which']} to 50 percent"
    if match := _TO_A_PART.match(said):
        part = _PART[match["part"]]
        closing = match["way"] in ("closed", "shut", "down") or (not match["way"] and match["do"] in ("close", "shut", "lower"))
        return f"set the {match['which']} to {100 - part if closing else part} percent"
    if match := _TO_A_NUMBER.match(said):
        return f"set the {match['which']} to {match['number']} percent"
    if match := _DRAW.match(said):
        return f"{'open' if match['back'] or match['open'] else 'close'} the {match['which']}"
    if match := _UP_OR_DOWN.match(said):
        way, which = match["way"] or match["way2"], match["which"] or match["which2"]
        if way in ("up", "down") if "awning" in which else way in ("out", "in", "back in"):
            return None  # an awning goes out and in, and which way is up depends on it
        return f"{'open' if way in ('up', 'open', 'out') else 'close'} the {which}"
    if match := _EVERY.match(said):
        return f"{'open' if match['do'] == 'open' else 'close'} the {match['which']}"
    if match := _FAN_AT.match(said):
        # It knows "the kitchen fan" and "fan speed", and not "the fan"
        fan = "fan speed" if match["fan"] in ("fan", "fans") else f"the {match['fan']}"
        return f"set {fan} to {match['number'] or _SPEED[match['speed']]} percent"
    return None


def asked_to_change(text: str) -> tuple[str, str] | None:
    """What Home Assistant can do and has no sentence for: stopping blinds, and a fan going
    faster. With it comes a sentence that it does know, about the same things, so that it
    and the guard decide which they are."""
    said = _plain(text)
    if match := _STOP.match(said):
        return STOP, f"open the {match['which']}"
    if match := _FAN_BY.match(said) or _FAN_FIRST.match(said):
        return FASTER if match["up"] else SLOWER, f"turn on the {match['fan']}"
    return None


_NO_ROOM = re.compile(rf"{_POLITE}(?:open|close|shut|raise|lower|lift|set) {_ALL}{_THING}(?: to \d+ percent)?{_END}")


def names_no_room(text: str) -> bool:
    """"Open the blinds", which only makes sense from a speaker that's in a room."""
    return bool(_NO_ROOM.match(reworded(text) or _plain(text)))


def now_at(percent: object) -> str:
    """Home Assistant would say "blinds position set"."""
    return f"Set to {percent} percent."


NO_BLINDS = "I can't find any blinds or curtains here that I can move."
WHICH_ROOM = "Which room do you mean? You could say, the kitchen blinds."
ALL_THE_WAY = "Those can only open or close all the way."
CANNOT_STOP = "Those can't be stopped partway."
ONE_SPEED = "That fan only has one speed."
DID_NOT_WORK = "That didn't work. Could you check it?"
STOPPED = "I've stopped them there."
IS_FASTER = "The fan's faster now."
IS_SLOWER = "The fan's slower now."
