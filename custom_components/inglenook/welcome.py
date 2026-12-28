"""Says hello in the hallway to somebody who has just come home.

Two things have to agree: a person's phone has come home after being away, and the hallway's
own sensor has seen somebody. Neither on its own is enough, so a visitor isn't greeted by
name, and nor is an empty hall. It doesn't matter which comes first, since a phone can take
a minute to notice.

It never says who else is in or out. It isn't said during the home's quiet times, because
nobody has asked it to speak.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import EventStateChangedData, async_track_state_change_event
from homeassistant.util import dt as dt_util

from . import aloud, family
from .const import CONF_ALOUD, CONF_CONTROLS, CONF_SCREEN, CONF_SCREEN_MEALS, CONF_WELCOME
from .controls import DAY
from .household import async_events
from .spaces import within_reach

WELCOME = "inglenook_welcome"
_AWAY_FOR = timedelta(minutes=10)  # less than this is a phone losing its place
_SOON_AFTER = timedelta(minutes=15)  # from the phone being home to walking in
_JUST_BEFORE = timedelta(minutes=3)  # or from walking in to the phone noticing
_NOT_AGAIN_FOR = timedelta(hours=1)
_NOT_A_PLACE = ("home", "unknown", "unavailable")


class Welcome:
    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        self._hass, self._options = hass, options
        self._sensors = options.get(CONF_ALOUD, {}).get(CONF_WELCOME, [])
        self._arrived: dict[str, datetime] = {}
        self._left: dict[str, datetime] = {}  # since when, whatever places they've been to
        self._greeted: dict[str, datetime] = {}
        self._seen: tuple[datetime, str] | None = None
        self._stops: list[Any] = []

    @callback
    def async_start(self) -> None:
        if not self._sensors:
            return
        self._stops = [
            async_track_state_change_event(self._hass, self._sensors, self._somebody),
            self._hass.bus.async_listen("state_changed", self._moved),
        ]

    @callback
    def async_stop(self) -> None:
        for stop in self._stops:
            stop()
        self._stops = []

    @callback
    def _moved(self, event: Event[EventStateChangedData]) -> None:
        if not event.data["entity_id"].startswith("person."):
            return
        before, after, now = event.data["old_state"], event.data["new_state"], dt_util.utcnow()
        who = event.data["entity_id"]
        if after is None or after.state != "home":
            self._arrived.pop(who, None)
            if before is not None and before.state == "home":
                self._left[who] = now
            return
        left = self._left.pop(who, before.last_changed if before else now)
        if before is None or before.state in _NOT_A_PLACE or now - left < _AWAY_FOR:
            return
        if now - self._greeted.get(after.entity_id, now - _NOT_AGAIN_FOR) < _NOT_AGAIN_FOR:
            return
        self._arrived[after.entity_id] = now
        if self._seen and now - self._seen[0] <= _JUST_BEFORE:
            self._greet(self._seen[1])

    @callback
    def _somebody(self, event: Event[EventStateChangedData]) -> None:
        before, after = event.data["old_state"], event.data["new_state"]
        # A sensor that has only come back on isn't somebody
        if after is None or after.state != "on" or before is None or before.state != "off":
            return
        self._seen = (dt_util.utcnow(), after.entity_id)
        self._greet(after.entity_id)

    @callback
    def _greet(self, sensor: str) -> None:
        now = dt_util.utcnow()
        self._arrived = {who: when for who, when in self._arrived.items() if now - when <= _SOON_AFTER}
        home = list(self._arrived)
        if not home or aloud.quiet_times(self._options).now(dt_util.now().time()):
            return
        if any(s.state in ("pending", "triggered") for s in self._hass.states.async_all("alarm_control_panel")):
            return  # they have a code to type
        rooms = within_reach(self._area_of(sensor), self._options)
        speaker = next((s for s in aloud.speakers(self._hass, rooms) if aloud.is_free(self._hass, s)), None) if rooms else None
        if speaker is None:
            return  # somebody's talking to it, so the next step in the hall will do
        self._arrived.clear()
        self._greeted |= dict.fromkeys(home, now)
        names = [state.name.split()[0] for who in home if (state := self._hass.states.get(who)) and state.name]
        self._hass.async_create_background_task(self._say_hello(speaker, names), "inglenook welcome")

    async def _say_hello(self, speaker: aloud.Speaker, names: list[str]) -> None:
        now = dt_util.now()
        part = "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
        who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        words = f"Good {part}, {who}. Welcome home."
        menus = self._options.get(CONF_SCREEN, {}).get(CONF_SCREEN_MEALS, [])
        if menus and DAY in self._options.get(CONF_CONTROLS, ()) and 15 <= now.hour < 20:
            meals = await async_events(self._hass, menus, now.date(), now.date())
            if dinner := family.tonight([meal for _, meal in meals or []]):
                words = f"{words} {dinner}"
        await aloud.async_say(self._hass, speaker, words)

    def _area_of(self, entity_id: str) -> str | None:
        entry = er.async_get(self._hass).async_get(entity_id)
        device = entry and entry.device_id and dr.async_get(self._hass).async_get(entry.device_id)
        return entry and entry.area_id or (device.area_id if device else None)
