"""A message to one room, a question for somebody in it, and the answer. Pure code.

"Tell everyone" and "tell the kitchen" are in announce_words.py. This adds "tell Ella in her
room", "ask Sam in the study if he wants tea", and "reply, I'm coming". They're said out loud
in a home voice and nothing is recorded. All that's remembered is which room to answer.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from .aloud_words import sentence
from .announce_words import _ALL, _POLITE, Announcement, _plain, _the, _worded
from .name_words import from_a_room

NOTHING_TO_ANSWER = "Nobody's sent a message here just now. You could say, tell the kitchen."
QUIET_THERE = "It's quiet time in there, so I'll leave them in peace."

_OWN_ROOM = r"(?:her|his|their)(?: own)? (?:bed)?room"
_NOT_A_MESSAGE = re.compile(r"(?:about|a (?:story|joke|question|riddle)|for)\b", re.IGNORECASE)


def asked(text: str, rooms: Mapping[str, str], people: Sequence[str] = ()) -> Announcement | None:
    """`rooms` are the areas by name. None if it's one that announce_words.py knows."""
    said = _plain(text)
    areas = {name.casefold(): (name, area) for name, area in rooms.items()}
    own = {person.casefold(): tuple(a for name, a in rooms.items() if (from_a_room(name) or "").casefold() == person.casefold()) for person in people}
    place = "|".join(re.escape(name) for name in sorted(areas, key=len, reverse=True)) or "$^"
    known = "|".join(re.escape(name) for name in sorted({*areas, *own}, key=len, reverse=True)) or "$^"
    who = rf"(?P<everyone>{_ALL})|(?:(?:the|my) )?(?P<to>{known})|(?P<anyone>(?!(?:me|us|them|him|her|you|it)\b)[\w']+)(?= (?:up |down |over )?in (?:the |my |our )?(?:{place})\b)"
    match = re.match(
        rf"^{_POLITE}(?P<do>tell|ask|let) (?:{who})"
        rf"(?P<where> (?:who(?:'s| is) )?(?:up |down |over )?in (?:(?P<own>{_OWN_ROOM})|(?:the |my |our )?(?P<room>{place})))?(?: know)?\b(?!')(?P<rest>.*)$",
        said, re.IGNORECASE,
    )
    if match is None or match["everyone"] and match["where"]:
        return None
    asks, rest = match["do"].casefold() == "ask", match["rest"].strip(" :")
    if not (asks or match["where"]) or _NOT_A_MESSAGE.match(rest):
        return None
    words = question(rest) if asks else _worded(rest)
    if match["room"]:
        name, area = areas[match["room"].casefold()]
        return Announcement(words, (area,), room_said(name), asks=asks, raw=rest)
    if match["everyone"]:
        return Announcement(words, asks=asks, raw=rest)
    to = match["to"]
    if to is None:
        return None
    areas_for = own.get(to.casefold()) or ((areas[to.casefold()][1],) if to.casefold() in areas else ())
    return Announcement(words, areas_for, to, unknown=not areas_for, asks=asks, raw=rest)


# --- putting it to them -----------------------------------------------------

_BE = {"is": "are", "was": "were", "has": "have", "does": "do", "'s": "are"}
_HELPS = r"(?:is|was|are|were|can|could|will|would|should|has|have|might|must)"
_THEY = r"(?:he|she|they)"
_IF_THEY = re.compile(rf"^(?:if|whether) {_THEY}(?P<short>'s|'re|'d|'ve|'ll)? ?(?P<rest>.+)$", re.IGNORECASE)
_WHAT_THEY = re.compile(rf"^(?P<what>(?:what|which|when|why|how)(?: (?:time|day|one|many|much|long|\w+(?= {_THEY}\b)))?) {_THEY}(?P<short>'s|'re)? ?(?P<rest>.+)$", re.IGNORECASE)
_PAST = re.compile(r"^(?:\w+ed|been|done|seen|got|gone|had|made|found|eaten|finished|put|left|brought|taken|fed|lost|heard)\b", re.IGNORECASE)
_SHORT = {"'re": "are", "'d": "would", "'ve": "have", "'ll": "will"}


