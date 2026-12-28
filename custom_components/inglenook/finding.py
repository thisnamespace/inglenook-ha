"""What the home's own TVs and players say they can do, asked through Home Assistant.

Every media player in Home Assistant reports what it supports: a list of apps or
inputs, whether it can be searched, whether it has a library to browse. That's all
this uses, so any TV, box or library works to the extent that it says so.

Only players shown to Assist are used. Film titles are kept in memory for a while,
because a library is slow to read, and never sent to a model.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.components.media_player import (
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature as Can,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

from .spaces import about_the_tv, about_what_is_playing
from .watch import films_like, plain

_LOGGER = logging.getLogger(__name__)
_PLAYER = "media_player"

KEEP_FILMS_SECONDS = 60 * 60
# A library can be huge, and someone is waiting
MOST_LOOKS, LOOK_SECONDS, DEEPEST = 30, 8, 4
WAKE_SECONDS = 8
# How long to wait for a library to appear after its app is opened
APPEAR_SECONDS = 15


@dataclass(frozen=True)
class Player:
    entity_id: str
    name: str
    area_id: str | None
    area: str | None
    can: Can
    is_a_screen: bool
    is_a_speaker: bool = False
    awake: bool = True
    maker: str = ""  # the integration it comes from
    library: str = ""  # players from one server share a library


@dataclass(frozen=True)
class App:
    name: str
    content_id: str | None = None  # None means it's in the player's source list
    content_type: str | None = None


@dataclass(frozen=True)
class Film:
    """Something to play."""

    title: str
    content_id: str
    content_type: str


def _nearest_first(players: list[Player], rooms: Sequence[str]) -> tuple[list[Player], list[Player]]:
    """Those in the speaker's own room, and those in the rest of its space."""
    return (
        [p for p in players if rooms and p.area_id == rooms[0]],
        [p for p in players if p.area_id in rooms[1:]],
    )


