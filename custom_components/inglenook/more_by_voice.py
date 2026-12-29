"""Blinds, fans, music by name and the next episode: what the conversation entity does when
it's asked. conversation.py says when each is tried, and every rule is somewhere pure.

None of it needs an AI, and Inglenook calls nothing on the internet for any of it.
"""
from __future__ import annotations

from dataclasses import replace

from homeassistant.components.conversation import ConversationInput, ConversationResult
from homeassistant.components.conversation.agent_manager import get_agent_manager

from . import covers, moving
from .place_rule import ROOM_REFUSAL
from .routing import RoomGuard
from .voice_words import NOT_FROM_HERE

_PARTWAY = {"HassSetPosition": (moving.SET_POSITION, covers.ALL_THE_WAY), "HassFanSetSpeed": (moving.SET_SPEED, covers.ONE_SPEED)}
_CHANGED = {covers.STOP: covers.STOPPED, covers.FASTER: covers.IS_FASTER, covers.SLOWER: covers.IS_SLOWER}


class MoreByVoice:
    """Mixed in to the conversation entity, which has everything used here."""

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
