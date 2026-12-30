"""What's "on the fridge" from the family's phones: the next week's events, meals, chores and
shopping that a grown-up picked to share with the house.

Plain rules with nothing of Home Assistant's in them, and nothing here may be imported by
brain.py or follow_ups.py: none of it goes to an AI.

- **Events and meals belong to a person.** They're whole lists, shown from whichever of that
  person's devices sent that part last. An old tablet in a drawer can't put a lesson back to
  the time it used to be at.
- **Chores and shopping are everybody's,** one line at a time, and the newest wins. Something
  that's gone is remembered for a month, so an older message can't bring it back.
- **Only what a room may see is kept.** Trips, and anything that says an address, are left out
  here as well as in the app. Notes, places and guests aren't read at all.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import Any

from .day import LONGEST_TITLE, Event, gives_away_an_empty_house, says_the_house_is_empty
from .link_message import DRIFT, seconds
from .planner import DAYS, shown

EVENTS, MEALS, CHORES, SHOPPING = PARTS = ("events", "meals", "chores", "shopping")
LISTS = (CHORES, SHOPPING)
_MOST = {EVENTS: 200, MEALS: 100, CHORES: 100, SHOPPING: 100}  # in one message
_MOST_LINES, _MOST_CHANGES = 1000, 500
_MOST_FROM_ONE = 300  # lines that no other phone has
_LONGEST_ID, _MOST_NAMES, _LONGEST_NAME, _LONGEST_USES = 120, 6, 30, 40
_SLOTS = ("breakfast", "lunch", "dinner", "snack")
A_DAY = 24 * 60 * 60
OLD, KEPT, GONE = 2 * A_DAY, 30 * A_DAY, 30 * A_DAY

# When somebody's phone hasn't sent anything for two days. It says nothing of a phone, since a
# quiet phone is what a visitor would notice about somebody who's away
QUIET = " Some of this may be out of date."
QUIET_CHILD = " Some of this might have changed. A grown-up will know!"

_KIND_OF_ROAD = r"street|road|lane|avenue|crescent|terrace|boulevard"
_NOT_A_NUMBER = r"(?!(?:hours?|hrs?|minutes?|mins?|miles?|km|days?|weeks?|am|pm)\b)"  # of a house
_ADDRESS = (
    re.compile(r"\b[a-z]{1,2}\d[a-z\d]? ?\d(?!st\b|nd\b|rd\b|th\b)[a-z]{2}\b", re.IGNORECASE),  # a UK postcode
    re.compile(rf"\b\d{{1,4}}[a-z]?,? (?:[\w'\u2019-]+ ){{1,3}}(?:{_KIND_OF_ROAD})\b", re.IGNORECASE),
    # "2 hour drive" isn't one, and "14 Oak Drive" is
    re.compile(r"\b\d{1,4}[a-zA-Z]?,? (?:[A-Z][\w'\u2019-]+ ){1,3}(?:Drive|Close|Way|Court|Park|Hill|Row|Square|Gardens|Grove|Mews|Place|St|Rd|Ave|Ln)\b"),
    re.compile(rf"\b\d{{1,4}}[a-z]?,? {_NOT_A_NUMBER}(?:[\w'\u2019-]+ ){{1,2}}(?:drive|gardens|grove|mews)\b", re.IGNORECASE),
    re.compile(r"\S@\S+\.\w|https?://|www\."),
    re.compile(r"(?:\+|\b0)(?:[ -]?\d){9,}"),
    re.compile(r"(?:\b\d{3}|\(\d{3}\))[ .-]?\d{3}[ .-]\d{4}\b"),  # as they're written in America
)

# "Who" is whatever a phone says it is. One of these, hidden as a name would be, would spoil every question
_NEVER_A_NAME = frozenset(
    "a about all an and any are as at be both but by can children could day did do does dad daddy everybody everyone family find for from get give go has have"
    " he her him his how i if in is it kids know like make me mum mummy my no not of on or our parents she should some someone something tell that the their"
    " them there they this time to today tomorrow up us was we what when where which who why will with would you your".split()
)

Dated = tuple[str, Event]


def says_where(text: str) -> bool:
    """An address, a phone number, an email address or a link. Cut here, and not left to
    whoever asks: some of these patterns look from every letter to the end, and a quarter of a
    megabyte of the wrong ones held up the whole house for 21 seconds."""
    text = text[:LONGEST_TITLE]
    return any(each.search(text) for each in _ADDRESS)


def _not_for_a_room(text: str) -> bool:
    text = text[:LONGEST_TITLE]
    return says_the_house_is_empty(text) or says_where(text)


def nothing() -> dict[str, Any]:
    return {"seq": 0, "phones": {}, CHORES: {}, SHOPPING: {}, "changes": [], "offered": {}}


# --- reading a message ------------------------------------------------------------------


def _words(each: Mapping[str, Any], key: str, most: int = 60) -> str:
    """One short line, or nothing if it's not one a room may see."""
    found = each.get(key)
    return shown(found[:LONGEST_TITLE], most) if isinstance(found, str) and not _not_for_a_room(found) else ""