class Finder:
    """Finds players, apps and films."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._films: dict[str, tuple[float, list[Film]]] = {}

    def players(self) -> list[Player]:
        """Every player a room may use that is there now."""
        return [player for player in self._every_player() if player.awake]

    def _every_player(self) -> list[Player]:
        """With the ones that aren't there. A library's player often vanishes while its
        app is closed."""
        return [
            self._player(state)
            for state in self._hass.states.async_all(_PLAYER)
            if async_should_expose(self._hass, conversation.DOMAIN, state.entity_id)
        ]

    def _player(self, state: State) -> Player:
        entry = er.async_get(self._hass).async_get(state.entity_id)
        area_id = entry.area_id if entry else None
        if entry and area_id is None and entry.device_id:
            device = dr.async_get(self._hass).async_get(entry.device_id)
            area_id = device.area_id if device else None
        area = ar.async_get(self._hass).async_get_area(area_id) if area_id else None
        return Player(
            state.entity_id,
            state.name,
            area_id,
            area.name if area else None,
            Can(state.attributes.get("supported_features", 0)),
            state.attributes.get("device_class")
            in (MediaPlayerDeviceClass.TV, MediaPlayerDeviceClass.PROJECTOR),
            state.attributes.get("device_class") == MediaPlayerDeviceClass.SPEAKER,
            state.state != "unavailable",
            entry.platform if entry else "",
            (entry.config_entry_id if entry else None) or state.entity_id,
        )

    def around(
        self, where: str | None, rooms: Sequence[str], *, screens: bool = True
    ) -> list[Player]:
        """The players someone means: the ones they named, or else those in the same
        room, or the rest of the space it shares, or else all of them. Screens come
        before speakers, or after them for music."""
        every = self.players()
        if not self._named(every, where):  # a TV across the room beats a speaker in this one
            for group in _nearest_first(every, rooms):
                if wanted := [p for p in group if p.is_a_screen is screens]:
                    return wanted
        players = self._in_scope(every, where, rooms)
        return [p for p in players if p.is_a_screen is screens] or players

    def with_films(self, where: str | None, rooms: Sequence[str]) -> list[Player]:
        """The players that could have films. A library is often a player of its own,
        next to the TV it plays on, so this looks past the TV itself."""
        players = [p for p in self._every_player() if not p.is_a_speaker and Can.PLAY_MEDIA in p.can]
        return sorted(self._in_scope(players, where, rooms), key=lambda p: not p.is_a_screen)

    @staticmethod
    def _named(players: list[Player], where: str | None) -> list[Player]:
        if not where:
            return []
        return [
            p for p in players
            if where in (plain(p.name), plain(p.area or ""))
            or (p.area and where.startswith(f"{plain(p.area)} ") and not p.is_a_speaker)
        ]

    def _in_scope(self, players: list[Player], where: str | None, rooms: Sequence[str]) -> list[Player]:
        if named := self._named(players, where):
            return named
        return next((group for group in _nearest_first(players, rooms) if group), players)

    def across_the_room(self, text: str, rooms: Sequence[str]) -> str | None:
        """The one TV this is about, if it's in the same space but not
        in the speaker's own room. Home Assistant only looks in that one room, so "pause"
        said in the kitchen would miss the TV everyone is watching."""
        own, rest = _nearest_first(self.players(), rooms)
        if about_the_tv(text):
            if any(p.is_a_screen for p in own):
                return None
            tvs = [p for p in rest if p.is_a_screen]
        elif about_what_is_playing(text):
            if any(self._is_on(p) for p in own):
                return None
            tvs = [p for p in rest if self._is_on(p)]
        else:
            return None
        return tvs[0].entity_id if len(tvs) == 1 else None

    def _is_on(self, player: Player) -> bool:
        return self._hass.states.get(player.entity_id).state in ("playing", "paused", "buffering", "on")

    def spoken_name(self, player: Player) -> str:
        """What to call it. A library's player has a name nobody would say, so it goes
        by the TV in the same room."""
        if player.is_a_screen or not player.area_id:
            return player.name
        screens = [p for p in self.players() if p.is_a_screen and p.area_id == player.area_id]
        return screens[0].name if len(screens) == 1 else player.name

    async def way_in(self, player: Player) -> tuple[Player, App] | None:
        """The TV in the same room, and the app on it, that would bring this player
        back. The app has the same name as the integration the player comes from."""
        if not player.area_id or not player.maker:
            return None
        for tv in self.players():
            if tv.area_id == player.area_id and tv.maker != player.maker:
                for app in await self.apps(tv):
                    if _belongs(app.name, player):
                        return tv, app
        return None

    async def appears(self, player: Player) -> bool:
        """Wait for it to come back. Some libraries need asking to look again."""
        for turn in range(APPEAR_SECONDS):
            if self._hass.states.get(player.entity_id).state != "unavailable":
                return True
            if turn % 5 == 2:
                await self._look_again(player)
            await asyncio.sleep(1)
        return False

    async def _look_again(self, player: Player) -> None:
        registry = er.async_get(self._hass)
        entry = registry.async_get(player.entity_id)
        if entry is None or entry.config_entry_id is None:
            return
        for other in er.async_entries_for_config_entry(registry, entry.config_entry_id):
            if other.domain == "button" and "scan_clients" in other.unique_id:
                try:
                    await self._hass.services.async_call(
                        "button", "press", {"entity_id": other.entity_id}, blocking=True
                    )
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("Could not look for players again")

    def places(self) -> set[str]:
        """What someone might call a player or its room."""
        return {name for p in self.players() for name in (p.name, p.area) if name}

    async def apps(self, player: Player) -> list[App]:
        """The apps and inputs a player says it has."""
        state = self._hass.states.get(player.entity_id)
        listed = (state.attributes.get("source_list") if state else None) or []
        if Can.SELECT_SOURCE in player.can and listed:
            return [App(name) for name in listed]
        if Can.BROWSE_MEDIA not in player.can:
            return []
        # Some list their apps to browse instead
        found: list[App] = []
        root = await self._browse(player)
        for item in getattr(root, "children", None) or []:
            inside = [item]
            if item.can_expand and item.children_media_class == MediaClass.APP:
                inside = getattr(await self._browse(player, item), "children", None) or []
            found += [
                App(i.title, i.media_content_id, i.media_content_type)
                for i in inside
                if i.can_play and i.media_class == MediaClass.APP
            ]
        return found

    async def films(self, player: Player) -> list[Film]:
        """Every film in the player's library, if it has one it can be browsed for."""
        now = self._hass.loop.time()
        kept = self._films.get(player.library)
        if kept and (now - kept[0] < KEEP_FILMS_SECONDS or not player.awake):
            return kept[1]  # out of date is better than nothing while it's away
        if not player.awake or not {Can.BROWSE_MEDIA, Can.PLAY_MEDIA} <= set(player.can):
            return []
        found: list[Film] = []
        try:
            async with asyncio.timeout(LOOK_SECONDS):
                await self._walk(player, found)
        except TimeoutError:
            _LOGGER.debug("Stopped reading a library that took too long")
        films = list({film.title: film for film in found}.values())
        if films:
            self._films[player.library] = (now, films)
        return films

    async def _walk(self, player: Player, found: list[Film]) -> None:
        """Look through folders, the likeliest first, and stop before it drags."""
        waiting: list[tuple[int, int, Any]] = [(0, 0, None)]
        looks = 0
        while waiting and looks < MOST_LOOKS:
            waiting.sort(key=lambda each: each[:2])
            _, depth, folder = waiting.pop(0)
            looks += 1
            listing = await self._browse(player, folder)
            for item in getattr(listing, "children", None) or []:
                if item.media_class == MediaClass.MOVIE and item.can_play:
                    found.append(Film(item.title, item.media_content_id, item.media_content_type))
                elif item.can_expand and depth + 1 < DEEPEST and item.media_class not in _NOT_FILMS:
                    likely = item.children_media_class == MediaClass.MOVIE or any(
                        word in plain(item.title) for word in ("film", "movie")
                    )
                    waiting.append((0 if likely else 1, depth + 1, item))

    async def find_film(self, player: Player, title: str) -> list[Film]:
        """Films by this name. A player that can search is asked to; otherwise its
        library is read."""
        if player.awake and {Can.SEARCH_MEDIA, Can.PLAY_MEDIA} <= set(player.can):
            reply = await self._ask(
                player, "search_media", search_query=title, media_filter_classes=[MediaClass.MOVIE]
            )
            results = {
                i.title: Film(i.title, i.media_content_id, i.media_content_type)
                for i in getattr(reply, "result", None) or []
                if i.can_play and i.media_class == MediaClass.MOVIE
            }
            # A search returns what's near enough. This wants what was asked for
            if found := films_like(title, results):
                return [results[name] for name in found]
        films = {film.title: film for film in await self.films(player)}
        return [films[name] for name in films_like(title, films)]

    async def find_music(self, player: Player, wanted: str) -> Film | None:
        """The first match that is music. Home Assistant's own "play" takes the first
        of anything, so a child asking for a song could be given a film."""
        if not {Can.SEARCH_MEDIA, Can.PLAY_MEDIA} <= set(player.can):
            return None
        reply = await self._ask(
            player, "search_media", search_query=wanted, media_filter_classes=sorted(_MUSIC)
        )
        for item in getattr(reply, "result", None) or []:
            if item.can_play and item.media_class in _MUSIC:
                return Film(item.title, item.media_content_id, item.media_content_type)
        return None

    def knows_film(self, player: Player, title: str) -> bool:
        """Is this in a library already read? Quick, so it can be asked of anything."""
        kept = self._films.get(player.library)
        return bool(kept and films_like(title, [film.title for film in kept[1]]))

    def can_see_inside(self, app: str, libraries: Sequence[Player]) -> bool:
        """Has the library that goes with this app been read?"""
        return any(_belongs(app, p) and self.has_been_read(p) for p in libraries)

    def has_been_read(self, player: Player) -> bool:
        return player.library in self._films

    async def open(self, player: Player, app: App) -> bool:
        if not await self._wake(player):
            return False
        if app.content_id is None:
            return await self._do(player, "select_source", source=app.name)
        return await self._do(
            player, "play_media", media_content_id=app.content_id, media_content_type=app.content_type
        )

    async def play(self, player: Player, film: Film) -> bool:
        return await self._wake(player) and await self._do(
            player, "play_media", media_content_id=film.content_id, media_content_type=film.content_type
        )

    async def _wake(self, player: Player) -> bool:
        """Turn it on if it's off, and give it a moment."""
        state = self._hass.states.get(player.entity_id)
        if state is None:
            return False
        if state.state not in ("off", "standby") or Can.TURN_ON not in player.can:
            return True
        if not await self._do(player, "turn_on"):
            return False
        for _ in range(WAKE_SECONDS * 2):
            if self._hass.states.get(player.entity_id).state not in ("off", "standby"):
                return True
            await asyncio.sleep(0.5)
        return True  # it may not say, so try anyway

    async def _browse(self, player: Player, folder: Any = None) -> Any:
        where = (
            {"media_content_id": folder.media_content_id, "media_content_type": folder.media_content_type}
            if folder
            else {}
        )
        return await self._ask(player, "browse_media", **where)

    async def _ask(self, player: Player, service: str, **data: Any) -> Any:
        """Ask a player something. None if it couldn't answer."""
        try:
            reply = await self._hass.services.async_call(
                _PLAYER, service, {"entity_id": player.entity_id, **data}, blocking=True, return_response=True
            )
        except Exception:  # noqa: BLE001  each kind of player fails in its own way
            return None
        return reply.get(player.entity_id)

    async def _do(self, player: Player, service: str, **data: Any) -> bool:
        try:
            await self._hass.services.async_call(
                _PLAYER, service, {"entity_id": player.entity_id, **data}, blocking=True
            )
        except Exception:  # noqa: BLE001
            return False
        return True


def _belongs(app: str, player: Player) -> bool:
    """Is this the app the player comes from?"""
    return plain(app).replace(" ", "") == player.maker.replace("_", "")


_MUSIC = frozenset(
    {MediaClass.ALBUM, MediaClass.ARTIST, MediaClass.TRACK, MediaClass.MUSIC, MediaClass.PLAYLIST}
)
_NOT_FILMS = _MUSIC | frozenset(
    {MediaClass.PODCAST, MediaClass.TV_SHOW, MediaClass.SEASON, MediaClass.EPISODE, MediaClass.IMAGE}
)


def every_app(hass: HomeAssistant) -> Sequence[str]:
    """Every app and input any player lists now, for the options page."""
    names = {
        name
        for state in hass.states.async_all(_PLAYER)
        for name in state.attributes.get("source_list") or []
    }
    return sorted(names, key=str.casefold)
