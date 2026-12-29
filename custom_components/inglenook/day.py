"""The day ahead, put into words by plain code.

No model writes this or sees it. Nothing here may be imported by brain.py or
follow_ups.py, and a test checks that. It also means a calendar invitation from a
stranger can't slip instructions to a model.

A room can be overheard, so anything that says when the house will be empty is left
out: trips, and events that run for days.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MOST_EVENTS = 6
MOST_ITEMS = 5
ENDINGS = {1: "st", 2: "nd", 3: "rd"}

_AWAY = re.compile(
    r"\b(?:holidays?|vacation|flights?|fly(?:ing)?|airport|hotel|hostel|airbnb|away|trip|travel(?:ling)?"
    r"|abroad|camping|cruise|ferry|eurostar|check[ -]?in|house ?sitter|cat ?sitter|dog ?sitter|kennels?|cattery)\b"
    r"|\b(?:house|home|flat)(?:['\u2019]s| is| will be)? empty\b|\bempty (?:house|flat)\b|\b(?:nobody|no[ -]?one)(?:['\u2019]s| is| will be)? (?:at )?home\b",
    re.IGNORECASE,
)
# A child's day out from school doesn't empty the house. Only the word "trip" is let off,
# so "flight for the school trip" still counts
_SCHOOL_TRIP = re.compile(
    r"\b(?:school|class|nursery|year (?:\d+|one|two|three|four|five|six)|museum|permission|consent)\b.*\btrip\b"
    r"|\btrip (?:slip|letter|form|money)\b|\btrip\b.*\b(?:school|class|nursery)\b",
    re.IGNORECASE,
)
_SKIES = {
    "clear-night": "clear",
    "cloudy": "cloudy",
    "fog": "foggy",
    "hail": "hailing",
    "lightning": "stormy",
    "lightning-rainy": "stormy, with rain",
    "partlycloudy": "partly cloudy",
    "pouring": "very wet",
    "rainy": "rainy",
    "snowy": "snowy",
    "snowy-rainy": "sleety",
    "sunny": "sunny",
    "windy": "windy",
    "windy-variant": "windy and cloudy",
}
_HELLO = ("Good morning.", "Morning! I hope you slept well.", "Good morning to you.")
_HELLO_CHILD = ("Good morning!", "Good morning! Did you sleep well?", "Morning! Ready for a new day?")
_ANYTHING = (
    "Is there anything you need?",
    "Can I do anything for you?",
    "Would you like anything else?",
)


@dataclass(frozen=True)
class Event:
    """An event as a room may hear it: no place, notes or guests are ever read."""

    title: str
    start: date | datetime  # a plain date means it lasts all day
    end: date | datetime

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)


@dataclass(frozen=True)
class Weather:
    now: str | None = None
    degrees: float | None = None
    later: str | None = None
    high: float | None = None
    low: float | None = None
    rain: float | None = None  # chance, out of 100


@dataclass
class Household:
    """What was read for one report. None means it couldn't be read, which is
    said, so silence is never taken for a free day."""

    weather: Weather | None = None
    events: list[Event] | None = field(default_factory=list)
    has_calendars: bool = False
    lists: dict[str, list[str] | None] = field(default_factory=dict)


# Said every week by people who are staying in
_AT_HOME = re.compile(
    r"\btake[ -]?away\b|\bbank holidays?\b|\bholiday (?:club|homework|reading|clubs|activity|activities)\b|\baway (?:kit|shirt|strip)\b"
    r"|\btrip to (?:the |see the |our |my )?(?:dentist|doctors?|gp|vets?|shops?|supermarket|library|park|tip|dump|hairdressers?|barbers?|bank|post office)\b"
    r"|\b(?:put|throw|give|clear|tidy|pack|file|wash|lock)(?:ing)? (?:[\w']+ ){0,4}away\b",
    re.IGNORECASE,
)
LONGEST_TITLE = 300


def says_the_house_is_empty(text: str) -> bool:
    text = _AT_HOME.sub(" ", text[:LONGEST_TITLE])
    if _SCHOOL_TRIP.search(text):
        text = re.sub(r"\btrip\b", "", text, flags=re.IGNORECASE)
    return bool(_AWAY.search(text))


def gives_away_an_empty_house(event: Event) -> bool:
    return says_the_house_is_empty(event.title) or event.end - event.start > timedelta(days=1)


def day_report(
    household: Household,
    now: datetime,
    *,
    tomorrow: bool = False,
    greeting: bool = False,
    child: bool = False,
) -> str:
    """What to say."""
    day = now.date() + timedelta(days=tomorrow)
    turn = day.toordinal()
    hello = _HELLO_CHILD if child else _HELLO
    parts = [hello[turn % len(hello)]] if greeting else []
    if greeting:
        parts.append(f"It's {day:%A} the {_ordinal(day.day)} of {day:%B}.")
    parts += _weather(household.weather, tomorrow, child)
    parts += _events(household, now, day, "tomorrow" if tomorrow else "today")
    if not tomorrow:
        parts += _lists(household.lists)
    when = "tomorrow" if tomorrow else "today"
    nothing = f"I can't see anything for {when}." if child else f"I have nothing for {when}."
    return " ".join(parts) or nothing


def anything_else(day: date, *, child: bool = False) -> str:
    if child:
        return "What shall we do first?"
    return _ANYTHING[day.toordinal() % len(_ANYTHING)]


def _weather(weather: Weather | None, tomorrow: bool, child: bool) -> list[str]:
    if weather is None:
        return []
    said = []
    now, later = _SKIES.get(weather.now or ""), _SKIES.get(weather.later or "")
    if not tomorrow and weather.degrees is not None:
        said.append(f"It's {_degrees(weather.degrees)} outside" + (f" and {now}." if now else "."))
    range_ = [
        f"a {word} of {round(value)}"
        for word, value in (("high", weather.high), ("low", weather.low if tomorrow else None))
        if value is not None
    ]
    if later or range_:
        when = "Tomorrow" if tomorrow else "Today"
        looks = f" looks {later}" if later else ""
        with_ = f"{', with ' if later else ' has '}{' and '.join(range_)}" if range_ else ""
        said.append(f"{when}{looks}{with_}.")
    if (weather.rain or 0) >= 50:
        said.append(
            "It might rain, so you'll need your coat." if child else "Rain is likely, so take a coat."
        )
    return said


def _events(household: Household, now: datetime, day: date, word: str) -> list[str]:
    if not household.has_calendars:
        return []
    if household.events is None:
        return ["I couldn't check the calendar."]
    left_out = [e for e in household.events if gives_away_an_empty_house(e)]
    going: dict[tuple[str, str], Event] = {}  # one each, if it's in two calendars
    for e in household.events:
        if e not in left_out and _title(e.title) and (e.all_day or e.end > now) and (e.all_day or e.start.date() == day or day == now.date()):
            going.setdefault((_title(e.title).casefold(), str(e.start)), e)
    events = sorted(going.values(), key=lambda e: (not e.all_day, str(e.start)))  # one from last night first
    if not events:
        # Something was left out, so "nothing on" would be untrue
        return [] if left_out else [f"There's nothing in the calendar {word}."]
    names = [
        _title(e.title) + (" all day" if e.all_day else f" at {_time(e.start)}" if e.start.date() == day else f" until {_time(e.end)}")
        for e in events
    ]
    many = "One thing" if len(events) == 1 else f"{len(events)} things"
    return [f"{many} {word}: {_join(names, MOST_EVENTS)}."]


def _lists(lists: dict[str, list[str] | None]) -> list[str]:
    said = []
    for name, items in lists.items():
        if items is None:
            said.append(f"I couldn't check {_title(name)}.")
        elif kept := [_title(i) for i in items if _title(i) and not says_the_house_is_empty(i)]:
            said.append(f"{_title(name)}: {_join(kept, MOST_ITEMS)}.")
    return said


def _title(text: str) -> str:
    """Fit to read aloud: no symbols, and not somebody's essay."""
    text = " ".join(re.sub(r"[^\w\s'\u2019&,/()+-]", " ", text[:LONGEST_TITLE]).split())
    return text if len(text) <= 60 else text[:60].rsplit(" ", 1)[0]