def its_id(each: Mapping[str, Any]) -> str | None:
    found = each.get("id")
    return found if isinstance(found, str) and 0 < len(found) <= _LONGEST_ID and found.isprintable() else None


def _each(body: Mapping[str, Any], kind: str) -> Iterable[Mapping[str, Any]]:
    found = body.get(kind)
    return (each for each in found[: _MOST[kind]] if isinstance(each, dict)) if isinstance(found, list) else ()


def parts(body: Mapping[str, Any]) -> list[str]:
    found = body.get("parts")
    return [part for part in PARTS if part in found] if isinstance(found, list) else []


def its_events(body: Mapping[str, Any], today: date, as_local: Callable[[datetime], datetime]) -> list[dict[str, Any]]:
    coming: dict[str, tuple[Event, list[str]]] = {}
    for each in _each(body, EVENTS):
        event = _event(each, as_local)
        if (its := its_id(each)) and event and _this_week(event, today) and not gives_away_an_empty_house(event) and not says_where(event.title):
            coming.setdefault(its, (event, _names(each.get("who"))))
    away = _day_after_day([(its, event) for its, (event, _) in coming.items()])
    return [
        {"id": its, "title": shown(event.title), "start": event.start.isoformat(), "end": event.end.isoformat(), "who": who}
        for its, (event, who) in coming.items()
        if its not in away
    ]


def its_meals(body: Mapping[str, Any], today: date) -> list[dict[str, Any]]:
    out = []
    for each in _each(body, MEALS):
        title, day, slot = _words(each, "title"), _date(each.get("day")), each.get("slot")
        if title and day and today <= day < today + timedelta(DAYS) and slot in _SLOTS:
            uses = _words(each, "uses", _LONGEST_USES)
            out.append({"day": day.isoformat(), "slot": slot, "title": title, **({"uses": uses} if uses else {})})
    return out


def its_lines(body: Mapping[str, Any], kind: str, sent: int) -> dict[str, dict[str, Any]]:
    """Each chore, or each thing to buy, that this message says is new or has changed."""
    out: dict[str, dict[str, Any]] = {}
    for each in _each(body, kind):
        its, at = its_id(each), seconds(each.get("at"))
        if its is None or at is None:
            continue
        at = min(at, sent)  # it can't have changed after it was sent
        if each.get("gone") is True:
            line = {"at": at, "gone": True}
        elif kind == CHORES:
            if not (title := _words(each, "title")):
                continue
            due = _date(each.get("due"))
            line = {"at": at, "title": title, "who": next(iter(_names([each.get("who")])), ""), "due": due.isoformat() if due else None}
        else:
            if not (text := _words(each, "text")):
                continue
            line = {"at": at, "text": text, "done": each.get("done") is True}
        if its not in out or at >= out[its]["at"]:
            out[its] = line
    return out


def _names(found: Any) -> list[str]:
    names = [name for one in (found[:_MOST_NAMES] if isinstance(found, list) else []) if isinstance(one, str) and (name := _words({"name": one}, "name", _LONGEST_NAME))]
    return list(dict.fromkeys(names))


_WHICH_DAY = re.compile(r"\b(?:day|night|part)\b|[\d/()#:.,-]+")


def _day_after_day(found: Sequence[tuple[str, Event]]) -> set[str]:
    """A week in Cornwall written as seven days called Cornwall. Each is a day long, so each is
    fine alone, and together they say what one long event would. School isn't: it ends each
    afternoon."""
    by_title: dict[str, list[tuple[str, Event]]] = defaultdict(list)
    for its, event in found:
        if event.all_day or event.end - event.start >= timedelta(hours=18):
            by_title[" ".join(_WHICH_DAY.sub(" ", shown(event.title).casefold()).split())].append((its, event))
    away: set[str] = set()
    for same in by_title.values():
        days = {_day(event.start): [] for _, event in same}
        for its, event in same:
            days[_day(event.start)].append(its)
        for day, ids in days.items():
            if day + timedelta(1) in days or day - timedelta(1) in days:
                away.update(ids)
    return away


