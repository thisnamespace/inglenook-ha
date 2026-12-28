"""Times as people say them: "half seven", "tomorrow at 9", "in 20 minutes".

Nothing here guesses silently. Whatever is worked out is said back in full, morning or
evening included, so a wrong guess is heard straight away.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .day import _ordinal

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"
)
_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "twenty five": 25, "thirty five": 35, "forty five": 45, "fifty five": 55, "a": 1, "an": 1,
}
_NUM = r"(?:\d+|" + "|".join(sorted((w for w in _WORDS if len(w) > 2), key=len, reverse=True)) + r"|an?)"
_HOUR = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_AP = r"(?:[ap]\.? ?m\b\.?)"
_DAY = "(?:" + "|".join(DAYS) + ")"
_MONTH = "(?:" + "|".join(_MONTHS) + ")"
_LEAD = r"(?:(?:at|for|by|around|about) )?"
FAR = timedelta(days=366)


@dataclass
class Said:
    """The pieces of a time, as they were said."""

    offset: timedelta | None = None
    hour: int | None = None
    minute: int = 0
    half: str | None = None  # "am" or "pm", or None if it wasn't said
    exact: bool = False  # said on the 24-hour clock
    part: str | None = None  # morning, afternoon, evening, night
    day: date | None = None
    days: tuple[int, ...] = ()  # which weekdays it repeats on
    seen: set[str] = field(default_factory=set)


def _n(text: str) -> int:
    text = text.strip()
    return int(text) if text.isdigit() else _WORDS[text]


def _offset(match: re.Match, _now: datetime) -> dict:
    unit = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks", "s": "seconds"}
    if match["half"]:
        return {"offset": timedelta(minutes=30)}
    gone = timedelta(**{unit[match["unit"][0]]: _n(match["n"])})
    if match["and_half"]:
        gone += timedelta(**{unit[match["unit"][0]]: 1}) / 2
    if match["n2"]:
        gone += timedelta(minutes=_n(match["n2"]))
    return {"offset": gone}


def _digits(match: re.Match, _now: datetime) -> dict | None:
    hour, minute, half = int(match["h"]), int(match["m"]), match["ap"]
    if hour > 23 or minute > 59 or half and not 0 < hour < 13:
        return None
    exact = not half and (hour > 12 or hour == 0 or match["h"].startswith("0"))
    return {"hour": hour, "minute": minute, "half": half and f"{half[0]}m", "exact": exact}


def _hour(match: re.Match, _now: datetime) -> dict | None:
    found, hour = match.groupdict(), _n(match["h"])
    half = found.get("ap")
    if hour > 23 or half and not 0 < hour < 13:
        return None
    minute = _n(found["m"]) if found.get("m") else 0
    if minute > 59:
        return None
    return {"hour": hour, "minute": minute, "half": half and f"{half[0]}m", "exact": hour > 12 or hour == 0}


def _past_or_to(match: re.Match, _now: datetime) -> dict | None:
    hour, half = _n(match["h"]), match["ap"]
    if not 0 < hour < 13:
        return None
    if match["half"]:
        minute = 30
    else:
        minute = 15 if match["n"] == "quarter" else _n(match["n"])
        if minute > 59:
            return None
        if match["to"] == "to":
            hour, minute = 12 if hour == 1 else hour - 1, 60 - minute
    return {"hour": hour, "minute": minute, "half": half and f"{half[0]}m"}


def _named_time(match: re.Match, _now: datetime) -> dict:
    return {"hour": 0 if match["name"] == "midnight" else 12, "exact": True}


def _part(match: re.Match, now: datetime) -> dict:
    said = match["part"]
    if said == "tonight":
        return {"part": "night", "day": now.date()}
    today = {"day": now.date()} if match[0].startswith("this ") else {}
    return {"part": said, **today}


def _near_day(match: re.Match, now: datetime) -> dict:
    if match["near"]:
        return {"day": now.date() + timedelta(days=match["near"] == "tomorrow")}
    ahead = (DAYS.index(match["day"]) - now.weekday()) % 7
    return {"day": now.date() + timedelta(days=ahead or 7)}


def _dated(match: re.Match, now: datetime) -> dict | None:
    number = int(match["n"] or match["n2"])
    month = match["month"] or match["month2"]
    for step in range(13):
        month_at = _MONTHS.index(month) + 1 if month else (now.month + step - 1) % 12 + 1
        year = now.year + ((step > 0) if month else (now.month + step - 1) // 12)
        try:
            day = date(year, month_at, number)
        except ValueError:
            continue
        if day >= now.date():
            return {"day": day}
    return None


def _every(match: re.Match, _now: datetime) -> dict:
    said = match[0]
    if "weekday" in said:
        return {"days": (0, 1, 2, 3, 4)}
    if "weekend" in said:
        return {"days": (5, 6)}
    if named := re.findall(_DAY, said):
        return {"days": tuple(sorted({DAYS.index(day) for day in named}))}
    part = match["part"]
    return {"days": tuple(range(7)), **({"part": part} if part and part != "day" else {})}


# Tried in this order, each at the start of what's left
_PIECES = [
    (re.compile(pattern), read)
    for pattern, read in (
        (rf"(?:in|for) (?:(?P<half>half an hour|half hour)|(?P<n>{_NUM}) (?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)(?P<and_half> and a half)?(?: (?:and )?(?P<n2>{_NUM}) (?:minutes?|mins?))?)(?:'s time| time)?\b", _offset),
        (rf"(?:every|each) (?:(?:single )?(?P<part>day|morning|afternoon|evening|night)|weekdays?|weekends?|{_DAY}s?(?:(?:,? and|,) (?:every )?{_DAY}s?)*)\b|(?:on )?(?:weekdays|weekends|{_DAY}s)\b|daily\b", None),
        (rf"{_LEAD}(?P<h>\d{{1,2}})(?::|\.)(?P<m>\d{{2}})(?!\d) ?(?P<ap>{_AP})?", _digits),
        (rf"{_LEAD}(?:(?P<half>half)(?: past)?|(?P<n>quarter|{_NUM})(?: minutes?)? (?P<to>past|to)) (?P<h>{_HOUR})\b(?: o'clock)?(?: ?(?P<ap>{_AP}))?", _past_or_to),
        (rf"{_LEAD}(?P<h>{_HOUR}) (?P<m>\d{{2}}|fifteen|twenty five|twenty|thirty five|thirty|forty five|forty|fifty five|fifty|ten)\b(?! (?:minutes?|mins?|hours?|days?))(?: ?(?P<ap>{_AP}))?", _hour),
        (rf"{_LEAD}(?P<h>{_HOUR}) ?(?P<ap>{_AP})", _hour),
        (rf"{_LEAD}(?P<h>{_HOUR}) o'clock\b(?: ?(?P<ap>{_AP}))?", _hour),
        (r"(?:at |by |around )?(?P<name>noon|midday|midnight)\b", _named_time),
        (rf"(?:at|for|by|around) (?P<h>{_HOUR})\b(?!:|\.\d| (?:minutes?|mins?|hours?|days?|weeks?|people|of|or|more)\b)", _hour),
        (r"(?:in the |this |at |on the )?(?P<part>morning|afternoon|evening|night|tonight)\b", _part),
        (rf"(?:(?:for )?(?P<near>today|tomorrow)\b(?!')|(?:on |this |next |for )+(?P<day>{_DAY})\b(?!'))", _near_day),
        (rf"(?:on )?(?:the )?(?:(?P<n>\d{{1,2}})(?:st|nd|rd|th)(?: (?:of )?(?P<month>{_MONTH}))?|(?P<month2>{_MONTH}) (?:the )?(?P<n2>\d{{1,2}})(?:st|nd|rd|th)?)\b", _dated),
    )
]
_PIECES[1] = (re.compile(_PIECES[1][0].pattern.replace("|daily", r"|daily")), _every)


def tidy(text: str) -> str:
    """Lower case, with the marks that matter in a time left in."""
    text = text.casefold().replace("\u2019", "'").replace("o clock", "o'clock")
    text = re.sub(r"(?<=\d)[ap]\.m\.?", lambda m: f" {m[0][0]}m", text)
    text = re.sub(r"\b([ap])\. ?m\.?(?=\W|$)", r"\1m", text)
    text = re.sub(r"[?!;\"]|(?<!\d)\.|\.(?!\d)|,(?!\d)", " ", text)
    return " ".join(text.split())


def _read(text: str, now: datetime, bare: bool) -> tuple[Said, str]:
    """As many pieces of a time as the start of this holds, and what's left after them."""
    said, left = Said(), text
    while left:
        for pattern, read in _PIECES:
            match = pattern.match(left)
            found = match and read(match, now)
            if not found or said.seen & (new := set(found) - {"day"} | ({"day"} if "day" in found and said.day else set())):
                continue
            for key, value in found.items():
                setattr(said, key, value)
            said.seen |= set(found)
            left = left[match.end():].strip(" ,")
            break
        else:
            if bare and "hour" not in said.seen and (match := re.match(rf"(?P<h>{_HOUR})\b", left)) and (found := _hour(match, now)):
                said.__dict__.update(found)
                said.seen |= set(found)
                left = left[match.end():].strip(" ,")
                continue
            return said, left
    return said, left


