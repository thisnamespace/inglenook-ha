"""Which settings are together on which page. Configure opens on a short menu, in the words the
family's app uses for the same things, and each row is one page.

Where a setting is kept hasn't moved. `where` is the part of the options it's in, so a page can
have some of one part and some of another, and saving a page leaves everything else as it was.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from homeassistant.data_entry_flow import section

from . import safety
from .const import (
    CONF_ALOUD,
    CONF_ALWAYS,
    CONF_ASKING,
    CONF_BLOCKED_SITES,
    CONF_CALENDARS,
    CONF_CAMERAS,
    CONF_CHILDREN,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_FAMILY,
    CONF_GUEST_ALLERGIES,
    CONF_GUEST_BEDTIMES,
    CONF_GUEST_CALENDARS,
    CONF_GUEST_CERTIFICATE,
    CONF_GUEST_CERTIFICATE_KEY,
    CONF_GUEST_CHILDREN,
    CONF_GUEST_CONTACTS,
    CONF_GUEST_FOOD,
    CONF_GUEST_HOST,
    CONF_GUEST_LET_IN,
    CONF_GUEST_MINUTES,
    CONF_GUEST_PORT,
    CONF_GUEST_ROOMS,
    CONF_GUEST_SHARED_ROOMS,
    CONF_GUEST_THERMOSTATS,
    CONF_GUEST_WIFI,
    CONF_GUEST_WIFI_PASSWORD,
    CONF_GUESTS,
    CONF_GUESTS_ON,
    CONF_LEVEL,
    CONF_LISTS,
    CONF_MODEL,
    CONF_NAME,
    CONF_NEVER,
    CONF_PHONES,
    CONF_PHONES_ON,
    CONF_PHONES_SPOKEN,
    CONF_PHONES_TAKE_DOWN,
    CONF_PHONES_WHO_COUNTS,
    CONF_PRIVATE_WORDS,
    CONF_SAFETY,
    CONF_SCENES,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_CHORES,
    CONF_SCREEN_DAYS,
    CONF_SCREEN_HOOKS,
    CONF_SCREEN_LOOK,
    CONF_SCREEN_MEALS,
    CONF_SCREEN_ON,
    CONF_SCREEN_PICTURE,
    CONF_SCREEN_PINS,
    CONF_SCREEN_PLAYING,
    CONF_SCREEN_REST,
    CONF_SCREEN_SEND,
    CONF_SCREEN_SEND_TV,
    CONF_SCREEN_SHOPPING,
    CONF_SCREEN_WEATHER,
    CONF_SERVICES,
    CONF_SHARED,
)

ALL = None  # every setting in that part


@dataclass(frozen=True)
class Some:
    where: str | None  # the part of the options they're in, or None for those in no part
    keys: tuple[str, ...] | None = ALL
    under: str = ""  # the fold on the page that they're in, or nothing for the top of it


PEOPLE, ROOMS, CONNECTIONS, SCREENS, PHONES, GUESTS, AI, SAFETY = "people", "rooms", "connections", "screens", "phones", "guests", "ai", "safety"

PAGES: dict[str, tuple[Some, ...]] = {
    PEOPLE: (
        Some(None, (CONF_FAMILY,)),
        Some(CONF_CHILDREN, under="children"),
        Some(CONF_SCREEN, (CONF_SCREEN_HOOKS,), "coming_and_going"),
        Some(CONF_PHONES, (CONF_PHONES_WHO_COUNTS,), "coming_and_going"),
    ),
    ROOMS: (
        Some(None, (CONF_NAME, CONF_CONTROLS, CONF_SCENES, CONF_CLIMATE_MIN, CONF_CLIMATE_MAX, CONF_SHARED)),
        Some(CONF_ALOUD, under="aloud"),
    ),
    CONNECTIONS: (
        Some(CONF_SCREEN, (CONF_SCREEN_CALENDARS, CONF_SCREEN_MEALS, CONF_SCREEN_CHORES, CONF_SCREEN_SHOPPING, CONF_SCREEN_WEATHER), "shown"),
        Some(None, (CONF_CALENDARS, CONF_LISTS), "said"),
        Some(CONF_SERVICES, under="services"),
    ),
    SCREENS: (
        Some(CONF_SCREEN, (CONF_SCREEN_ON, CONF_SCREEN_LOOK, CONF_SCREEN_DAYS, CONF_SCREEN_PLAYING, CONF_SCREEN_PINS, CONF_SCREEN_REST)),
        Some(CONF_SCREEN, (CONF_SCREEN_PICTURE, CONF_SCREEN_SEND_TV, CONF_SCREEN_SEND), "tv"),
        Some(CONF_CAMERAS, under="cameras"),
    ),
    PHONES: (Some(CONF_PHONES, (CONF_PHONES_ON, CONF_PHONES_TAKE_DOWN, CONF_PHONES_SPOKEN)),),
    GUESTS: (
        Some(CONF_GUESTS, (CONF_GUESTS_ON, "babysitter", "grandparent", "friend")),
        Some(CONF_GUESTS, (CONF_GUEST_CONTACTS, CONF_GUEST_BEDTIMES, CONF_GUEST_CHILDREN, CONF_GUEST_FOOD, CONF_GUEST_ALLERGIES, CONF_GUEST_CALENDARS), "told"),
        Some(CONF_GUESTS, (CONF_GUEST_ROOMS, CONF_GUEST_SHARED_ROOMS, CONF_GUEST_THERMOSTATS, CONF_GUEST_MINUTES), "works"),
        Some(CONF_GUESTS, (CONF_GUEST_WIFI, CONF_GUEST_WIFI_PASSWORD, CONF_GUEST_LET_IN, CONF_GUEST_PORT, CONF_GUEST_HOST, CONF_GUEST_CERTIFICATE, CONF_GUEST_CERTIFICATE_KEY), "network"),
    ),
    AI: (
        Some(None, (CONF_ASKING, CONF_DAILY_LIMIT, CONF_MODEL, CONF_ALWAYS, CONF_NEVER, CONF_LEVEL)),
        Some(None, (CONF_PRIVATE_WORDS, CONF_BLOCKED_SITES), "private"),
    ),
    SAFETY: (
        Some(CONF_SAFETY, (safety.PHONES, safety.ALERT_EMERGENCY, safety.ALERT_CRISIS)),
        Some(CONF_SAFETY, (safety.NUMBER, safety.GAS_LINE, safety.LISTENER, safety.CHILD_LISTENER, safety.HARM_HELPLINE), "numbers"),
        Some(CONF_SAFETY, (safety.WAKE_FOR, safety.TELL_FOR, safety.SAY_ALOUD, safety.LEAVE_OUT), "sensors"),
    ),
}

# Nothing else about these is asked until they're switched on
SWITCHES = {SCREENS: (CONF_SCREEN, CONF_SCREEN_ON), PHONES: (CONF_PHONES, CONF_PHONES_ON), GUESTS: (CONF_GUESTS, CONF_GUESTS_ON)}


def is_on(page: str, options: Mapping[str, Any]) -> bool:
    if page not in SWITCHES:
        return True
    where, key = SWITCHES[page]
    return options.get(where, {}).get(key) is True


def form(page: str, every: Mapping[str | None, vol.Schema], on: bool) -> vol.Schema:
    """One page, from the boxes of every part. A part's own order is kept to where a page has all of it."""
    top: dict[Any, Any] = {}
    folds: dict[str, dict[Any, Any]] = {}
    for some in PAGES[page]:
        boxes = every[some.where].schema
        if not on and some.where == SWITCHES[page][0]:
            boxes = {marker: box for marker, box in boxes.items() if marker == SWITCHES[page][1]}
        order = list(some.keys) if some.keys else []
        picked = sorted((marker for marker in boxes if not order or marker in order), key=lambda each: order.index(each) if order else 0)
        (folds.setdefault(some.under, {}) if some.under else top).update({marker: boxes[marker] for marker in picked})
    return vol.Schema({**top, **{vol.Optional(name): section(vol.Schema(boxes), {"collapsed": True}) for name, boxes in folds.items() if boxes}})


def merged(page: str, options: Mapping[str, Any], given: Mapping[str, Any], *, on: bool = True) -> dict[str, Any]:
    """The options with one page of them changed. A box that was cleared is taken out. One that
    wasn't on the page is left as it was, and so is a whole fold that wasn't sent."""
    now = {key: dict(value) if isinstance(value, Mapping) else value for key, value in options.items()}
    for some in PAGES[page]:
        sent = given.get(some.under) if some.under else given
        if sent is None:
            continue
        into = now if some.where is None else now.setdefault(some.where, {})
        mine = some.keys or tuple({*into, *sent})
        for key in mine:
            if key in sent:
                into[key] = sent[key]
            elif on or some.where != SWITCHES[page][0]:
                into.pop(key, None)
        if some.where is not None and not into:
            del now[some.where]
    return now
