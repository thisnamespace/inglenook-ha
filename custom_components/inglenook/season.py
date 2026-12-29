"""What's special about the week ahead, for a board that changes with it.

Worked out here from the date and the calendars already on the board. Nothing is looked up,
nothing is sent anywhere, and no model sees it. Only a first name is used from a birthday,
and never an age. A birthday that's a surprise gives nothing away.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from .day import Event, gives_away_an_empty_house
from .planner import DAYS, shown

BIRTHDAY, CHRISTMAS, EASTER, NEW_YEAR, HALLOWEEN, BONFIRE, FESTIVAL = KINDS = ("birthday", "christmas", "easter", "new_year", "halloween", "bonfire", "festival")
_BOXING_DAY = {"AU", "CA", "GB", "IE", "NZ", "ZA"}
_LONGEST_NAME = 18
_AGE = r"(?:\d+(?:st|nd|rd|th)?\s+)?"
_BIRTHDAY = re.compile(rf"^(?:(?P<whose>.+?)(?:['\u2019]s?)?\s+{_AGE}(?:birthday|b-?day)|(?:happy\s+)?(?:birthday|b-?day)[\s:,\u2013-]+(?P<who>.+?))[\s!.]*$", re.IGNORECASE)
# Their dates go by the moon, by the country or by the community, so they're the family's to put
# in a calendar and not ours to work out
_FESTIVAL = re.compile(
    r"^(?:happy\s+)?(?:eid(?:[ -](?:al|ul)[ -]\w+)?|ramadan(?: (?:begins|starts))?|diwali|deepavali|holi|navratri|vaisakhi|guru nanak(?:'s|\u2019s)? (?:birthday|gurpurab)"
    r"|hanukkah|chanukah|rosh hashanah|yom kippur|passover|pesach|purim|sukkot|(?:lunar|chinese) new year|mid[ -]autumn festival|nowruz|vesak|wesak|kwanzaa"
    r"|orthodox (?:easter|christmas)|st\.? (?:david|patrick|george|andrew)(?:'s|\u2019s) day|thanksgiving|mother(?:'s|\u2019s|ing) (?:day|sunday)|father(?:'s|\u2019s) day|pancake day)[\s!.]*$",
    re.IGNORECASE,
)
_SECRET = re.compile(r"\b(?:surprise|secret|shh+|present|gift|don['\u2019]?t tell)\b", re.IGNORECASE)


def easter(year: int) -> date:
    """Easter Sunday, as the Western churches keep it. (Butcher's method.)"""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return date(year, month, day + 1)


def season(day: date, south: bool = False) -> str:
    """By whole months, as the weather people do."""
    number = (day.month % 12 // 3 + (2 if south else 0)) % 4
    return ("winter", "spring", "summer", "autumn")[number]


def _marked(day: date, country: str | None) -> tuple[str, str] | None:
    """What everybody calls this day."""
    away = (day - easter(day.year)).days
    if away in (-2, 0, 1):
        return EASTER, {-2: "Good Friday", 0: "Easter Sunday", 1: "Easter Monday"}[away]
    found = {
        (12, 24): (CHRISTMAS, "Christmas Eve"), (12, 25): (CHRISTMAS, "Christmas Day"),
        (12, 31): (NEW_YEAR, "New Year\u2019s Eve"), (1, 1): (NEW_YEAR, "New Year\u2019s Day"), (10, 31): (HALLOWEEN, "Halloween"),
    }.get((day.month, day.day))
    if (day.month, day.day) == (12, 26) and country in _BOXING_DAY:
        return CHRISTMAS, "Boxing Day"
    if (day.month, day.day) == (11, 5) and country == "GB":
        return BONFIRE, "Bonfire Night"
    return found


def whose_birthday(title: str) -> str | None:
    """A first name, or nothing if it isn't a birthday, or is one to keep quiet about. An
    empty name means it is one, and it can't tell whose."""
    if _SECRET.search(title) or not (found := _BIRTHDAY.match(shown(title))):
        return None
    name = (found["whose"] or found["who"]).strip()
    name = re.sub(rf"\s+{_AGE}$|\s+\d+$", "", name).strip()
    return name if len(name) <= _LONGEST_NAME and not re.search(r"\d", name) else ""


def theme(
    first: date, calendars: Mapping[str, Sequence[Event]], wanted: Collection[str] = KINDS, *, country: str | None = None, south: bool = False
) -> dict[str, Any]:
    """Which picture the week has, what it's called, and the days to mark. The family's own
    birthdays come before anything on everybody's calendar."""
    marks: dict[str, dict[str, str]] = {}
    names: list[str] = []
    for number in range(DAYS):
        day = first + timedelta(days=number)
        if (found := _marked(day, country)) and found[0] in wanted:
            marks[day.isoformat()] = {"kind": found[0], "name": found[1]}
        if FESTIVAL in wanted and day.isoformat() not in marks and (kept := next((e for e in _all_day_on(day, calendars) if _FESTIVAL.match(shown(e.title))), None)):
            marks[day.isoformat()] = {"kind": FESTIVAL, "name": shown(kept.title)}
        if BIRTHDAY not in wanted:
            continue
        here = [name for event in _all_day_on(day, calendars) if (name := whose_birthday(event.title)) is not None]
        for name in dict.fromkeys(here):
            if name not in names:
                names.append(name)
            marks[day.isoformat()] = {"kind": BIRTHDAY, "name": f"{_of(name)} birthday" if name else "A birthday"}
        if len(set(here)) > 1:
            marks[day.isoformat()] = {"kind": BIRTHDAY, "name": "Birthdays"}
    kinds = {each["kind"] for each in marks.values()}
    if names:
        title = f"{_of(names[0])} birthday week" if len(names) == 1 and names[0] else "A birthday week" if len(names) == 1 else "A week of birthdays"
    else:
        title = "Christmas week" if CHRISTMAS in kinds else "Easter week" if EASTER in kinds else "This week"
    scene = season(first, south)
    if not names:
        scene = CHRISTMAS if CHRISTMAS in kinds else EASTER if EASTER in kinds else scene
    return {"scene": scene, "party": bool(names), "title": title, "days": marks}


def _of(name: str) -> str:
    return f"{name}\u2019" if name.endswith("s") else f"{name}\u2019s"


def _all_day_on(day: date, calendars: Mapping[str, Sequence[Event]]) -> list[Event]:
    return [
        event
        for events in calendars.values()
        for event in events
        if event.all_day and (event.start.date() if isinstance(event.start, datetime) else event.start) == day and not gives_away_an_empty_house(event)
    ]