def at_the_start(text: str, now: datetime) -> tuple[Said, str] | None:
    said, left = _read(text, now, bare=False)
    return (said, left) if said.seen else None


def at_the_end(text: str, now: datetime) -> tuple[str, Said] | None:
    """The longest time that this ends with, and what came before it."""
    words = text.split()
    for start in range(len(words)):
        said, left = _read(" ".join(words[start:]), now, bare=False)
        if said.seen and not left:
            return " ".join(words[:start]), said
    return None


def the_whole(text: str, now: datetime) -> Said | None:
    """An answer to "what time?", where a bare number will do."""
    said, left = _read(re.sub(r"^(?:um |er |at about |make it |let's say |say )+", "", text), now, bare=True)
    return said if said.seen and not left else None


_PART_AT = {"morning": 9, "afternoon": 14, "evening": 18, "night": 20}


def settle(said: Said, now: datetime, *, waking: bool, alarm: bool) -> datetime | None:
    """The moment meant, or None if there's no telling or it has gone. `waking` is for
    "wake me at 7", which is always the morning."""
    if said.offset is not None:
        # Set by the clock on the wall for days, and by the minute for anything shorter
        if said.offset.days and not said.offset.seconds and said.hour is not None:
            day = now.date() + timedelta(days=said.offset.days)
            return settle(Said(hour=said.hour, minute=said.minute, half=said.half, exact=said.exact, part=said.part, day=day, seen={"hour"}), now, waking=waking, alarm=alarm)
        at = _add(now, said.offset)
        return at if timedelta() < said.offset <= FAR else None
    if said.hour is None:
        if alarm or not (said.day or said.days or said.part):
            return None
        hours = [_PART_AT[said.part or "morning"]]
        minute = 0
    else:
        hours, minute = _hours(said, waking=waking, alarm=alarm), said.minute
    days = [said.day] if said.day else [now.date() + timedelta(days=n) for n in range(8)]
    if said.days:
        days = [day for day in days if day.weekday() in said.days]
    # Midnight tonight is the start of tomorrow
    if said.day and hours == [0] and said.day == now.date():
        days = [said.day + timedelta(days=1)]
    found = [
        at for day in days for hour in hours
        if (at := datetime.combine(day, time(hour, minute), now.tzinfo)).timestamp() > now.timestamp()
    ]
    if not found:
        return None
    sociable = [at for at in found if 7 <= at.hour < 22]
    first = min(found, key=datetime.timestamp)
    if not alarm and len(hours) > 1 and sociable:
        first = min(sociable, key=datetime.timestamp)
    return first if first.timestamp() - now.timestamp() <= FAR.total_seconds() else None


