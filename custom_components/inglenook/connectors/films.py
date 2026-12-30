"""Films and programmes the family has on Plex: what to watch, what's half watched, and have we
got it. Nothing here plays, changes, deletes or asks for anything, and it only ever reads.

It goes through the integration the family already has. That holds the sign-in, and it's used
from there each time, never kept, copied or logged here. Each request goes to the family's own
server and nowhere else, has a time limit, and never follows the server to another address,
because the sign-in would go with it.

What's been watched is one person's, and a sign-in only shows its own. So it's said whose it is,
and where that can't be told for certain it isn't shown.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import random
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from time import monotonic
from typing import Any
from xml.etree import ElementTree

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .. import ability_rules as abilities
from ..ability_rules import Ability, Answer, Cannot, Need
from ..home_link import SERVICES, Phone
from . import films_rules as rules

_LOGGER = logging.getLogger(__name__)
_PLEX = "plex"
# Seconds. The phone gives up at 8, and what's found is worth having without its posters
FIND_WITHIN, DRAW_WITHIN, PEOPLE_WITHIN, _ONE_REQUEST = 4.5, 2.0, 3.0, 3.0
_MOST_READ = 12 * 1024 * 1024  # bytes of a list
_A_HANDFUL, _MOST_LISTED, _LOOKED_THROUGH = 12, 20, 1000
_NOT_NEEDED = "Media,Country,Guid,Rating,Collection,Director,Writer,Role,Producer,Similar,Style,Mood,Format"
_ODD = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # in a summary, one of these would lose the whole list
_FILMS, _PROGRAMMES = "1", "2"  # as the service numbers them

_AGE = Need("age", "age", "Age of the youngest", must=True, least=0, most=18)
_MINUTES = Need("minutes", "minutes", "Minutes you've got", least=10, most=300)
_MOOD = Need("mood", "choice", "Kind of thing", choices=rules.MOODS)
ABILITIES = [
    Ability(
        "watch.pick", "What shall we watch", "Picks a few films and programmes you have that haven't been started, to suit an age and the time you've got.", abilities.WATCHING,
        ("what shall we watch", "pick a film for us", "find us something to watch", "something to watch in {minutes} minutes", "a film for a {age} year old"), (_AGE, _MINUTES, _MOOD),
    ),
    Ability(
        "watch.half", "Carry on watching", "Shows what's half watched by the one person your home's library is signed in as.", abilities.WATCHING,
        ("carry on watching", "what's half watched", "what was I watching", "which film didn't I finish"),
    ),
    Ability(
        "watch.have", "Have we got it", "Looks for a film or a programme by name in the ones you have.", abilities.WATCHING,
        ("have we got the film {title}", "have we got {title} to watch", "is there a film called {title}", "can we watch {title}"), (Need("title", "words", "Film or programme", must=True),),
    ),
]


class _Refused(Exception):
    """The server said no: this sign-in may not see that."""


@dataclass(frozen=True)
class _Server:
    id: str  # its config entry's
    title: str
    wrapper: Any  # the integration's own
    plex: Any  # the library's


class _Asking:
    """What can be asked of one server before the time's up. Used in an executor. It makes its own
    requests with the server's session: the library fetches a title again for each thing that's
    missing from it, and writes titles in its log."""

    def __init__(self, server: _Server, within: float) -> None:
        self.server, self._end = server, monotonic() + within

    def bytes(self, path: str, most: int = _MOST_READ, headers: Mapping[str, str] | None = None, **params: str) -> bytes:
        plex, left, raw = self.server.plex, self._end - monotonic(), bytearray()
        if left <= 0:
            raise TimeoutError
        with plex._session.get(plex.url(path), params=params, headers=plex._headers(**headers or {}), timeout=min(left, _ONE_REQUEST), stream=True, allow_redirects=False) as reply:
            if reply.status_code in (401, 403):
                raise _Refused
            if reply.status_code != 200:
                raise ValueError
            for some in reply.iter_content(65_536):
                raw += some
                if len(raw) > most:
                    raise ValueError
                if monotonic() > self._end:
                    raise TimeoutError
        return bytes(raw)

    def list(self, path: str, most: int | None = None, **params: str) -> ElementTree.Element:
        only = {"X-Plex-Container-Start": "0", "X-Plex-Container-Size": str(most)} if most else {}
        return ElementTree.fromstring(_ODD.sub(b"", self.bytes(path, headers=only, **params)))

    def libraries(self) -> dict[str, dict[str, str]]:
        return {each.attrib["key"]: each.attrib for each in self.list("/library/sections") if rules.is_for_watching(each.attrib)}


class Films:
    tick = SERVICES
    LABEL = "Film and programme libraries"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, picked: Collection[str]) -> None:
        self._hass, self._picked = hass, list(dict.fromkeys(picked))
        self._chance = random.SystemRandom()

    @staticmethod
    async def found(hass: HomeAssistant) -> dict[str, str]:
        return {each.entry_id: each.title for each in hass.config_entries.async_entries(_PLEX, include_ignore=False, include_disabled=False)}

    async def abilities(self) -> list[Ability]:
        """The same whether or not a server is on just now. A phone turns off one that goes away."""
        there = await self.found(self._hass)
        return list(ABILITIES) if any(each in there for each in self._picked) else []

    async def people(self) -> list[dict[str, str]]:
        said = await self._each(lambda asking: _who(asking)[1], PEOPLE_WITHIN)
        return list({each["id"]: each for some in said if some for each in some}.values())

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, phone: Phone) -> Answer:
        if its.id == "watch.pick":
            return await self._pick(told["age"], told.get("minutes"), told.get("mood"))
        return await (self._half() if its.id == "watch.half" else self._have(told["title"]))

    # --- the three of them --------------------------------------------------------

    async def _pick(self, age: int, minutes: int | None, mood: str | None) -> Answer:
        found = _together(await self._each(lambda asking: _new_ones(asking, age, minutes, mood), FIND_WITHIN))
        if not found:
            return Answer([{"is": "line", "text": "Nothing fits that. Try another kind, or more time."}])
        return await self._listed("You could watch", rules.handful(found, _A_HANDFUL, self._chance))

    async def _half(self) -> Answer:
        said = await self._each(_half_watched, FIND_WITHIN)
        known = [each for each in said if each is not None and each != "nobody"]
        if not known and "nobody" in said:
            return Answer([{"is": "line", "text": "Home can't tell whose viewing this is, so it isn't shown."}])
        found = sorted(_together(known), key=lambda each: each["at"], reverse=True)[:_MOST_LISTED]
        if not found:
            return Answer([{"is": "line", "text": "Nothing's half watched."}, *self._missing(said)])
        return await self._listed("Half watched", found, self._missing(said))

    async def _have(self, title: str) -> Answer:
        said = await self._each(lambda asking: _called(asking, title), FIND_WITHIN)
        found = _together(said)[:_MOST_LISTED]
        if not found:
            return Answer([{"is": "line", "text": f"There isn't one called \u201c{title}\u201d."}, *self._missing(said)])
        if len(self._picked) > 1:
            for each in found:
                each["place"] = f"{each['place']}, {each['server'].title}"
        return await self._listed("You've got", found, self._missing(said))

    def _missing(self, said: list[Any]) -> list[dict[str, Any]]:
        return [{"is": "line", "text": "One of your libraries couldn't be reached, so there may be more."}] if None in said else []

    # --- asking -------------------------------------------------------------------

    async def _each[T](self, ask: Callable[[_Asking], T], within: float) -> list[T | None]:
        """What each server that was picked says, in order, all at once. None for one that's away."""

        def safely(server: _Server) -> T | None:
            try:
                return ask(_Asking(server, within))
            except Exception as err:  # noqa: BLE001  its own words can have a title or an address in them
                _LOGGER.debug("A library couldn't be asked (%s)", type(err).__name__)
                return None

        there = {each.entry_id: each for each in self._hass.config_entries.async_entries(_PLEX) if each.entry_id in self._picked}
        asking = [self._hass.async_add_executor_job(safely, server) if (server := _server(there.get(each))) else None for each in self._picked]
        if waiting := [each for each in asking if each]:
            await asyncio.wait(waiting, timeout=within + 0.2)
        return [each.result() if each and each.done() else None for each in asking]

    async def _listed(self, title: str, found: Iterable[Mapping[str, Any]], more: Iterable[dict[str, Any]] = ()) -> Answer:
        found = list(found)
        drawn = await self._drawn(found)
        items = [{**{key: value for key, value in each.items() if key not in ("server", "poster", "same", "liked", "at")}, **({"picture": drawn[each["id"]]} if each["id"] in drawn else {})} for each in found]
        return Answer([{"is": "list", "title": title, "items": items}, *more])

    async def _drawn(self, found: Iterable[Mapping[str, Any]]) -> dict[str, str]:
        """The posters that could be had in the time, by id."""
        left, drawn = [each for each in found if rules.is_a_poster(each["poster"])][::-1], {}
        end = monotonic() + DRAW_WITHIN

        def some() -> None:
            while left and (more := end - monotonic()) > 0:
                try:
                    each = left.pop()
                    if poster := _poster(_Asking(each["server"], more), each["poster"]):
                        drawn[each["id"]] = base64.b64encode(poster).decode()
                except Exception as err:  # noqa: BLE001  one without a poster is still worth having
                    _LOGGER.debug("A poster couldn't be had (%s)", type(err).__name__)

        if left:
            await asyncio.wait([self._hass.async_add_executor_job(some) for _ in range(4)], timeout=DRAW_WITHIN + 0.2)
        return dict(drawn)


