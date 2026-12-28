"""Everyday ways to say something Home Assistant knows by another name."""
from __future__ import annotations

import re
from collections.abc import Collection

from .watch import plain

_OFF_A_LIST = re.compile(
    r"^(?:(?:please|can you) )?(?:take|tick|cross|check|knock|remove|delete) (?:the )?(?P<item>[\w' ]+?) (?:off|from)(?: of| from)? (?:the |my |our )?(?P<list>[\w' ]+?)(?: list)?(?: please)?$"
)
_START = re.compile(r"^(?:(?:please|can you) )?(?:turn on|switch on|put on|start|set|run|do|activate|time for)(?: the| up)? (?P<name>.+?)(?: scene| mode)?(?: please)?$")
_TWO = re.compile(
    r"^(?P<do>(?:(?:please|can you) )?(?:turn|switch) (?:on|off)) (?:the )?(?P<one>[\w' ]+?) and (?:the )?(?P<two>[\w' ]+?)(?: please)?$"
)
_A_VERB = re.compile(
    r"^(?:turn|switch|unlock|lock|open|close|set|play|pause|stop|start|make|add|tell|show|dim|shut|disarm|arm|call|send|buy|put|activate)\b"
)


def off_a_list(text: str) -> str | None:
    """Ticked off, never deleted, so a mistake can be put back."""
    match = _OFF_A_LIST.match(plain(text))
    return f"check off {match['item']} from the {match['list']} list" if match else None


def a_scene(text: str, scenes: Collection[str]) -> str | None:
    """"Turn on film night", if the home has let a room run a scene of that name."""
    match = _START.match(plain(text))
    known = {plain(name): name for name in scenes}
    return f"activate {known[match['name']]}" if match and match["name"] in known else None


def two_things(text: str) -> tuple[str, str] | None:
    """"Turn on the lamp and the hall light" as two requests. Not if the second half is
    something else to do."""
    match = _TWO.match(plain(text))
    if match is None or _A_VERB.match(match["two"]) or " and " in match["one"]:
        return None
    return f"{match['do']} the {match['one']}", f"{match['do']} the {match['two']}"
