"""Who's home, for the hooks under the framed board. Plain rules, with nothing of Home
Assistant's in them, so they can be tested by themselves.

Where somebody is comes from Home Assistant. The calendar only says why and until when,
because a calendar is a plan and not where anybody is."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

_HOME, _AWAY = "home", "not_home"
_QUIET = timedelta(hours=24)  # a phone that hasn't been heard from in this long could be anywhere


@dataclass(frozen=True)
class Person:
    name: str
    at: str  # "home", "not_home", a place the home has named, or nothing anybody knows
    signs_in: bool  # has a sign-in of their own, and has said yes to being shown
    heard: datetime  # when their phone last said anything


def hooks(people: Sequence[Person], events: Sequence[Mapping[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """One for each person: home, out, or None when it isn't known. `events` are today's.

    There are none at all unless somebody with a sign-in is known to be home. Otherwise a
    glance through the window would say that the house is empty, or the children are alone."""
    if not any(each.signs_in and each.at == _HOME for each in people):
        return []
    return [_hook(each, events, now) for each in people]


def _hook(person: Person, events: Sequence[Mapping[str, Any]], now: datetime) -> dict[str, Any]:
    if person.at == _HOME:
        return {"name": person.name, "home": True, "where": "Home", "until": None}
    if person.at in ("", "unknown", "unavailable") or now - person.heard > _QUIET:
        return {"name": person.name, "home": None, "where": "Not sure", "until": None}
    doing = next((each for each in events if _on_now(each, person.name, now)), None)
    where = person.at if person.at != _AWAY else doing["title"] if doing else "Out"
    until = f"until about {datetime.fromisoformat(doing['ends']):%H:%M}" if doing else None
    return {"name": person.name, "home": False, "where": where, "until": until}


def _on_now(event: Mapping[str, Any], name: str, now: datetime) -> bool:
    if not event["time"] or not event["ends"] or name.casefold() not in (each.casefold() for each in event["who"]):
        return False
    # "to 09:00" began last night
    begun = event["time"].startswith("to ") or event["time"] <= f"{now:%H:%M}"
    return begun and now < datetime.fromisoformat(event["ends"])