def _server(entry: ConfigEntry | None) -> _Server | None:
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None
    wrapper = entry.runtime_data.server
    return _Server(entry.entry_id, entry.title, wrapper, wrapper.plex_server)


def _together(said: list[list[dict[str, Any]] | None]) -> list[dict[str, Any]]:
    if all(each is None for each in said):
        raise Cannot(abilities.NOT_REACHED)
    return [item for each in said if each for item in each]


# --- one server. These wait, so they're for an executor -------------------------------

def _item(asking: _Asking, its: ElementTree.Element, words: dict[str, Any]) -> dict[str, Any]:
    server, at = asking.server, its.attrib
    poster = at.get("grandparentThumb") if at.get("type") == "episode" else at.get("thumb")
    return {**words, "id": f"{server.id}-{at.get('ratingKey', '')}", "server": server, "poster": poster}


def _genres(its: ElementTree.Element) -> list[str]:
    return [each.get("tag", "") for each in its.iter("Genre")]


def _new_ones(asking: _Asking, age: int, minutes: int | None, mood: str | None) -> list[dict[str, Any]]:
    """The server is asked for some at random, and what it sends is checked here."""
    found, failed = [], None
    libraries = asking.libraries()
    for key, library in libraries.items():
        films = library["type"] == "movie"
        want = {"type": _FILMS if films else _PROGRAMMES, "sort": "random", "excludeElements": _NOT_NEEDED}
        if films:
            want |= {"unwatched": "1", **({"duration<<": str(minutes * 60_000 + 1)} if minutes else {})}
        try:
            if mood:
                kinds = [each.get("key", "") for each in asking.list(f"/library/sections/{key}/genre", type=want["type"]) if rules.has_mood(each.get("title"), mood)]
                if not kinds:
                    continue
                want["genre"] = ",".join(kinds)
            for each in asking.list(f"/library/sections/{key}/all", _LOOKED_THROUGH, **want):
                if each.get("title") and rules.suits(each.attrib, age, minutes):
                    same = (each.get("title", "").casefold(), each.get("year", ""))
                    found.append({**_item(asking, each, rules.shown(each.attrib, _genres(each))), "same": same, "liked": _liked(each)})
        except Exception as err:  # noqa: BLE001  one library that's slow mustn't lose what the others have
            failed = err
    if failed and not found:
        raise failed
    return found


