"""What a guest may see and do. Plain rules, with nothing of Home Assistant's in them, so they
can be tested by themselves.

A guest is somebody a grown-up has let in: a babysitter, a grandparent or a visiting friend.
They use a page on their own phone, while they're in the house. This decides:

- which parts of the page each kind of guest can have, whatever the owner ticks
- the few things their page may ask for, and the shape each has to be
- where a phone has to be, and until when
- whether the heating is still where a guest put it, or somebody else has changed it since

Anything not listed here is refused.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from ipaddress import ip_address, ip_network
from typing import Any
from unicodedata import category, normalize

from .day import says_the_house_is_empty

BABYSITTER, GRANDPARENT, FRIEND = "babysitter", "grandparent", "friend"
KINDS = (BABYSITTER, GRANDPARENT, FRIEND)

TODAY, WEEK, MEALS, BEDTIMES, CALL, ALLERGIES = "today", "week", "meals", "bedtimes", "call", "allergies"
CHILDREN, FOOD = "children", "food"  # bedtime routines, likes and dislikes; and when they eat
WIFI, LIGHTS, MUSIC, HEATING = "wifi", "lights", "music", "heating"

# What the owner can tick for each. A friend can't be given anything about the children
MAY_HAVE: Mapping[str, tuple[str, ...]] = {
    BABYSITTER: (TODAY, WEEK, MEALS, FOOD, BEDTIMES, CHILDREN, CALL, ALLERGIES, WIFI, LIGHTS, MUSIC, HEATING),
    GRANDPARENT: (TODAY, WEEK, MEALS, FOOD, BEDTIMES, CHILDREN, CALL, ALLERGIES, WIFI, LIGHTS, MUSIC, HEATING),
    FRIEND: (WIFI, LIGHTS, MUSIC, HEATING),
}
STARTS_WITH: Mapping[str, tuple[str, ...]] = {
    BABYSITTER: (TODAY, MEALS, FOOD, BEDTIMES, CHILDREN, CALL, ALLERGIES, LIGHTS, MUSIC),
    GRANDPARENT: (TODAY, MEALS, FOOD, BEDTIMES, CHILDREN, CALL, ALLERGIES, LIGHTS, MUSIC),
    FRIEND: (WIFI, LIGHTS, MUSIC),  # only in the shared rooms the owner has picked
}


def parts(kind: str, ticked: Iterable[str] | None) -> frozenset[str]:
    """What this kind of guest has. None means the owner hasn't chosen yet."""
    allowed = MAY_HAVE.get(kind, ())
    return frozenset(allowed) & frozenset(STARTS_WITH.get(kind, ()) if ticked is None else ticked)


# --- where from ---------------------------------------------------------------

