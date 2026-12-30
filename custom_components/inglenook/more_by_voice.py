"""Blinds, fans, music by name and the next episode: what the conversation entity does when
it's asked. conversation.py says when each is tried, and every rule is somewhere pure.

None of it needs an AI, and Inglenook calls nothing on the internet for any of it.
"""
from __future__ import annotations

from dataclasses import replace

from homeassistant.components.conversation import ConversationInput, ConversationResult
from homeassistant.components.conversation.agent_manager import get_agent_manager
from homeassistant.helpers import area_registry as ar

from . import covers, manner, moving, music_words, watch
from .const import CONF_CHILD_MUSIC, CONF_CHILD_RADIO, CONF_CHILDREN
from .finding import App
from .music import MusicFinder
from .place_rule import ROOM_REFUSAL
from .routing import RoomGuard, asks_for_forbidden
from .spaces import childrens_rooms
from .voice_words import NOT_FROM_HERE

_PARTWAY = {"HassSetPosition": (moving.SET_POSITION, covers.ALL_THE_WAY), "HassFanSetSpeed": (moving.SET_SPEED, covers.ONE_SPEED)}
_CHANGED = {covers.STOP: covers.STOPPED, covers.FASTER: covers.IS_FASTER, covers.SLOWER: covers.IS_SLOWER}