def _add(now: datetime, offset: timedelta) -> datetime:
    """Real time, so a clock change in between doesn't move it."""
    return datetime.fromtimestamp(now.timestamp() + offset.total_seconds(), now.tzinfo)


def _hours(said: Said, *, waking: bool, alarm: bool) -> list[int]:
    hour = said.hour
    if said.exact or hour is None:
        return [hour or 0]
    early, late = hour % 12, hour % 12 + 12
    if said.half:
        return [early if said.half == "am" else late]
    if said.part == "morning":
        return [early]
    if said.part in ("afternoon", "evening"):
        return [late]
    if said.part == "night":
        return [early if hour in (12, 1, 2, 3, 4) else late]
    if waking or alarm and said.days:
        return [early if hour != 12 else 12]
    if said.days or said.day:
        # "Tomorrow at 3" is the afternoon, unless it's an alarm
        if alarm:
            return [early if 4 <= hour <= 11 else late]
        return [early if 7 <= hour <= 11 else late]
    return [early, late]


def clock(at: datetime | time) -> str:
    """"7", "7:30", and noon and midnight by name."""
    if (at.hour, at.minute) in ((0, 0), (12, 0)):
        return "midnight" if at.hour == 0 else "midday"
    hour = (at.hour - 1) % 12 + 1
    return f"{hour}:{at.minute:02}" if at.minute else str(hour)


