"""What the family's phones have put on the fridge, for the rest of Inglenook: the screen, the
picture for a TV, and what a room is told when it asks about the day. Never for an AI."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import link_fridge as fridge
from .const import CONF_PHONE_ADULT, CONF_PHONE_KINDS, CONF_PHONES, CONF_PHONES_ON, CONF_PHONES_SPOKEN, DOMAIN, PHONE
from .day import Event, Household
from .name_words import from_a_calendar
from .planner import shown
from .spaces import childrens_rooms

LINK = f"{DOMAIN}_home_link"
ON_THE_LIST = {fridge.CHORES: "phones.chores", fridge.SHOPPING: "phones.shopping"}


def still_ticked(entry: ConfigEntry, phone: str, tick: str) -> bool:
    """As the settings are this minute. A message can take seconds, and somebody may have taken the
    phone back or unticked it since it came."""
    return entry.options.get(CONF_PHONES, {}).get(CONF_PHONES_ON) is True and any(
        each.subentry_type == PHONE and each.unique_id == phone and each.data.get(CONF_PHONE_ADULT) is True and tick in each.data.get(CONF_PHONE_KINDS, ()) for each in entry.subentries.values()
    )


@dataclass
class Shared:
    events: list[tuple[str, Event]] = field(default_factory=list)
    meals: list[tuple[Event, str]] = field(default_factory=list)
    lists: dict[str, dict[str, str]] = field(default_factory=dict)
    any: bool = False
    quiet: bool = False  # somebody's phone hasn't sent anything for two days

    @property
    def has_meals(self) -> bool:
        return bool(self.meals)

    def with_events(self, found: list[tuple[str, Event]] | None, first: date, last: date) -> list[tuple[str, Event]] | None:
        """Beside what the calendars said. If one of those couldn't be read, that comes first."""
        if found is None:
            return None
        return [*found, *(each for each in self.events if _is_on(each[1], first, last))]

    def with_meals(self, found: Sequence[Event]) -> list[Event]:
        """A meal that's in the calendar and in a phone is one meal."""
        have = {(str(each.start)[:10], shown(each.title).casefold()) for each in found}
        return [*found, *(meal for meal, _ in self.meals if (str(meal.start)[:10], meal.title.casefold()) not in have)]

    def with_lists(self, kind: str, found: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """One more list, without what's on one of the home's own already."""
        if (mine := self.lists.get(kind)) is None:
            return list(found)
        have = {each["text"].casefold() for one in found for each in one["items"] or []}
        left = [{"uid": its, "text": text} for its, text in mine.items() if text.casefold() not in have]
        if found and not left:
            return list(found)
        name = kind.title()
        return [*found, {"id": ON_THE_LIST[kind], "name": f"{name} from our phones" if found else name, "items": left}]

    def into_the_day(self, household: Household, day: date) -> None:
        """For "what's on today"."""
        if self.any:
            household.has_calendars = True
            both = self.with_events(None if household.events is None else [("", each) for each in household.events], day, day)
            household.events = None if both is None else [each for _, each in both]

    def into_lists(self, found: dict[str, list[str] | None], groups: dict[str, list[str]]) -> None:
        """What's on the phones' lists is said with the home's own list of that kind."""
        for kind, mine in self.lists.items():
            if any(each in found and found[each] is None for each in groups[kind]):
                continue  # one of the home's own couldn't be read, and that's what it'll say
            name = next((each for each in groups[kind] if found.get(each) is not None), None)
            if name is None:
                name = kind.title()
                groups[kind], found[name] = [*groups[kind], name], found.get(name) or []
            have = {shown(each).casefold() for each in found[name]}
            found[name] = [*found[name], *(text for text in mine.values() if text.casefold() not in have)]

    def words(self, child: bool) -> str:
        """Said after the rest, so a quiet phone isn't taken for a free day."""
        return "" if not self.quiet else fridge.QUIET_CHILD if child else fridge.QUIET


def _is_on(event: Event, first: date, last: date) -> bool:
    """An all-day one ends on the day after its last. So does one that ends at midnight."""
    if event.all_day:
        return event.start <= last and event.end > first
    ends = event.end - timedelta(microseconds=1) if event.end > event.start else event.end
    return event.start.date() <= last and ends.date() >= first


def rooms_picked(options: Mapping[str, Any]) -> tuple[str, ...]:
    """The rooms whose questions the adults' phones may read. Never a child's."""
    return tuple(set(options.get(CONF_PHONES, {}).get(CONF_PHONES_SPOKEN, ())) - childrens_rooms(options))


def rooms_kept(hass: HomeAssistant, options: Mapping[str, Any]) -> tuple[str, ...]:
    return rooms_picked(options) if hass.data.get(LINK) else ()


async def async_keep_spoken(hass: HomeAssistant, question: str, answer: str, room: str, room_name: str) -> None:
    if link := hass.data.get(LINK):
        await link.extras.keep_spoken(question, answer, room, room_name)


async def async_forget_last_spoken(hass: HomeAssistant, room: str) -> bool:
    return bool((link := hass.data.get(LINK)) and await link.extras.forget_last_spoken(room))


_NOBODYS = Shared()


def shared(hass: HomeAssistant, today: date) -> Shared:
    return link.shared(today) if (link := hass.data.get(LINK)) else _NOBODYS


def as_one(lists: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """For a picture, which has room for only a few lists and nothing to tick: what's from the
    phones goes on the end of the home's own."""
    out = [each for each in lists if each["id"] not in ON_THE_LIST.values()]
    for each in lists:
        if each["id"] in ON_THE_LIST.values():
            if out and out[0]["items"] is not None:
                out[0] = {**out[0], "items": [*out[0]["items"], *each["items"]]}
            else:
                out.append(each)
    return out


def people(hass: HomeAssistant) -> list[str]:
    """So the shield hides their names as well, and "when is Ella's sports day" is known to be
    about this family."""
    if (link := hass.data.get(LINK)) is None:
        return []
    return [*link.people(), *sorted(filter(None, map(from_a_calendar, link.names())))]


async def async_tick(hass: HomeAssistant, which_list: str, its: str, done: bool) -> bool | None:
    """None if it isn't one of the phones' lists."""
    kind = next((kind for kind, one in ON_THE_LIST.items() if one == which_list), None)
    if kind is None or (link := hass.data.get(LINK)) is None:
        return None
    return await link.async_tick(kind, its, done)


async def async_tick_alike(hass: HomeAssistant, kind: str, text: str, done: bool) -> None:
    """The same thing ticked off on one of the home's own lists."""
    if link := hass.data.get(LINK):
        await link.async_tick_alike(kind, shown(text), done)
