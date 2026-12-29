"""The words for turning the family's screen to a page: "show me the meal plan".

Only the whole sentence counts. Pure code: board.py turns the page.
"""
from __future__ import annotations

import re

from .cameras import _ASK, _SHOW, _WHERE
from .watch import plain

REST = "rest"
_NAMES = {
    "today": ("today", "today's plan", "the day", "what's on today"),
    "week": ("week", "this week", "the week ahead", "week ahead", "calendar", "family calendar", "planner"),
    "meals": ("meals", "meal plan", "meal planner", "dinners", "menu", "what's for dinner", "what's for tea"),
    "chores": ("chores", "jobs", "chore list", "to do list", "todo list"),
    "shopping": ("shopping", "shopping list", "groceries"),
    "pinned": ("pinned", "pins", "fridge", "what's pinned", "what's on the fridge", "flyers", "photos", "pinned photos"),
    "playing": ("playing", "music", "what's playing", "what's on the speaker", "record player", "remote", "music controls"),
    "timers": ("timers", "timer", "running timers", "how long is left"),
    REST: ("corkboard", "cork board", "board", "holding screen", "main screen"),
}
_PAGES = {name: page for page, names in _NAMES.items() for name in names}
_SPOKEN = {
    "today": "today", "week": "the week", "meals": "the meal plan", "chores": "the chores",
    "shopping": "the shopping list", "pinned": "what's pinned", "playing": "what's playing",
    "timers": "the timers", REST: "the corkboard",
}
_TURN = re.compile(
    rf"^{_ASK}(?:{_SHOW}|open|go(?: back)? to|switch to) (?:the |my |our )?(?P<what>.+?){_WHERE}(?: page)?(?: please)?$"
)
NO_PINS = "Pinning photos is switched off. It can be switched on in Inglenook's settings"
NO_SCREEN = "There's no family screen open in this room."


def asked_for_page(text: str) -> str | None:
    match = _TURN.match(plain(text))
    return _PAGES.get(match["what"]) if match else None


def turned_to(page: str) -> str:
    return f"Here {'are' if page in ('chores', 'timers') else 'is'} {_SPOKEN[page]}."