def _date(text: Any) -> date | None:
    try:
        return date.fromisoformat(text) if isinstance(text, str) and len(text) == 10 else None
    except ValueError:
        return None


def _event(each: Mapping[str, Any], as_local: Callable[[datetime], datetime]) -> Event | None:
    """An all-day one ends on the day after its last, as calendars do between themselves."""
    title = each.get("title")
    if not isinstance(title, str) or not shown(title[:LONGEST_TITLE]):
        return None
    if each.get("all_day") is True:
        start, end = _date(each.get("start")), _date(each.get("end"))
        if start is None:
            return None
        try:
            return Event(title, start, end if end and end > start else start + timedelta(1))
        except OverflowError:
            return None
    try:
        start, end = (datetime.fromisoformat(each[key]) for key in ("start", "end"))
        if start.tzinfo is None or end.tzinfo is None or end < start:
            return None  # it could be any country's time
        return Event(title, as_local(start), as_local(end))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _day(at: date | datetime) -> date:
    return at.date() if isinstance(at, datetime) else at


def _this_week(event: Event, today: date) -> bool:
    ends = event.end if event.all_day else event.end.date() + timedelta(1)
    return _day(event.start) < today + timedelta(DAYS) and ends > today


# --- keeping it ---------------------------------------------------------------------------


def take(kept: dict[str, Any], phone: str, person: str, body: Mapping[str, Any], sent: int, now: int, today: date, as_local: Callable[[datetime], datetime]) -> dict[str, int]:
    """Everything one message says, and how much of each part was kept."""
    its = kept["phones"].setdefault(phone, {})
    its.update(person=person, heard=now, parts=parts(body))
    accepted = dict.fromkeys(PARTS, 0)
    for part in PARTS:
        if part not in its["parts"]:
            drop(kept, phone, part)
    for part, read in ((EVENTS, lambda: its_events(body, today, as_local)), (MEALS, lambda: its_meals(body, today))):
        if part in its["parts"] and isinstance(body.get(part), list):
            # Two in one second are told apart by which came last
            kept["turn"] = kept.get("turn", 0) + 1
            its[part] = {"sent": sent, "turn": kept["turn"], "items": read()}
            accepted[part] = len(its[part]["items"])
    for part in LISTS:
        if part in its["parts"]:
            accepted[part] = _merge(kept, part, phone, its_lines(body, part, sent))
    return accepted


def _merge(kept: dict[str, Any], kind: str, phone: str, lines: Mapping[str, dict[str, Any]]) -> int:
    count = 0
    for its, line in lines.items():
        old = kept[kind].get(its)
        if old is None and not _room_for(kept[kind], phone):
            continue
        count += 1
        whose = [*(each for each in (old or {}).get("from", ()) if each != phone), phone]
        if old and old["at"] > line["at"]:
            old["from"] = whose
            continue
        kept[kind][its] = {**line, "from": whose}
        if kind == CHORES and old and (ticked := old.get("ticked")) and not line.get("gone"):
            if line["due"] is None or line["due"] <= ticked:
                kept[kind][its]["ticked"] = ticked  # it's only been renamed. Nobody has moved it on yet
        if kind == CHORES and "ticked" not in kept[kind][its]:
            _withdraw(kept, "chore.tick", its)  # a phone has done it, or it's gone
    return count


def _room_for(lines: dict[str, dict[str, Any]], phone: str) -> bool:
    """One phone can't fill the list for everybody. What's finished with goes first, oldest first."""
    its_own = [its for its, line in lines.items() if line["from"] == [phone]]
    for which, most in ((its_own, _MOST_FROM_ONE), (lines, _MOST_LINES)):
        if len(which) >= most:
            finished = [its for its in which if lines[its].get("gone") or lines[its].get("done")]
            if not finished:
                return False
            del lines[min(finished, key=lambda its: lines[its]["at"])]
    return True


def drop(kept: dict[str, Any], phone: str, part: str) -> None:
    """Everything that came from this phone and from no other."""
    if part not in LISTS:
        kept["phones"].get(phone, {}).pop(part, None)
        return
    for its, line in list(kept[part].items()):
        if phone in line["from"]:
            line["from"].remove(phone)
            if not line["from"]:
                del kept[part][its]