def question(rest: str) -> str:
    """"If he wants tea" as "Do you want tea?". One that doesn't turn round easily is
    passed on as it is: "They'd like to know if tea's ready."."""
    rest = rest.strip(" .?!,")
    if not rest:
        return ""
    if match := re.match(r"to (?!the\b)(?P<do>.+)$", rest, re.IGNORECASE):
        return f"Could you {_yours(match['do'])}, please?"
    if match := _IF_THEY.match(rest):
        if turned := _turned(match["short"], match["rest"]):
            return f"{turned[:1].upper()}{turned[1:]}?"
    elif (match := _WHAT_THEY.match(rest)) and (turned := _turned(match["short"], match["rest"], only_now=True)):
        return f"{match['what'][:1].upper()}{match['what'][1:]} {turned}?"
    if re.match(r"(?:do|does|did|are|is|can|could|will|would|have|has|shall|should|who)\b", rest, re.IGNORECASE):
        return f"{_yours(rest)[:1].upper()}{_yours(rest)[1:]}?"
    if re.match(r"(?:if|whether|what|which|when|where|why|how)\b", rest, re.IGNORECASE):
        return f"They'd like to know {_yours(re.sub(rf'^((?:if|whether|what|which|when|where|why|how)) {_THEY} ', r'\1 you ', rest, flags=re.IGNORECASE))}."
    return sentence(_yours(rest))


def _turned(short: str | None, rest: str, only_now: bool = False) -> str | None:
    """"Wants tea" as "do you want tea"."""
    first, _, after = rest.partition(" ")
    if short == "'s":
        return f"{'have' if _PAST.match(rest) else 'are'} you {_yours(rest)}"
    if short:
        return f"{_SHORT[short]} you {_yours(rest)}"
    verb = first.casefold()
    if re.fullmatch(_HELPS, verb) and after and not (verb in ("has", "have") and not _PAST.match(after)):
        return f"{_BE.get(verb, verb)} you {_yours(after)}"
    plain = {"has": "have", "does": "do", "goes": "go"}.get(verb) or (re.sub(r"(?<=sh|ch|ss)es$|(?<!s)s$", "", verb) if verb.endswith("s") else None)
    if plain is None and verb in ("want", "need", "like", "have", "know", "fancy", "mind", "think"):
        plain = verb  # "if they want tea"
    return f"do you {plain}{f' {_yours(after)}' if after else ''}" if plain else None


def _yours(words: str) -> str:
    return re.sub(r"\b(?:their|his|her)\b(?! (?:to|if|that)\b)", "your", words)


# --- the answer -------------------------------------------------------------

_REPLY = re.compile(
    rf"^{_POLITE}(?:reply|respond|(?:write|message|say) back|answer(?! (?:the|my|your|a|this|it)\b))\b(?: (?:back )?to (?:them|that|it|him|her|the message))?(?: them)?"
    r"(?: (?:with|saying|say|that|and say(?: that)?))?:?(?P<rest>.*)$", re.IGNORECASE)
_TELL_THEM = re.compile(rf"^{_POLITE}(?:tell|let) (?:them|him|her)(?: back)?(?: know)?:? (?P<rest>(?!all\b).+)$", re.IGNORECASE)


def replied(text: str) -> tuple[str, bool] | None:
    """What to answer, and whether it can only be an answer. "Tell them yes" could be
    about somebody else, if nobody has sent a message."""
    said = _plain(text)
    if match := _REPLY.match(said):
        return _worded(match["rest"].strip(" :")), True
    if (match := _TELL_THEM.match(said)) and not _NOT_A_MESSAGE.match(match["rest"]):
        return _worded(match["rest"]), False
    return None


# --- what's said ------------------------------------------------------------

def room_said(name: str) -> str:
    """"In the kitchen", and "in Ella's room"."""
    return name if "'" in name else name.casefold()


def prefixed(words: str, room: str | None, *, asks: bool = False, answers: bool = False) -> str:
    if not room:
        return words
    return f"{'A question' if asks else 'An answer' if answers else 'A message'} from {_the(room)}. {words}"


def say_sent(told: Announcement, *, child: bool = False) -> str:
    start = "Okay! " if child else ""
    if not told.to:
        return f"{start}I've asked everyone."
    return f"{start}I've asked {told.to}." if told.to[:1].isupper() else f"{start}I've asked in the {told.to}."


def say_answered(room: str, *, child: bool = False) -> str:
    said = room_said(room)
    return f"{'Okay! ' if child else ''}I've told {said if chr(39) in said else f'the {said}'}."
