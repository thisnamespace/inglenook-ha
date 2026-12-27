"""The Inglenook conversation entity.

Order of work for each request:
  1-3. Home Assistant's local matching, but only for intents a room is allowed
       (the place rule, as an intent filter). A forbidden intent is filtered
       out and so is never carried out here. Lights and timers stop here with
       no AI, and work with the internet down.
  4.   If nothing was recognised, a general question may go to a model (the
       small one first, then the larger). That path is the next commit; until
       then the entity says plainly that it can't answer yet, and calls nothing.

A request that was recognised but not allowed gets one fixed answer and no model
call. Every request this entity sees comes from a room-class satellite; the
private, per-person half lives in the app, not here.
"""
from __future__ import annotations

import logging

from homeassistant.components import conversation
from homeassistant.components.conversation import (
    ConversationEntity,
    ConversationEntityFeature,
    ConversationInput,
    ConversationResult,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN
from .place_rule import Config, Place, ROOM_REFUSAL
from .routing import RoomGuard, decide_after_local

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Inglenook conversation entity from a config entry."""
    async_add_entities([InglenookConversationEntity(entry)])


class InglenookConversationEntity(ConversationEntity):
    """A conversation agent that enforces the place rule in code."""

    _attr_name = "Inglenook"
    _attr_supported_features = ConversationEntityFeature.CONTROL

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = entry.entry_id

    @property
    def supported_languages(self) -> str:
        return "*"

    def _config(self) -> Config:
        """Build the place-rule Config from the entry. Heating stays off voice
        until both band ends are set on the machine."""
        opts = {**self._entry.data, **self._entry.options}
        low = opts.get(CONF_CLIMATE_MIN)
        high = opts.get(CONF_CLIMATE_MAX)
        band = (float(low), float(high)) if low is not None and high is not None else None
        return Config(climate_band=band)

    def _resolve_domain(self, name: str) -> str | None:
        """Resolve a named entity ("the kitchen lamp") to its domain, so the
        guard can judge it. A miss returns None, and the guard then denies
        anything that needs a known domain (safe)."""
        target = name.strip().casefold()
        for state in self.hass.states.async_all():
            friendly = state.attributes.get("friendly_name")
            if friendly and str(friendly).casefold() == target:
                return state.domain
        return None

    async def _async_handle_message(
        self,
        user_input: ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> ConversationResult:
        config = self._config()
        guard = RoomGuard(
            place=Place.ROOM,
            config=config,
            resolve_domain=self._resolve_domain,
        )

        response = await conversation.async_handle_intents(
            self.hass, user_input, chat_log, intent_filter=guard
        )
        if response is not None:
            return ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        decision = decide_after_local(False, guard)
        if decision == "refuse":
            return self._speak(user_input, ROOM_REFUSAL)

        # decision == "escalate": a general question.
        # TODO(next commit): route to MODEL_SMALL, then MODEL_LARGE when needed,
        # tools limited to Home Assistant's Assist set, with the monthly and
        # daily spend caps and an offline fallback. Until then, call nothing.
        _LOGGER.debug("Escalation path not implemented yet; declining to guess")
        return self._speak(user_input, "I can't answer that one yet.")

    def _speak(self, user_input: ConversationInput, text: str) -> ConversationResult:
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(text)
        return ConversationResult(
            response=response, conversation_id=user_input.conversation_id
        )
