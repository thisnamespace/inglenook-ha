"""The week for the family's screen, laid out by plain code.

Anyone in the room can see it, so it follows the same rule as what's read aloud:
nothing that says when the house will be empty, and only an event's title and times.
No model sees any of it.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from .day import Event, gives_away_an_empty_house, says_the_house_is_empty

DAYS = 7


def shown(text: str, most: int = 60) -> str:
    """One tidy line."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    if len(text) <= most:
        return text
    cut = text[:most].rsplit(" ", 1)[0]
    return f"{cut if len(cut) > most / 2 else text[:most]}\u2026"  # a very long word is cut, not dropped


def week(
    first: date, calendars: Mapping[str, Sequence[Event]], meals: Sequence[Event]
) -> list[dict[str, Any]]:
    """Seven days, today first. `calendars` holds each calendar's events by its name."""
    days = []
    for number in range(DAYS):
        day = first + timedelta(days=number)
        found: dict[tuple[str, str], dict[str, Any]] = {}
        for name, events in calendars.items():
            for event in events:
                title = shown(event.title)
                # One that began last night and isn't over is on today too
                carried = number == 0 and not event.all_day and _day(event.start) < day and event.end > _start_of(day, event.end)
                if not title or _day(event.start) != day and not carried or gives_away_an_empty_house(event):
                    continue
                time = None if event.all_day else f"to {event.end:%H:%M}" if carried else f"{event.start:%H:%M}"
                same = found.setdefault(
                    (title.casefold(), str(event.start)), {"time": time, "title": title, "who": [], "ends": None if event.all_day else event.end.isoformat()}
                )
                if name and name not in same["who"]:  # one event in two people's calendars
                    same["who"].append(name)
        days.append(
            {
                "date": day.isoformat(),
                "events": sorted(found.values(), key=lambda e: ("" if e["time"] is None else f" {e['time']}" if e["time"].startswith("to") else e["time"], e["title"])),
                "meals": [shown(m.title) for m in meals if _day(m.start) == day and m.title.strip()],
            }
        )
    return days


def coming_up(first: date, calendars: Mapping[str, Sequence[Event]], most: int = 5) -> list[dict[str, Any]]:
    """The next few things after this week. What comes round every week isn't news, so
    anything with the same name twice is left out."""
    after = first + timedelta(days=DAYS)
    found: dict[str, dict[date, Event]] = {}
    for events in calendars.values():
        for event in events:
            if (title := shown(event.title)) and _day(event.start) >= first:
                found.setdefault(title.casefold(), {})[_day(event.start)] = event
    once = [event for days in found.values() if len(days) == 1 for event in days.values()]
    soon = sorted((each for each in once if _day(each.start) >= after and not gives_away_an_empty_house(each)), key=lambda each: (_day(each.start), each.title))
    return [{"date": _day(each.start).isoformat(), "title": shown(each.title)} for each in soon[:most]]


def _start_of(day: date, like: datetime) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=like.tzinfo)


def items(found: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """What's on a list, without anything that gives away a trip."""
    return [
        {"uid": item["uid"], "text": shown(item["summary"])}
        for item in found
        if item.get("uid") and shown(item.get("summary") or "") and not says_the_house_is_empty(item["summary"])
    ]


def _day(at: date | datetime) -> date:
    return at.date() if isinstance(at, datetime) else at