def _part_of(at: datetime | time) -> str:
    return "morning" if at.hour < 12 else "afternoon" if at.hour < 18 else "evening" if at.hour < 22 else "night"


def spoken(at: datetime, now: datetime) -> str:
    """"at 7 tomorrow morning", never leaving which half of the day in doubt."""
    if clock(at) == "midnight":  # it belongs to the night before it, the way people say it
        before = (at.date() - now.date()).days - 1
        night = "tonight" if before <= 0 else "tomorrow night" if before == 1 else f"on {at - timedelta(days=1):%A} night"
        return f"at midnight {night if before < 7 else spoken_date(at - timedelta(days=1)) + ', at night'}"
    plain = clock(at) == "midday"
    ahead, part = (at.date() - now.date()).days, _part_of(at)
    if ahead == 0:
        when = "today" if plain else "tonight" if part == "night" else f"this {part}"
    elif ahead == 1:
        when = "tomorrow" if plain else f"tomorrow {part}"
    elif ahead < 7:
        when = f"on {at:%A}" if plain else f"on {at:%A} {part}"
    else:
        when = spoken_date(at)
        when += "" if plain else f", {'at' if part == 'night' else 'in the'} {part}"
    return f"at {clock(at)} {when}"


def spoken_date(at: datetime) -> str:
    return f"on {at:%A} the {_ordinal(at.day)} of {at:%B}"


def spoken_repeat(at: datetime, days: tuple[int, ...]) -> str:
    if days == tuple(range(7)):
        which = "every day"
    elif days == (0, 1, 2, 3, 4):
        which = "every weekday"
    elif days == (5, 6):
        which = "every weekend, Saturday and Sunday"
    else:
        names = [DAYS[day].capitalize() for day in days]
        which = "every " + (" and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0])
    if clock(at) in ("midnight", "midday"):
        return f"at {clock(at)} {which}"
    part = _part_of(at)
    return f"at {clock(at)} {'at' if part == 'night' else 'in the'} {part}, {which}"


def next_time(at: time, days: tuple[int, ...], after: datetime) -> datetime:
    """The next of these after a moment, by the clock on the wall."""
    for ahead in range(9):
        day = after.date() + timedelta(days=ahead)
        when = datetime.combine(day, at, after.tzinfo)
        if day.weekday() in days and when.timestamp() > after.timestamp():
            return when
    raise ValueError("No day to repeat on")
