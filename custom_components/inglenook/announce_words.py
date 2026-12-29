""""Tell everyone dinner's ready." What was asked, and how to say it. Pure code.

It's said in the rooms and nowhere else. A message to somebody's phone is still something
a room never sends.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import time

from .aloud_words import sentence
from .name_words import from_a_room

ANNOUNCE_OFF = "I can't speak in other rooms yet. It can be switched on in Inglenook's settings"
NOWHERE = "There's no other speaker I can say that on just now."
NOT_HEARD = "I couldn't get that to any of the speakers, so please tell them yourself."
NOT_A_ROOM = "I can only say something in a room. You could say, tell everyone."
TOO_OFTEN = "That's a lot of announcements. Let's give everyone a few minutes."
WHAT_TO_SAY = "What should I say?"

_POLITE = r"(?:(?:please|can you|could you|will you|would you|hey|ok|okay) )*"
_ALL = r"(?:everyone|everybody|every one|(?:the )?(?:whole )?(?:house|family|household)|(?:all )?the (?:kids|children|boys|girls)|them all|all the rooms|every room)"
_EVERYONE = re.compile(
    rf"^{_POLITE}(?:tell {_ALL}|let {_ALL} know|(?:announce|broadcast|make an announcement)(?: (?:to {_ALL}|everywhere|in every room|to the (?:whole )?house))?)\b(?P<rest>.*)$"
)
_CALL = re.compile(rf"^{_POLITE}(?:call|shout|get) (?:{_ALL})(?: (?:down|in|through|over))? (?:for|to) (?P<what>[\w' ]+)$")


@dataclass(frozen=True)
class Announcement:
    words: str
    rooms: tuple[str, ...] = ()  # none means everywhere
    to: str = ""  # who or where, as it was said
    unknown: bool = False  # it's for somebody, but there's no telling which room
    asks: bool = False  # a question for them (message_words.py)
    answers: bool = False  # back to whoever sent the last one
    raw: str = ""  # as it was said, for safety.py to look at by itself


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w':.%-]+", " ", text.replace("\u2019", "'")).split()).strip(" .")


def asked(text: str, rooms: Mapping[str, str], people: Sequence[str] = ()) -> Announcement | None:
    """`rooms` are the areas by name. A child's room usually has their name in it, so
    "tell Ella" finds "Ella's room"."""
    said = _plain(text)
    low = said.casefold()
    if match := _CALL.match(low):
        return Announcement(f"It's time for {match['what'].strip()}.")
    names = {name.casefold(): (area,) for name, area in rooms.items()}
    for person in people:
        own = tuple(area for name, area in rooms.items() if (from_a_room(name) or "").casefold() == person.casefold())
        names.setdefault(person.casefold(), own)
    which = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    match = re.match(
        rf"^{_POLITE}(?:tell|let|announce (?:in|to)|broadcast (?:in|to)|say (?:in|to))(?: the| my)? (?P<to>{which})(?P<know> know)?\b(?!')(?P<rest>.*)$", low
    )
    if match and names and (rest := said[match.start("rest"):].strip()):
        if re.match(r"(?:about|a (?:story|joke)|what|who|why|how)\b", rest.casefold()):
            return None
        if re.match(r"(?:lights?|lamps?|radiators?|heating|fan|tv|telly|television|speakers?|music|blinds?|curtains?|plugs?|sockets?|door|window)\b", rest.casefold()):
            return None  # "tell the hall light to go off"
        areas = names[match["to"]]
        to = said[match.start("to"):match.end("to")]
        return Announcement(_worded(rest), areas, to, unknown=not areas, raw=rest)
    if match := _EVERYONE.match(low):
        return Announcement(_worded(said[match.start("rest"):]), raw=said[match.start("rest"):].strip(" :"))
    return None


_DONT = "don't "


def _worded(rest: str) -> str:
    """"To come down" as "Please come down"."""
    rest = rest.strip()
    if match := re.match(r"(?P<not>not )?to (?P<do>.+)$", rest, re.IGNORECASE):
        do = f"please {_DONT if match['not'] else ''}{match['do']}"
        return sentence(re.sub(r"\b(?:their|his|her)\b", "your", do))
    return sentence(re.sub(r"^(?:that|saying) ", "", rest, flags=re.IGNORECASE))


def worded(text: str) -> str:
    """What was said when asked what to say."""
    return _worded(re.sub(r"^(?:say|tell them|tell everyone|just say|um|er) ", "", _plain(text), flags=re.IGNORECASE))


_FROM_SOMEONE = re.compile(r"\b(?:i|i'm|i've|i'll|i'd|me|my|we|we're|us|our)\b", re.IGNORECASE)


def as_said(words: str, room: str | None) -> str:
    """In its own voice, "I'm leaving" would sound as if the assistant were."""
    return f"A message from {_the(room)}. {words}" if room and _FROM_SOMEONE.search(words) else words


@dataclass(frozen=True)
class Quiet:
    """When, and where, nobody should be disturbed."""

    start: time = time(19)
    end: time = time(7)
    rooms: frozenset[str] = field(default_factory=frozenset)

    def now(self, at: time) -> bool:
        if self.start <= self.end:
            return self.start <= at < self.end
        return at >= self.start or at < self.end


def say_done(told: Announcement, left_out: Sequence[str], *, child: bool = False) -> str:
    start = "Okay! " if child else ""
    if told.to:
        return f"{start}I've told {told.to}." if told.to[:1].isupper() else f"{start}I've said it in the {told.to}."
    if left_out:
        where = left_out[0] if len(left_out) == 1 else f"{', '.join(left_out[:-1])} and {left_out[-1]}"
        return f"{start}I've told everyone, except in {_the(where)}, where it's quiet time."
    return f"{start}I've told everyone."


def _the(where: str) -> str:
    return where if "'s " in where else f"the {where}"