def _liked(its: ElementTree.Element) -> float:
    try:
        return min(10.0, float(its.get("audienceRating") or its.get("rating") or 5))
    except ValueError:
        return 5.0


def _half_watched(asking: _Asking) -> list[dict[str, Any]] | str:
    whose, _ = _who(asking)
    if whose is None:
        return "nobody"
    libraries, found = asking.libraries(), []
    for each in asking.list("/hubs/continueWatching/items", 50):
        if each.get("librarySectionID") in libraries and (words := rules.half(each.attrib, _genres(each))):
            found.append({**_item(asking, each, words), "whose": whose, "at": int(each.get("lastViewedAt") or 0)})
    return found


def _called(asking: _Asking, title: str) -> list[dict[str, Any]]:
    libraries, found = asking.libraries(), {}
    for each in asking.list("/hubs/search", query=title, limit="30").iter():
        if each.get("type") in ("movie", "show") and each.get("ratingKey") and each.get("librarySectionID") in libraries and rules.is_it(title, each.get("title")):
            item = _item(asking, each, rules.shown(each.attrib, _genres(each)))
            found[item["id"]] = {**item, "place": libraries[each.get("librarySectionID", "")].get("title", "")}
    return list(found.values())


def _who(asking: _Asking) -> tuple[str | None, list[dict[str, str]]]:
    """Whose sign-in it is. The integration asked that when it started, and what it was told is
    read as it's kept, because asking for it can go out to the internet."""
    account = getattr(asking.server.wrapper, "_plex_account", None)
    name = str(getattr(account, "title", None) or getattr(account, "username", None) or "")
    called = {each for each in (getattr(account, "username", None), getattr(account, "email", None), getattr(account, "title", None)) if each}
    try:
        listed = [(each.get("id", ""), each.get("name", "")) for each in asking.list("/accounts")]
    except _Refused:
        listed = None
    return rules.who(getattr(account, "id", None), name, called, listed, asking.server.plex.myPlexUsername)


def _poster(asking: _Asking, path: str) -> bytes | None:
    """The server makes a small one if it can, or else it's the whole one."""
    try:
        if drawn := rules.draw(asking.bytes("/photo/:/transcode", rules.MOST_FETCHED, url=path, width="240", height="360", minSize="1", upscale="0")):
            return drawn
    except (OSError, ValueError, _Refused):
        pass
    return rules.draw(asking.bytes(path, rules.MOST_FETCHED))