def forget(kept: dict[str, Any], phone: str) -> None:
    for part in PARTS:
        drop(kept, phone, part)
    kept["phones"].pop(phone, None)


def tidy(kept: dict[str, Any], now: int, today: date) -> None:
    """What's over is deleted, and not only left off the screen. A time that hasn't come yet was
    written while home's clock was wrong, and counts as old, or nothing sent since the clock was
    put right would be newer than it."""
    for its in kept["phones"].values():
        if its.get("heard", 0) > now + DRIFT:
            its["heard"] = 0
        for part in (EVENTS, MEALS):
            if part in its:
                if its[part]["sent"] > now + DRIFT:
                    its[part]["sent"] = 0
                still = (lambda each: _ends(each) > today) if part == EVENTS else (lambda each: each["day"] >= today.isoformat())
                its[part]["items"] = [each for each in its[part]["items"] if still(each)]
    for kind in LISTS:
        for line in kept[kind].values():
            if line["at"] > now + DRIFT:
                line["at"] = 0
        kept[kind] = {its: line for its, line in kept[kind].items() if not (line.get("gone") or line.get("done")) or now - line["at"] < GONE}
    kept["changes"] = [each for each in kept["changes"] if now - each["at"] < KEPT][-_MOST_CHANGES:]


def _ends(each: Mapping[str, Any]) -> date:
    end = date.fromisoformat(each["end"][:10])
    return end if len(each["end"]) == 10 else end + timedelta(1)


# --- what happens at home, for the phones to hear ------------------------------------------


def _say(kept: dict[str, Any], now: int, what: str, its: str, **more: Any) -> int:
    """`seq` only goes up. It keeps to the time as well, so that after a backup is put back it's
    still higher than any number a phone has seen."""
    kept["seq"] = max(kept["seq"] + 1, now)
    kept["changes"].append({"seq": kept["seq"], "at": now, "what": what, "id": its, **more})
    return kept["seq"]


def _withdraw(kept: dict[str, Any], what: str, its: str) -> bool:
    """Take it back, unless a phone has had it already."""
    those = [each for each in kept["changes"] if each["what"] == what and each["id"] == its]
    kept["changes"] = [each for each in kept["changes"] if each not in those]
    return not any(each.get("given") for each in those)


def tick(kept: dict[str, Any], kind: str, its: str, done: bool, now: int, today: date) -> bool:
    """Ticked off at home, or put back."""
    line = kept[kind].get(its)
    if line is None or line.get("gone"):
        return False
    if kind == SHOPPING:
        if line["done"] != done:
            line.update(done=done, at=max(now, line["at"]))
            _say(kept, now, "shopping.tick" if done else "shopping.untick", its)
        return True
    if done and not line.get("ticked"):
        line["ticked"] = max(line["due"] or "", today.isoformat())
        line["at"] = max(now, line["at"])
        _say(kept, now, "chore.tick", its, day=line["ticked"])
    elif not done and line.get("ticked"):
        if not _withdraw(kept, "chore.tick", its):
            return False  # a phone has ticked it in its own list by now, and has no way to undo that
        del line["ticked"]
    return True


def offer(kept: dict[str, Any], there: Collection[str], now: int) -> None:
    """What's on the home's own shopping lists goes to the phones once, for a tap. When it's off
    the list, or on a phone's, it's not offered any more."""
    have = {mark(each) for its, line in kept[SHOPPING].items() if "text" in line and not line.get("done") for each in (its, line["text"])}
    wanted = {which: text for text in there if (which := mark(text)) not in have}
    for which, its in list(kept["offered"].items()):
        if which not in wanted:
            _withdraw(kept, "shopping.add", its)
            del kept["offered"][which]
    for which, text in wanted.items():
        if which not in kept["offered"]:
            its = f"add-{max(kept['seq'] + 1, now)}"
            _say(kept, now, "shopping.add", its, text=text[:60])
            kept["offered"][which] = its


def since(kept: dict[str, Any], number: int, most: int = 200) -> dict[str, Any]:
    left = [each for each in kept["changes"] if each["seq"] > number]
    for each in left[:most]:
        each["given"] = True
    return {"changes": left[:most], "last": left[:most][-1]["seq"] if left else kept["seq"], "more": len(left) > most}


# --- everybody's together, for the screen and for a room to hear --------------------------


def mark(text: str) -> str:
    """The same thing on two people's lists is one thing on the screen."""
    return sha256(text.casefold().encode()).hexdigest()[:16]


