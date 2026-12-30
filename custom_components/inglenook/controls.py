"""What a room may ask Home Assistant to do, in the kinds the owner ticks.

Each kind maps Home Assistant intents to the device types they may touch. None
means the type needn't be checked: either there isn't one (timers, weather), or
Home Assistant's own handler can only ever reach one kind of device (music,
heating).

This is the whole list. There is no box for locks, doors, alarms, cameras, sirens
or plugs, so none can be ticked. Home Assistant calls a garage door a "cover", the same as a
blind, so for those the guard also asks what kind each one is (covers.py). Which devices of each kind can be used is set on
Home Assistant's own Expose page.

Check the names against the home-assistant-intents on the machine. A name that
doesn't match anything stays refused.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping

Intents = Mapping[str, frozenset[str] | None]

_LIGHT = frozenset({"light"})
_PLAYER = frozenset({"media_player"})
_COVER = frozenset({"cover"})
_FAN = frozenset({"fan"})

CONTROLS: Mapping[str, Intents] = {
    "lights": {
        "HassTurnOn": _LIGHT,
        "HassTurnOff": _LIGHT,
        "HassToggle": _LIGHT,
        "HassLightSet": _LIGHT,
    },
    # Speakers and TVs. No type check on most, so "pause" works without a name.
    "music": {
        "HassTurnOn": _PLAYER,
        "HassTurnOff": _PLAYER,
        "HassMediaPause": None,
        "HassMediaUnpause": None,
        "HassMediaNext": None,
        "HassMediaPrevious": None,
        "HassSetVolume": None,
    },
    # Never by its device type alone. routing.py checks that each one is a blind
    "blinds": {
        "HassTurnOn": _COVER,
        "HassTurnOff": _COVER,
        "HassSetPosition": _COVER,
    },
    "fans": {
        "HassTurnOn": _FAN,
        "HassTurnOff": _FAN,
        "HassFanSetSpeed": None,
    },
    "play_by_name": {"HassMediaSearchAndPlay": None},
    "timers": {
        "HassStartTimer": None,
        "HassCancelTimer": None,
        "HassCancelAllTimers": None,
        "HassPauseTimer": None,
        "HassUnpauseTimer": None,
        "HassIncreaseTimer": None,
        "HassDecreaseTimer": None,
        "HassTimerStatus": None,
    },
    "weather": {"HassGetWeather": None},
    "lists": {
        "HassListAddItem": None,
        "HassShoppingListAddItem": None,
        "HassShoppingListLastItems": None,
    },
    "tick_off": {
        "HassListCompleteItem": None,
        "HassShoppingListCompleteItem": None,
    },
    # Also needs a band, which the guard holds the number to
    "heating": {"HassClimateSetTemperature": None},
    "room_temperature": {"HassClimateGetTemperature": None},
}

# Harmless, and answered at home. These have no box.
ALWAYS_ON = frozenset(
    {"HassGetCurrentTime", "HassGetCurrentDate", "HassNevermind", "HassRespond"}
)

# Not Home Assistant controls, but ticked in the same place. Searching and
# follow-ups are part of answering, so they do nothing unless questions are ticked.
QUESTIONS = "questions"
WEB_SEARCH = "web_search"
FOLLOW_UPS = "follow_ups"
# "Good morning" and "what's on today", put together at home and never sent
DAY = "day"
# Alarms and reminders, kept and rung at home (reminders.py)
ALARMS = "alarms"
# "Tell everyone dinner's ready", on the home's other speakers
ANNOUNCE = "announce"
# After it asks something, hear the answer without a wake word
LISTEN = "listen"
# Apps and films on whatever TVs the home has (watch.py, finding.py)
WATCH = "watch"

# What was already allowed before there were boxes. Anything added since starts
# unticked, and so should anything added next.
DEFAULT_CONTROLS = frozenset(
    {"lights", "music", "timers", "weather", "lists", "heating", QUESTIONS}
)

# The device types a scene may change and still be run from a room. Not a cover of any
# kind, so that no scene is a way round what's asked of a blind
_SCENE_MAY_CHANGE = _LIGHT | _PLAYER


def allowed_domains(intent: str, controls: Collection[str]) -> frozenset[str] | None:
    """The device types this intent may touch, given what is ticked. None means
    any, and an empty set means the intent isn't allowed at all."""
    if intent in ALWAYS_ON:
        return None
    found: set[str] = set()
    for control in controls:
        intents = CONTROLS.get(control, {})
        if intent in intents:
            domains = intents[intent]
            if domains is None:
                return None
            found |= domains
    return frozenset(found)


def scene_is_safe(members: Collection[str] | None) -> bool:
    """May a room run a scene that changes these devices? One that locks a door
    or silences a siren may not, whoever picked it. Some scenes don't say what
    they change, and those may not either."""
    return bool(members) and all(
        member.split(".")[0] in _SCENE_MAY_CHANGE for member in members
    )
