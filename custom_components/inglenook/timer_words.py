"""Everyday ways to ask for a timer, put the way Home Assistant understands.

It knows "set a 5 minute timer for pasta" but not "set a pasta timer for 5 minutes". Left
alone, that would go on to be looked up. The numbers are left as they were said.
"""
from __future__ import annotations

import re

from .watch import plain

_LONG = r"(?P<long>(?:[\w-]+ ){1,4}(?:hours?|minutes?|mins?|seconds?|secs?)(?: (?:and )?(?:[\w-]+ ){1,3}(?:minutes?|mins?|seconds?|secs?))?)"
_SET = r"^(?:(?:please|can you|could you|will you) )?(?:set|start|create|put on)(?: me| us)? (?:an? |the |my )?"
_END = r"(?: please)?$"
_WAYS = (
    re.compile(rf"{_SET}(?P<name>(?!\d|(?:an?|the|my) timer)[\w' -]+?) timer (?:for|of) {_LONG}{_END}"),
    re.compile(rf"{_SET}timer for (?P<name>(?!\d)(?:the |my )?[\w' -]+?) for {_LONG}{_END}"),
    re.compile(rf"{_SET}timer (?:for|of) {_LONG} for (?:the |my )?(?P<name>[\w' -]+?){_END}"),
)
_NUMBER = re.compile(r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|\w+teen|twenty|thirty|forty|fifty|sixty|half|hours?|minutes?|seconds?)\b")


def reworded(text: str) -> str | None:
    """The same timer in Home Assistant's words, or None if there's no need."""
    for way in _WAYS:
        if (match := way.match(plain(text))) and not _NUMBER.search(match["name"]):
            long = re.sub(r"\bmins?\b", "minutes", re.sub(r"\bsecs?\b", "seconds", match["long"]))
            name = re.sub(r"^(?:the|my) ", "", match["name"])
            return f"set a timer named {name} for {long}"
    return None