def _join(names: Sequence[str], most: int) -> str:
    names = list(names) if len(names) <= most else [*names[:most], f"{len(names) - most} more"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _time(at: datetime) -> str:
    hour, half = at.hour % 12 or 12, "am" if at.hour < 12 else "pm"
    if (at.hour, at.minute) == (12, 0):
        return "midday"
    return f"{hour}:{at.minute:02d} {half}" if at.minute else f"{hour} {half}"


def _degrees(value: float) -> str:
    return f"{round(value)} degree{'' if abs(round(value)) == 1 else 's'}"


def _ordinal(number: int) -> str:
    if number in (11, 12, 13):
        return f"{number}th"
    return f"{number}{ENDINGS.get(number % 10, 'th')}"


def parse_events(found: Iterable[dict[str, str]], as_local) -> list[Event]:
    """Home Assistant's events. Only the title and times are taken."""
    events = []
    for event in found:
        start, end = event["start"], event["end"]
        if len(start) == 10:
            events.append(Event(event.get("summary") or "", date.fromisoformat(start), date.fromisoformat(end)))
        else:
            events.append(
                Event(
                    event.get("summary") or "",
                    as_local(datetime.fromisoformat(start)),
                    as_local(datetime.fromisoformat(end)),
                )
            )
    return events