def _newest(kept: Mapping[str, Any], part: str, linked: Collection[str]) -> list[Mapping[str, Any]]:
    """Each person's, from whichever of their devices sent that part last."""
    by_person: dict[str, Mapping[str, Any]] = {}
    when = lambda its: (its["sent"], its["turn"])  # noqa: E731
    for phone in linked:
        its = kept["phones"].get(phone, {})
        if part in its and (its["person"].casefold() not in by_person or when(its[part]) > when(by_person[its["person"].casefold()])):
            by_person[its["person"].casefold()] = its[part]
    return list(by_person.values())


def events(kept: Mapping[str, Any], linked: Collection[str], today: date, as_local: Callable[[datetime], datetime]) -> list[Dated]:
    """Everybody's, each with whose it is. What's in two phones comes out of planner.week and
    family.say_days once, as something in two calendars does."""
    every: list[tuple[str, tuple[list[str], Event]]] = []
    for one in _newest(kept, EVENTS, linked):
        for each in one["items"]:
            all_day = len(each["start"]) == 10
            read = date.fromisoformat if all_day else lambda text: as_local(datetime.fromisoformat(text))
            event = Event(each["title"], read(each["start"]), read(each["end"]))
            if _this_week(event, today):
                every.append((str(len(every)), (each["who"], event)))
    # Again, now they're together. Half a week away on each of two phones is a week away
    away = _day_after_day([(its, event) for its, (_, event) in every])
    return [(name, event) for its, (who, event) in every if its not in away for name in who or [""]]


def meals(kept: Mapping[str, Any], linked: Collection[str], today: date) -> list[tuple[Event, str]]:
    """Each day's dinners, once, with what they use up."""
    found: dict[tuple[str, str], tuple[Event, str]] = {}
    for one in _newest(kept, MEALS, linked):
        for each in one["items"]:
            day, key = date.fromisoformat(each["day"]), (each["day"], each["title"].casefold())
            if each["slot"] == "dinner" and today <= day < today + timedelta(DAYS) and not found.get(key, (None, ""))[1]:
                found[key] = (Event(each["title"], day, day + timedelta(1)), each.get("uses", ""))
    return sorted(found.values(), key=lambda each: (each[0].start, each[0].title))


def to_do(kept: Mapping[str, Any], kind: str, today: date) -> dict[str, str]:
    """What's still to do, or to buy, by its id. A chore for another day waits for it."""
    lines = {its: line for its, line in kept[kind].items() if not line.get("gone") and not line.get("done") and not line.get("ticked")}
    if kind == SHOPPING:
        return {its: line["text"] for its, line in lines.items()}
    now = {its: line for its, line in lines.items() if not line["due"] or line["due"] <= today.isoformat()}
    return {its: f"{line['title']}, {line['who']}" if line["who"] else line["title"] for its, line in sorted(now.items(), key=lambda each: (each[1]["due"] or "9", each[1]["title"]))}


def is_quiet(kept: Mapping[str, Any], linked: Collection[str], now: int) -> bool:
    """Whether somebody hasn't been heard from, on any of their devices, for two days."""
    heard: dict[str, int] = {}
    shares = set()  # somebody who shares nothing any more has nothing here to be out of date
    for phone in linked:
        if its := kept["phones"].get(phone):
            heard[its["person"].casefold()] = max(its["heard"], heard.get(its["person"].casefold(), 0))
            shares.update([its["person"].casefold()] if its["parts"] else [])
    return any(not -DRIFT <= now - at <= OLD for person, at in heard.items() if person in shares)


def names(kept: Mapping[str, Any], phones: Collection[str]) -> set[str]:
    """Whoever an event or a chore is for, going by these phones."""
    events = (each for phone in phones for each in kept["phones"].get(phone, {}).get(EVENTS, {}).get("items", ()))
    found = {name for each in events for name in each["who"]} | {line["who"] for line in kept[CHORES].values() if line.get("who") and set(line["from"]) & set(phones)}
    return {name for name in found if name.casefold() not in _NEVER_A_NAME}


def with_uses(days: Sequence[dict[str, Any]], found: Iterable[tuple[Event, str]]) -> None:
    """What a meal uses up goes beside it, for the screen to write small."""
    for event, uses in found:
        for day in days:
            if uses and day["date"] == _day(event.start).isoformat() and event.title in day["meals"]:
                day.setdefault("uses", []).append(uses)
