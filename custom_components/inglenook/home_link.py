"""What the two halves of the home link share: who is asking, what they may work, and how to
say no. The link itself is in home_link_door.py, and what it works is in home_control.py."""
from __future__ import annotations

from dataclasses import dataclass

LIGHT, MUSIC, HEATING, BLIND, SCENE = "light", "music", "heating", "blind", "scene"
LOCK, GARAGE, ALARM = "lock", "garage", "alarm"
PLAIN = frozenset({LIGHT, MUSIC, HEATING, BLIND, SCENE})  # ticked by kind, and work straight away
GUARDED = frozenset({LOCK, GARAGE, ALARM})  # ticked one by one, and need a pass each time
AUTOMATIONS = "automations"
CHARTS, SPOKEN, VISITORS, LOGOS = "charts", "spoken", "visitors", "logos"  # link_extras.py
PIN = "pin"  # phone_pins.py
SERVICES, PHOTOS = "services", "photos"  # two ticks for what a phone asks for as one thing (abilities.py)
ABILITIES = ("abilities", "do")
EXTRAS = (CHARTS, SPOKEN, VISITORS, LOGOS, PIN, SERVICES, PHOTOS)


def also(kinds: frozenset[str]) -> list[str]:
    """What a phone is told it has, in the words it asks with."""
    return [each for each in EXTRAS if each in kinds and each not in (SERVICES, PHOTOS)] + [*ABILITIES] * bool(kinds & {SERVICES, PHOTOS})


@dataclass(frozen=True)
class May:
    """What an administrator has ticked for one phone. Nothing, until they do."""

    kinds: frozenset[str] = frozenset()  # from PLAIN and EXTRAS, and AUTOMATIONS
    things: frozenset[str] = frozenset()  # each lock, garage door and alarm, by its entity id


@dataclass(frozen=True)
class Phone:
    """A phone that has been checked. Its message opened, and the signature was its own."""

    id: str
    name: str
    person: str
    child: bool = True  # until it's known that they aren't
    linked: bool = False  # an administrator has said yes to it
    may: May = May()


class Refused(Exception):
    """Say no, with one of the contract's words, such as "not_allowed"."""

    def __init__(self, error: str, status: int = 403) -> None:
        super().__init__(error)
        self.error, self.status = error, status