class MoreByVoice:
    """Mixed in to the conversation entity, which has everything used here."""

    _music_finder: MusicFinder | None = None

    async def _blinds_or_fan(self, user_input: ConversationInput) -> ConversationResult | None:
        """Stop the blinds, or make the fan faster. And say so if they can't go partway,
        which Home Assistant would only call an error."""
        if asked := covers.asked_to_change(user_input.text):
            do, about = asked
            if not self._ticked("blinds" if do == covers.STOP else "fans"):
                return self._speak(user_input, ROOM_REFUSAL)
            guard = self._room_guard(user_input)
            _, found = await self._meant(replace(user_input, text=about), guard)
            if not found:
                if guard.denied_recognised_intent and not guard.nothing_there:
                    return self._speak(user_input, ROOM_REFUSAL)
                if do != covers.STOP:
                    return self._speak(user_input, NOT_FROM_HERE)
                nowhere = self._area_id(user_input) is None and covers.names_no_room(about)
                return self._speak(user_input, covers.WHICH_ROOM if nowhere else covers.NO_BLINDS)
            done = await moving.async_change(self.hass, do, found)
            cannot = covers.CANNOT_STOP if do == covers.STOP else covers.ONE_SPEED
            return self._speak(user_input, _CHANGED[do] if done else cannot if done is None else covers.DID_NOT_WORK)
        text = covers.reworded(user_input.text) or user_input.text
        if "percent" in text or "%" in text or " to " in text:
            result, found = await self._meant(replace(user_input, text=text), self._room_guard(user_input))
            feature, cannot = _PARTWAY.get(result.intent.name if result else "", (0, ""))
            if feature and found and not moving.async_can(self.hass, found, feature):
                return self._speak(user_input, cannot)
        return None

    def _room_guard(self, user_input: ConversationInput) -> RoomGuard:
        return self._guard(self._config(child=bool(self._listener(user_input))))

    async def _meant(self, user_input: ConversationInput, guard: RoomGuard) -> tuple[object | None, set[str]]:
        """What Home Assistant and the guard, between them, make of a sentence, and the
        things it's about. Nothing is carried out."""
        agent = get_agent_manager(self.hass).default_agent
        for result in await agent.async_recognize_intents(user_input, strict_intents_only=True):
            if not guard(result):
                return result, moving.async_meant(self.hass, result, self._area_id(user_input))
        return None, set()

    # --- music --------------------------------------------------------------

    @property
    def _music(self) -> MusicFinder:
        if self._music_finder is None:
            self._music_finder = MusicFinder(self.hass)
        return self._music_finder

    def _rooms_and_players(self) -> set[str]:
        """Every room, so that "in the study" is a place even with nothing in it to play on."""
        return {*self._music.places(), *(area.name for area in ar.async_get(self.hass).async_list_areas())}

    async def _play_music(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Play Paper Boats by The Larks", "my cooking playlist", "put the radio on"."""
        wanted = music_words.asked_for(user_input.text, self._rooms_and_players())
        if wanted is None or asks_for_forbidden(user_input.text):
            return None
        if wanted.kind in (music_words.RADIO, music_words.SOMETHING) and self._has_its_own_name(user_input.text):
            return None  # "turn on the radio", when that's what a speaker is called
        child = bool(self._listener(user_input))
        allowed = self._entry.options.get(CONF_CHILDREN, {}).get(CONF_CHILD_MUSIC) if child else True
        if not self._ticked("play_by_name") or not allowed:
            return self._speak(user_input, ROOM_REFUSAL)
        return await self._find_and_play(user_input, wanted, child)

    def _has_its_own_name(self, text: str) -> bool:
        said = f" {watch.plain(text)} "
        return any(f" {name} " in said for state in self.hass.states.async_all() if (name := watch.plain(state.name)) in ("radio", "the radio", "music", "the music"))

    def _about_whats_on(self, text: str) -> str | None:
        return None if self._has_its_own_name(text) else music_words.reworded(text)

    async def _find_and_play(self, user_input: ConversationInput, wanted: music_words.Wanted, child: bool) -> ConversationResult:
        reach = self._reach(user_input)
        players = self._music.for_music(wanted.where, reach, tv=wanted.where in watch._ANY_TV)
        if not players:
            return self._speak(user_input, music_words.NO_SPEAKER if wanted.where or reach else music_words.WHERE)
        children = childrens_rooms(self._entry.options)
        gently = child or any(player.area_id in children for player in players)
        radio = not gently or bool(self._entry.options.get(CONF_CHILDREN, {}).get(CONF_CHILD_RADIO))
        if wanted.kind == music_words.RADIO and not radio:
            return self._speak(user_input, manner.ASK_A_GROWN_UP if child else music_words.NOT_IN_A_CHILDS_ROOM)
        # Each account that could play here, and not one that would start in another room
        if not (ready := [each for each in players if self._music.is_ready(each) or not gently and each.area_id is None]):
            return self._speak(user_input, music_words.NO_SPEAKER_FOR_IT)
        players = ready
        if wanted.kind == music_words.SOMETHING and (paused := self._music.paused_music(players)):
            player, title = paused
            if not (gently and music_words.marked_explicit(title)) and await self._music.carry_on(player):
                return self._speak(user_input, music_words.carrying_on(title, child=child))
        found = await self._music.find(players, wanted, gently=gently, radio=radio)
        if found is None:
            return self._speak(user_input, manner.COULD_NOT if child and wanted.what else music_words.cannot_find(wanted))
        player, thing = found
        title = thing.name if isinstance(thing, App) else thing.title
        if not await (self._music.open if isinstance(thing, App) else self._music.play)(player, thing):
            return self._speak(user_input, music_words.did_not_play(title, child=child))
        elsewhere = player.area if player.area_id not in reach[:1] else None
        return self._speak(user_input, music_words.playing(title, elsewhere, child=child))

    async def _next_episode(self, user_input: ConversationInput) -> ConversationResult | None:
        """"Play the next one", if there's an episode on. If there isn't, that may be music."""
        asked = music_words.next_wanted(user_input.text, self._rooms_and_players())
        if asked is None:
            return None
        which, where = asked
        if not self._ticked("music"):
            return self._speak(user_input, ROOM_REFUSAL)
        players = self._music.with_an_episode(where, self._reach(user_input))
        if not players:
            if which == music_words.EPISODE or where:
                return self._speak(user_input, music_words.NO_EPISODE)
            return None
        if await self._music.next_episode(players[0]):
            return self._speak(user_input, music_words.NEXT_EPISODE)
        name = self._music.spoken_name(players[0])
        return self._speak(user_input, music_words.cannot_skip(name, child=bool(self._listener(user_input))))
