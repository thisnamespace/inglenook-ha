"""Finds music, playlists and radio stations on the home's own players.

Each player says in Home Assistant whether it can be searched, whether it has things to
browse, and which sources it has. That's all this goes by. A search is tried first, except
for a playlist, since a search could find a stranger's with the same name. Then it looks
through what there is to browse, the likeliest folders first, and stops before it drags.

Home Assistant's own "play" takes the first match of any kind, so a song could turn out to
be a film. This takes only things that are music.

For a child, and in a child's room whoever is asking, it plays only what the player calls
music, and nothing whose title says it's explicit. The radio is only if a grown-up allows it.

**An account isn't a speaker.** Some music services are a player in Home Assistant that's
really somebody's account, and play on whichever of their speakers was last awake, perhaps in
another room. So put a child's account in the child's room, and before it plays it's pointed
at a speaker in that room. If it can't see one, it doesn't play.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Any

from homeassistant.components.media_player import MediaClass, MediaPlayerEntityFeature as Can
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

from .finding import _MUSIC, _NOT_FILMS, App, Film, Finder, Player
from .music_words import MUSIC, PLAYLIST, RADIO, SOMETHING, Wanted, best, how_likely, is_for_radio, marked_explicit
from .watch import allowed_from_a_room, plain

_LOGGER = logging.getLogger(__name__)

# Someone is waiting, and there may be thousands of stations
SEARCH_SECONDS, MOST_FOLDERS, DEEPEST = 12, 25, 4
_FOR_ANYONE = _MUSIC | {MediaClass.CHANNEL, MediaClass.GENRE, MediaClass.PODCAST, MediaClass.COMPOSER, MediaClass.CONTRIBUTING_ARTIST}
_NOT_MUSIC = (_NOT_FILMS - _MUSIC - {MediaClass.PODCAST}) | {MediaClass.MOVIE, MediaClass.VIDEO, MediaClass.GAME}
_SOURCE = "media-source://"
# Home Assistant keeps these beside the music. The first is every camera in the house
_NOT_THESE = tuple(f"{_SOURCE}{name}" for name in ("camera", "tts", "image", "image_upload", "ai_task", "assist_satellite"))
_EPISODES = (MediaClass.EPISODE, MediaClass.TV_SHOW, MediaClass.SEASON, "tvshow")
_WATCHED = (*_EPISODES, MediaClass.MOVIE, MediaClass.VIDEO)


class MusicFinder(Finder):
    """Also finds music."""

    _radio = True  # whether a child may have it, for the search that's going on

    def for_music(self, where: str | None, rooms: Sequence[str], tv: bool = False) -> list[Player]:
        """The players to try: the ones named, or the ones here. Never another room's,
        because nobody asked for music there. With no room to go by, the only one there is."""
        players = [p for p in self.players() if Can.PLAY_MEDIA in p.can or Can.SELECT_SOURCE in p.can and not p.is_a_screen]
        if where and not tv:
            players = self._named(players, where)
        elif rooms:
            here = [p for p in players if p.area_id == rooms[0]]
            players = here or [p for p in players if p.area_id in rooms]
        elif len(players) > 1:
            return []
        if tv:
            players = [p for p in players if p.is_a_screen]
        return sorted(players, key=lambda p: (p.is_a_screen, Can.SEARCH_MEDIA not in p.can))

    async def find(self, players: Sequence[Player], wanted: Wanted, *, gently: bool, radio: bool = True) -> tuple[Player, Film | App] | None:
        """The first of these that has it."""
        near: list[tuple[Player, Film | App]] = []
        self._radio = radio or not gently
        try:
            async with asyncio.timeout(SEARCH_SECONDS):
                for player in players:
                    if found := await self._find_on(player, wanted, gently, near):
                        return player, found
        except TimeoutError:
            _LOGGER.debug("Stopped looking for music, since it was taking too long")
        return near[0] if near else None

    async def _find_on(self, player: Player, wanted: Wanted, gently: bool, near: list) -> Film | App | None:
        if (not gently or self._radio and wanted.kind == RADIO) and (source := self._source(player, wanted)):
            return source
        if Can.PLAY_MEDIA not in player.can:
            return None
        searches = [self._search, self._look_through]
        for look in searches if wanted.kind == MUSIC else reversed(searches):
            if found := await look(player, wanted, gently, near):
                return found
        return None

    def _source(self, player: Player, wanted: Wanted) -> App | None:
        """Some speakers list their stations as sources, like the inputs on a TV."""
        state = self._hass.states.get(player.entity_id)
        if player.is_a_screen or Can.SELECT_SOURCE not in player.can or state is None or self.is_an_account(player):
            return None
        names = [name for name in state.attributes.get("source_list") or [] if allowed_from_a_room(name)]
        if wanted.kind == RADIO:
            return next((App(name) for name in names if is_for_radio(name)), None)
        found = best(wanted, names) if wanted.kind == MUSIC else None
        return App(names[found[0]]) if found and found[1] else None

    async def _search(self, player: Player, wanted: Wanted, gently: bool, near: list) -> Film | None:
        if Can.SEARCH_MEDIA not in player.can or wanted.kind in (RADIO, SOMETHING) or not wanted.what:
            return None
        kinds = sorted({MediaClass.PLAYLIST} if wanted.kind == PLAYLIST else _MUSIC if gently else _FOR_ANYONE)
        first: Film | None = None
        for words in wanted.ways_to_ask():
            reply = await self._ask(player, "search_media", search_query=words, media_filter_classes=kinds)
            items = [i for i in getattr(reply, "result", None) or [] if i.media_class in kinds and self._may_play(i, player, "", gently)]
            if found := best(wanted, [item.title for item in items]):
                return _to_play(items[found[0]])
            if items and first is None and wanted.kind == MUSIC:
                first = _to_play(items[0])  # "some jazz" finds a playlist with another name
        return first

    async def _look_through(self, player: Player, wanted: Wanted, gently: bool, near: list) -> Film | None:
        """Its favourites, playlists and stations."""
        if Can.BROWSE_MEDIA not in player.can:
            return None
        waiting: list[tuple[int, int, int, Any, str]] = [(0, 0, 0, None, "")]
        opened = 0
        close: Film | None = None
        while waiting and opened < MOST_FOLDERS:
            waiting.sort(key=lambda each: each[:3])
            _, depth, _, folder, path = waiting.pop(0)
            opened += 1
            listing = await self._browse(player, folder)
            items = getattr(listing, "children", None) or []
            playable = [i for i in items if self._may_play(i, player, path, gently)]
            if wanted.kind in (RADIO, SOMETHING) or not wanted.what:
                if first := _first(wanted, playable, path):
                    return _to_play(first)
            else:
                if wanted.kind == PLAYLIST:
                    playable = [i for i in playable if i.media_class == MediaClass.PLAYLIST]
                if found := best(wanted, [item.title for item in playable]):
                    chosen = _to_play(playable[found[0]])
                    if found[1]:
                        return chosen
                    if close is None:
                        close = chosen
                        near.append((player, chosen))
                if found := await self._search_inside(listing, wanted, player, path, gently):
                    return found
            for item in items:
                if self._worth_opening(item, wanted, gently) and depth + 1 < DEEPEST:
                    # Everything in a likely folder is likely too, but the folder itself comes first
                    likely = min(how_likely(wanted.kind, item.title), 2 if depth and how_likely(wanted.kind, path) < 3 else 3)
                    waiting.append((likely, depth + 1, len(waiting), item, f"{path} {item.title}"))
        return close

    async def _search_inside(self, listing: Any, wanted: Wanted, player: Player, path: str, gently: bool) -> Film | None:
        """A folder of Home Assistant's own, such as a list of radio stations, may take a search."""
        where = str(getattr(listing, "media_content_id", ""))
        if not getattr(listing, "can_search", False) or not where.startswith(_SOURCE) or "media_source" not in self._hass.config.components:
            return None
        from homeassistant.components.media_player import SearchMediaQuery
        from homeassistant.components.media_source import async_search_media

        try:
            reply = await async_search_media(self._hass, where, SearchMediaQuery(search_query=wanted.what))
        except Exception:  # noqa: BLE001  each source fails in its own way
            return None
        items = [i for i in reply.result if self._may_play(i, player, path, gently)]
        if wanted.kind == PLAYLIST:
            items = [i for i in items if i.media_class == MediaClass.PLAYLIST]
        found = best(wanted, [item.title for item in items])
        return _to_play(items[found[0]]) if found else None

    def _may_play(self, item: Any, player: Player, path: str, gently: bool) -> bool:
        if not item.can_play or str(item.media_content_id).startswith(_NOT_THESE):
            return False
        if gently and self._radio and item.media_class == MediaClass.CHANNEL:
            return is_for_radio(f"{path} {item.title}")  # and not a TV one
        if gently:  # a station plays whatever it likes
            return item.media_class in _MUSIC and not marked_explicit(item.title) and not is_for_radio(path)
        if item.media_class == MediaClass.CHANNEL and player.is_a_screen:
            return is_for_radio(f"{path} {item.title}")
        return item.media_class in _FOR_ANYONE

    def _worth_opening(self, item: Any, wanted: Wanted, gently: bool) -> bool:
        return (
            item.can_expand
            and item.media_class not in _NOT_MUSIC
            and getattr(item, "children_media_class", None) not in _NOT_MUSIC
            and allowed_from_a_room(item.title)
            and not str(item.media_content_id).startswith(_NOT_THESE)
            and not (gently and not self._radio and is_for_radio(item.title))
        )

    def paused_music(self, players: Sequence[Player]) -> tuple[Player, str] | None:
        """What somebody stopped listening to."""
        for player in players:
            state = self._hass.states.get(player.entity_id)
            title = state and state.attributes.get("media_title")
            if title and state.state == "paused" and Can.PLAY in player.can and state.attributes.get("media_content_type") not in _WATCHED:
                return player, str(title)
        return None

    async def carry_on(self, player: Player) -> bool:
        return await self._point(player) and await self._do(player, "media_play")

    async def play(self, player: Player, film: Film) -> bool:
        return await self._point(player) and await super().play(player, film)

    # --- somebody's account, and not a speaker ------------------------------

    def is_an_account(self, player: Player) -> bool:
        """Home Assistant calls what isn't a thing in the house a service."""
        entry = er.async_get(self._hass).async_get(player.entity_id)
        device = dr.async_get(self._hass).async_get(entry.device_id) if entry and entry.device_id else None
        return device is not None and device.entry_type is dr.DeviceEntryType.SERVICE

    def is_ready(self, player: Player) -> bool:
        return not self.is_an_account(player) or self.speaker_for(player) is not None

    def speaker_for(self, player: Player) -> str | None:
        """What this account calls a speaker in its own room. It's one with the name of something
        in that room, or one whose name starts with the room's."""
        state = self._hass.states.get(player.entity_id)
        area = ar.async_get(self._hass).async_get_area(player.area_id) if player.area_id else None
        if area is None or state is None:
            return None
        here = {plain(name) for name in self._names_in(area.id, player.entity_id)}
        room = plain(area.name)
        sources = {name: plain(name) for name in state.attributes.get("source_list") or [] if isinstance(name, str)}
        named = [name for name, said in sources.items() if said in here]
        return next(iter([*named, *(name for name, said in sources.items() if said == room or said.startswith(f"{room} "))]), None)

    def _names_in(self, area_id: str, besides: str) -> list[str]:
        entities, devices = er.async_get(self._hass), dr.async_get(self._hass)
        kept = [d for d in dr.async_entries_for_area(devices, area_id) if d.entry_type is not dr.DeviceEntryType.SERVICE]
        ids = {e.entity_id for e in er.async_entries_for_area(entities, area_id)} | {e.entity_id for d in kept for e in er.async_entries_for_device(entities, d.id)}
        names = [state.name for each in ids if each != besides and each.startswith("media_player.") and (state := self._hass.states.get(each))]
        return [name for name in [*names, *(d.name_by_user or d.name for d in kept)] if name]

    async def _point(self, player: Player) -> bool:
        """Nothing to do for a real speaker. An account that can't see one here stays quiet."""
        if not self.is_an_account(player) or player.area_id is None:  # one with no room goes where it was last
            return True
        speaker = self.speaker_for(player)
        return speaker is not None and await self._do(player, "select_source", source=speaker)

    def with_an_episode(self, where: str | None, rooms: Sequence[str]) -> list[Player]:
        """The TVs here with an episode on, the ones that can skip first. A TV and the
        library playing on it are two players, and often only the library can."""
        players = self._in_scope([p for p in self.players() if not p.is_a_speaker], where, rooms)
        if rooms and not self._named(players, where):
            players = [p for p in players if p.area_id in rooms]
        return sorted((p for p in players if self._has_an_episode(p)), key=lambda p: Can.NEXT_TRACK not in p.can)

    def _has_an_episode(self, player: Player) -> bool:
        state = self._hass.states.get(player.entity_id)
        if state is None or state.state not in ("playing", "paused", "buffering"):
            return False
        return bool(state.attributes.get("media_series_title")) or state.attributes.get("media_content_type") in _EPISODES

    async def next_episode(self, player: Player) -> bool:
        return Can.NEXT_TRACK in player.can and await self._do(player, "media_next_track")


def _to_play(item: Any) -> Film:
    return Film(item.title, item.media_content_id, item.media_content_type)


def _first(wanted: Wanted, items: Sequence[Any], path: str) -> Any | None:
    """Something to put on when nothing was named: a station for the radio, or else the
    first playlist, or whatever is among the favourites."""
    if wanted.kind == RADIO:
        return next((i for i in items if i.media_class == MediaClass.CHANNEL or is_for_radio(f"{path} {i.title}")), None)
    if playlist := next((i for i in items if i.media_class == MediaClass.PLAYLIST), None):
        return playlist
    return next(iter(items), None) if wanted.kind == SOMETHING and how_likely(SOMETHING, path) == 0 else None
