"""The words for putting a camera on a screen: "show me the baby monitor".

Only the whole sentence counts, so nothing can be tacked on to it. Pure code:
showing.py does the showing. A camera's picture is never described, kept or sent.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

from .watch import plain

_ASK = r"(?:(?:please|hey|ok|okay|can you|could you|will you|can i|could i|can we|let me|let's|i want to|i'd like to) )*"
_SHOW = r"(?:show(?: me| us)?|see|view|look at|look in on|check on|bring up|pull up|put up)"
_WHERE = r"(?: (?:up )?(?:on|here on) (?:the |my |our |this )?(?:screen|display|tv|telly))?"
_SEE = re.compile(rf"^{_ASK}{_SHOW} (?:the |my |our )?(?P<what>.+?){_WHERE}(?: please)?$")
_HIDE = re.compile(
    rf"^{_ASK}(?:hide|close|stop showing|stop|get rid of) (?:me )?(?:the |my |our |that )?(?P<what>.+?)(?: please)?$"
)
_ANY = frozenset({"camera", "cameras", "picture", "video", "monitor"})
_KIND = re.compile(r" (?:cameras?|cam|monitor)$")


def asked_to_see(text: str, cameras: Mapping[str, str]) -> str | None:
    """The camera asked for. `cameras` gives each name, and the camera it's for. If
    two answer to one name, neither does."""
    match = _SEE.match(plain(text))
    return _named(match["what"], cameras) if match else None


def asked_to_hide(text: str, cameras: Mapping[str, str]) -> bool:
    match = _HIDE.match(plain(text))
    return bool(match and (match["what"] in _ANY or _named(match["what"], cameras)))


def _named(said: str, cameras: Mapping[str, str]) -> str | None:
    called = [(re.sub(r"^(?:the|my|our) ", "", plain(name)), camera) for name, camera in cameras.items()]
    exact = {camera for name, camera in called if name == said}
    # "The nursery" and "the nursery camera" are the same camera
    near = exact or {
        camera for name, camera in called if _KIND.sub("", name) == _KIND.sub("", said)
    }
    return near.pop() if len(near) == 1 else None


def showing(name: str, minutes: int) -> str:
    return f"Here's {_the(name)}. It'll close in {minutes} minute{'' if minutes == 1 else 's'}."


def no_picture(name: str) -> str:
    """Someone may be relying on it, so this says plainly to go and look."""
    return f"I can't get a picture from {_the(name)}. Please go and check yourself."


HIDDEN = "I've closed the picture."


def _the(name: str) -> str:
    return name if "'" in name or plain(name).startswith(("the ", "my ", "our ")) else f"the {name}"
