"""A starting point for how private a home wants to be. It only ticks boxes, and each
one can still be changed.

No level picks a camera, a calendar, a scene or a child's app, or sets the heating
limits, so those stay off until the home chooses them. None can add a lock, door or
alarm, because there is no box for one.
"""
from __future__ import annotations

from collections.abc import Mapping

from .controls import (
    ALARMS, ANNOUNCE, CONTROLS, DAY, DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN, QUESTIONS, WATCH, WEB_SEARCH,
)
from .permission import EACH_TIME, LEARN

PRIVATE, BALANCED, OPEN = "private", "balanced", "open"

LEVELS: Mapping[str, tuple[frozenset[str], str]] = {
    # Nothing is sent to an AI. The calendar and lists are read at home, once they're picked
    PRIVATE: ((DEFAULT_CONTROLS | {DAY, ALARMS}) - {QUESTIONS}, EACH_TIME),
    BALANCED: (DEFAULT_CONTROLS | {DAY, ALARMS, ANNOUNCE, LISTEN}, LEARN),
    OPEN: (frozenset({*CONTROLS, ALARMS, ANNOUNCE, WATCH, DAY, QUESTIONS, WEB_SEARCH, FOLLOW_UPS, LISTEN}), LEARN),
}
