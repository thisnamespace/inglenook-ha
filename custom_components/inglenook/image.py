"""The picture of the week, for anything in Home Assistant that can show a picture.

It changes only when something on it does, and waits half a minute first, so a TV isn't
sent a new one for every item ticked off. It's kept in memory, and saved only if
the home has it sent somewhere (sending.py).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import board, link_shared, picture
from .const import CONF_SCREEN, CONF_SCREEN_SEND, CONF_SCREEN_SEND_TV
from .sending import Sender

_LOGGER = logging.getLogger(__name__)

WAIT = 30
_LOOK_AGAIN = timedelta(minutes=10)  # a calendar doesn't always say that it has changed
_SHOWN = ("days", "has_meals", "chores", "shopping", "pins", "look", "soon")


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([WeekPicture(hass, entry)])


class WeekPicture(ImageEntity):
    _attr_name = "Inglenook week"
    _attr_icon = "mdi:calendar-week"
    _attr_content_type = "image/jpeg"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}-week-picture"
        self._board: dict[str, Any] | None = None
        self._drawn: bytes | None = None
        self._drawing = asyncio.Lock()
        self._sender: Sender | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        kept = self._entry.options.get(CONF_SCREEN, {})
        if actions := kept.get(CONF_SCREEN_SEND):
            self._sender = Sender(self.hass, self._entry.entry_id, actions, kept.get(CONF_SCREEN_SEND_TV), self.async_image)
            await self._sender.async_start()
            self.async_on_remove(lambda: self.hass.async_create_task(self._sender.async_stop()))
        soon = Debouncer(self.hass, _LOGGER, cooldown=WAIT, immediate=False, function=self._look)

        @callback
        def look(*_: Any) -> None:
            soon.async_schedule_call()

        self.async_on_remove(soon.async_shutdown)
        self.async_on_remove(async_dispatcher_connect(self.hass, board.CHANGED, look))
        self.async_on_remove(async_track_state_change_event(self.hass, board.picked(self._entry), look))
        self.async_on_remove(async_track_time_interval(self.hass, look, _LOOK_AGAIN))
        self.async_on_remove(async_track_time_change(self.hass, look, hour=0, minute=0, second=5))
        look()

    async def _look(self) -> None:
        now = await board.async_board(self.hass, self._entry)
        unread = now["unread"] or any(each["items"] is None for each in (*now["chores"], *now["shopping"]))
        now = {key: now[key] for key in _SHOWN}
        now |= {kind: link_shared.as_one(now[kind]) for kind in ("chores", "shopping")}
        for each in (*now["chores"], *now["shopping"]):
            each["items"] = each["items"] or []
        # If something couldn't be read, the last picture is better than one with gaps. Not
        # yesterday's, though
        same_day = self._board and self._board["days"][0]["date"] == now["days"][0]["date"]
        if now == self._board or unread and same_day:
            return
        self._board, self._drawn = now, None
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()
        if self._sender:
            self._sender.changed()

    async def async_image(self) -> bytes | None:
        async with self._drawing:
            if self._drawn is None and (now := self._board):
                up = await board.async_photos(self.hass, now["pins"] or [], 2)
                shown = {**now, "pins": [pin for pin, _ in up]}  # each photo beside its own name
                drawn = await self.hass.async_add_executor_job(picture.draw, shown, [photo for _, photo in up])
                if now is not self._board:  # it changed while it was being drawn
                    return drawn
                self._drawn = drawn
            return self._drawn