_AT_HOME = tuple(ip_network(each) for each in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7", "fe80::/10"))
# What a private network between a family's own devices hands out. Those reach home from
# anywhere, and they're for the family
_FROM_AFAR = tuple(ip_network(each) for each in ("100.64.0.0/10", "fd7a:115c:a1e0::/48"))
# Something passed it on, so where it came from isn't known
_PASSED_ON = re.compile(r"forwarded|via|x-forwarded.*|x-(?:real|client|cluster-client)-ip|x-original-.*|x-envoy-.*|true-client-ip|cdn-loop|cf-.*|tailscale-.*|fly-.*", re.IGNORECASE)


def is_at_home(address: str | None) -> bool:
    """Whether a connection comes from the home's own network. This machine itself doesn't
    count: what comes from there is a tunnel or a proxy, and could have started anywhere."""
    try:
        found = ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    found = getattr(found, "ipv4_mapped", None) or found
    return any(found in each for each in _AT_HOME) and not any(found in each for each in _FROM_AFAR)


def was_passed_on(headers: Iterable[str]) -> bool:
    """No header is believed. Having one of these at all is enough to be turned away."""
    return any(_PASSED_ON.fullmatch(each.replace("_", "-")) for each in headers)


def is_this_machine(peer: str | None, here: str | None, own: Iterable[str] = ()) -> bool:
    """Whether a connection was made from the address it came in on, or another of this
    machine's own. A proxy or a tunnel running here looks like that, and a phone can't."""
    return not peer or not here or _plain(peer) in {_plain(each) for each in (here, *own)}


def _plain(address: str) -> str:
    try:
        found = ip_address(address.split("%")[0])
    except ValueError:
        return address
    return str(getattr(found, "ipv4_mapped", None) or found)


def is_the_right_name(host: str, here: str | None, typed: str | None) -> bool:
    """Whether the page was opened by an address that was given out: this machine's own number
    or the name the owner typed. Another site's name could have been pointed here."""
    name = host.rsplit(":", 1)[0].strip("[]").lower()
    return bool(name) and name in {_plain(here or ""), (typed or "").strip().lower()}


# --- until when ---------------------------------------------------------------

TONIGHT, TOMORROW, A_WEEK, A_DATE = "tonight", "tomorrow", "week", "date"
UNTIL = (TONIGHT, TOMORROW, A_WEEK, A_DATE)
MOST_DAYS = 31
_NIGHT_OVER = time(4)  # so "tonight" lasts past midnight
_SHORTEST = timedelta(hours=1)


def ends(until: str, now: datetime, day: date | None = None) -> datetime | None:
    """When a guest's access stops, in the home's own time. None if it's a date that has gone,
    or is too far away. Each one runs to 4 in the morning after the day itself."""
    this_night = now.date() - timedelta(days=now.time() < _NIGHT_OVER)
    if until == A_DATE:
        if day is None:
            return None
        nights = (day - this_night).days
    else:
        nights = {TONIGHT: 0, TOMORROW: 1, A_WEEK: 7}.get(until, -1)
    if not 0 <= nights <= MOST_DAYS:
        return None
    end = datetime.combine(this_night + timedelta(days=nights + 1), _NIGHT_OVER, now.tzinfo)
    return end if end - now >= _SHORTEST else end + timedelta(days=1)


# --- the code -----------------------------------------------------------------

LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # none that look like another
CODE_LENGTH = 8


def tidy_code(typed: Any) -> str:
    """As it was made, however it was typed. Empty if it can't be one."""
    if not isinstance(typed, str) or len(typed) > 40:
        return ""
    found = re.sub(r"[\s-]", "", typed).upper()
    return found if len(found) == CODE_LENGTH and all(each in LETTERS for each in found) else ""


# --- what the page may ask for --------------------------------------------------

LOUDEST = 70  # as loud as a guest may make it, out of 100
PRESSES = ("play", "pause", "next", "previous", "volume")
# Each belongs to a part of the page, so a guest without that part can't ask for it
_NEEDS = {"light": LIGHTS, "music": MUSIC, "warmer": HEATING, "heat": HEATING, "as_before": HEATING}
_DOMAIN = {LIGHTS: "light", MUSIC: "media_player", HEATING: "climate"}


@dataclass(frozen=True)
class Asked:
    """Something a guest's page has asked for, checked."""

    do: str
    entity_id: str
    part: str
    on: bool | None = None
    level: int | None = None
    press: str | None = None
    to: float | None = None


def asked(said: Mapping[str, Any], has: frozenset[str]) -> Asked | None:
    """None for anything that isn't exactly one of the things this guest may ask for. Whether
    it's one of the right rooms' own is for whoever does it to check."""
    do, entity_id = said.get("do"), said.get("id")
    if not isinstance(do, str) or (part := _NEEDS.get(do)) is None or part not in has:
        return None
    if not isinstance(entity_id, str) or not re.fullmatch(rf"{_DOMAIN[part]}\.[a-z0-9_]{{1,200}}", entity_id):
        return None
    if do == "light":
        on, level = said.get("on"), said.get("level")
        if level is not None and not _whole(level, 1, 100) or type(on) is not bool or level is not None and not on:
            return None
        return Asked(do, entity_id, part, on=on, level=level)
    if do == "music":
        press, level = said.get("press"), said.get("level")
        if press not in PRESSES or (press == "volume") != _whole(level, 0, LOUDEST):
            return None
        return Asked(do, entity_id, part, press=press, level=level if press == "volume" else None)
    if do == "heat":
        to = said.get("to")
        return Asked(do, entity_id, part, to=float(to)) if type(to) in (int, float) and -100 < to < 100 else None
    return Asked(do, entity_id, part)


def _whole(value: Any, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


# --- heating ------------------------------------------------------------------

HEATS = ("heat", "auto", "heat_cool")  # off is somebody's choice, and cooling is another thing
WARMER_BY = 2.0
MINUTES, FEWEST_MINUTES, MOST_MINUTES = 60, 15, 240
_NEAR = 0.05


def limits(band: tuple[float, float] | None, lowest: Any, highest: Any) -> tuple[float, float] | None:
    """What a guest may set: the home's own limits, and the thermostat's. None if there are
    none, and then there's no heating on the page at all."""
    if band is None:
        return None
    low = max(band[0], lowest) if type(lowest) in (int, float) else band[0]
    high = min(band[1], highest) if type(highest) in (int, float) else band[1]
    return (low, high) if low < high else None


def warmer(now: float, within: tuple[float, float], step: float) -> float:
    return on_a_step(min(within[1], max(within[0], now + WARMER_BY)), within, step)


def on_a_step(to: float, within: tuple[float, float], step: float) -> float:
    """What the thermostat can be set to, or it would round it and look as if somebody else
    had changed it."""
    step = step if step > 0 else 0.5
    found = round(round(to / step) * step, 2)
    if found > within[1] + _NEAR:
        found -= step
    if found < within[0] - _NEAR:
        found += step
    return round(found, 2)


OURS, WAIT, THEIRS = "ours", "wait", "theirs"
_TO_SETTLE = timedelta(minutes=1)


@dataclass(frozen=True)
class Set:
    """What a guest has set, as it was asked for."""

    to: float
    mode: str
    preset: str | None = None
    before: tuple[float, ...] = ()  # what it can still say until it has taken this in
    asked: tuple[float, ...] = ()  # and what else was asked for from here, that it may take in late


def whose(set_: Set, temperature: float, mode: str, preset: str | None, step: float | None, settled: timedelta | None) -> str:
    """Whether the heating is still where a guest put it. Once anybody else has touched it,
    it's theirs, and it isn't put back over them.

    `settled` is how long ago the thermostat first said it had it, and None if it hasn't yet.
    Some take minutes to say so, and one that never does is still waited for. If it were
    forgotten it could take the change in later on, and stay there. `step` is None if it
    doesn't say what it can be set to."""
    if mode not in HEATS:
        return THEIRS  # somebody has turned it off, or to cooling
    if same(temperature, set_.to):
        # Being set can put it on hold, which it may say a moment later
        return OURS if settled is None or (mode, preset) == (set_.mode, set_.preset) or settled <= _TO_SETTLE else THEIRS
    waited_for = (*set_.asked, *(set_.before if settled is None else ()))
    if any(same(temperature, each) for each in waited_for):
        return WAIT
    if step is None:  # it may round what it's given. One that says its step was only given what fits
        if settled is None and _rounded(temperature, set_.to):
            return OURS
        if any(_rounded(temperature, each) for each in set_.asked):
            return WAIT
    return THEIRS


def _rounded(one: float, other: float) -> bool:
    return abs(one - other) <= 0.5 + _NEAR


def same(one: float, other: float) -> bool:
    return abs(one - other) <= _NEAR


# --- what's on the page ---------------------------------------------------------

_PRIVATE = re.compile(r"\b(?:surpris\w*|secret\w*|private\w*|confidential\w*|shh+|don['\u2019]?t tell)\b", re.IGNORECASE)
_DAYS = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
# What says that everybody's out, or for how long. These would hide too much from the family
# themselves, so they aren't in day.py. It goes by the words, and will always miss some
_ALL_OUT = re.compile(
    r"\b(?:every(?:one|body)|all of us|(?:the )?(?:whole )?family|mum and dad|dad and mum|(?:the |both )?parents|we(?:'re| are)(?: all)?)(?:'re|'s| are| is)? (?:out|at|away|off)\b"
    r"|\ball (?:out|away)\b(?! of)|\b(?:nobody|no[ -]?one)(?:'s| is)? in\b"
    rf"|(?:^|\b(?:home|all|we(?:'re| are)|get) )back (?:on |next |late |not until |until )*(?:{_DAYS}|tomorrow|week)\b"
    r"|\bweekend (?:in|at|with|by)\b|\b(?:a |the )?(?:week|few days|(?:two|three|four|five|\d+) (?:days|nights|weeks)) (?:in|at)\b"
    r"|\bski(?:ing)?\b(?! (?:lessons?|class(?:es)?|club|practice|school|race|jump|jacket|boots|clothes))|\bhome late\b|\bout (?:till|until|for (?:dinner|lunch|the (?:day|night|evening)))\b",
    re.IGNORECASE,
)


def fit_for_a_guest(title: str) -> bool:
    """Whether the title of an event or a meal can be on a guest's page. A party that's a
    surprise could be for the guest who's reading it."""
    said = "".join(each for each in normalize("NFKC", title) if category(each) != "Cf").replace("\u2019", "'")
    return not (_PRIVATE.search(said) or _ALL_OUT.search(said) or says_the_house_is_empty(said))


def for_a_guest(day: Mapping[str, Any]) -> dict[str, Any]:
    """One day from planner.py, with no more on it than a guest needs."""
    return {"date": day["date"], "events": [{"time": each["time"], "title": each["title"], "who": each["who"]} for each in day["events"]]}


def rows(typed: Any, *keys: str) -> list[dict[str, str]]:
    """What the owner typed, a row at a time. The first has to be there."""
    out = []
    for each in typed if isinstance(typed, Sequence) and not isinstance(typed, str) else ():
        if isinstance(each, Mapping) and str(each.get(keys[0]) or "").strip():
            out.append({key: str(each.get(key) or "").strip() for key in keys})
    return out


# What the owner types about the children, and the words that have to be there for it to count
_TYPED = {ALLERGIES: "", CHILDREN: "name", FOOD: "what"}


def unseen(settings: Mapping[str, Any]) -> list[str]:
    """What's been typed that a babysitter or a grandparent won't see, most important first."""
    typed = [each for each, first in _TYPED.items() if (rows(settings.get(each), first) if first else str(settings.get(each) or "").strip())]
    return [each for each in typed if any(each not in parts(kind, settings.get(kind)) for kind in (BABYSITTER, GRANDPARENT))]


_ONE_NUMBER = re.compile(r"\+\d{1,3}[ .-]?\(0\)[\d .-]+|\+[\d .-]+|\+\d{1,3}[ .-]?\([1-9]\d{1,4}\)[\d .-]+|\(\d{2,5}\)[\d .-]+|\d[\d .-]*", re.ASCII)


def to_dial(number: str) -> str:
    """For a link that dials it. Empty unless the whole of it is one plain number, because
    "999 or 112" and "020 7946 0000 ext 12" would both dial something else."""
    number = number.strip()
    if not _ONE_NUMBER.fullmatch(number):
        return ""
    found = re.sub(r"[^\d+]", "", number.replace("(0)", "") if number.startswith("+") else number)
    return found if 2 <= len(found.lstrip("+")) <= 15 else ""
