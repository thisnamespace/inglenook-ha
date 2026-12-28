"""Smoke, carbon monoxide, gas, leaks and the burglar alarm, told to phones at once.

Plain code from the detector to the phone. No model is asked, no wake word is needed, and
it works whether or not anything else in Inglenook does.

It goes by what each detector tells Home Assistant it is, so there's nothing to set up for
each one and none is named here. Smoke, carbon monoxide and gas are also said on every
speaker, the children's rooms included, whatever the hour. A leak or the burglar alarm
isn't: that would only wake the children, or tell a burglar.

This is an extra pair of ears. The alarm on the ceiling comes first, and an alert needs
Home Assistant, the internet and the phone all to be working.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.event import EventStateChangedData, async_track_time_interval

from . import aloud
from .alerts import LOUD, PLAIN, async_tell
from .const import CONF_SAFETY
from .safety import (
    BURGLAR, CARBON_MONOXIDE, GAS_FOUND, LEAVE_OUT, NOT_WORKING, PHONES, SAY_ALOUD, SMOKE, TELL_FOR, WAKE_FOR, WATER, advice, defaults,
)
from .spaces import childrens_rooms

_LOGGER = logging.getLogger(__name__)

DETECTORS = "inglenook_detectors"
_CLASSES = {"smoke": SMOKE, "carbon_monoxide": CARBON_MONOXIDE, "gas": GAS_FOUND, "moisture": WATER}
_NAMES = {SMOKE: "smoke alarm", CARBON_MONOXIDE: "carbon monoxide alarm", GAS_FOUND: "gas alarm", WATER: "leak sensor", BURGLAR: "burglar alarm"}
_SETTLED = timedelta(minutes=5)  # off for this long before it can alert again
_REMIND = 10 * 60  # still going after this, so say so once more
_TRIES, _TRY_AGAIN = 6, 20
_SPOKEN_TIMES, _BETWEEN = 3, 10
_SILENT_FOR = timedelta(hours=1)
_LOW_BATTERY = 10


class Detectors:
    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        self._hass = hass
        self._options = options
        self._settings = {**defaults(hass.config.country), **options.get(CONF_SAFETY, {})}
        self._going: dict[str, asyncio.Task] = {}
        self._ended: dict[str, datetime] = {}
        self._told_about: set[str] = set()  # detectors that aren't working
        self._stops: list[Any] = []

    @callback
    def async_start(self) -> None:
        """Once Home Assistant is up. Anything already going off counts."""
        self._stops = [
            self._hass.bus.async_listen("state_changed", self._changed),
            async_track_time_interval(self._hass, self._check_them, _SILENT_FOR / 4),
        ]
        for state in self._hass.states.async_all(("binary_sensor", "alarm_control_panel")):
            self._look(state)

    async def async_stop(self) -> None:
        for stop in self._stops:
            stop()
        self._stops = []
        tasks = list(self._going.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _kind(self, state: State) -> str | None:
        if state.entity_id in self._settings[LEAVE_OUT]:
            return None
        if state.domain == "alarm_control_panel":
            return BURGLAR
        if state.domain != "binary_sensor" or "entity_id" in state.attributes:
            return None  # a group only repeats its members
        return _CLASSES.get(state.attributes.get("device_class"))

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        if (state := event.data["new_state"]) is not None:
            self._look(state)

    @callback
    def _look(self, state: State) -> None:
        if (kind := self._kind(state)) is None:
            return
        sounding = state.state == ("triggered" if kind == BURGLAR else STATE_ON)
        key = state.entity_id
        if sounding and key not in self._going:
            if (ended := self._ended.get(key)) and state.last_updated - ended < _SETTLED:
                return  # it's coming and going, and they know
            if kind not in (*self._settings[WAKE_FOR], *self._settings[TELL_FOR]):
                return
            task = self._hass.async_create_background_task(self._see_to(key, kind, self._where(key)), "inglenook alert")
            self._going[key] = task
            task.add_done_callback(lambda _: self._going.pop(key, None))

    def _is_sounding(self, key: str, kind: str) -> bool:
        """One that has gone silent hasn't said it's over."""
        state = self._hass.states.get(key)
        over = ("off",) if kind != BURGLAR else ("disarmed", "armed_home", "armed_away", "armed_night", "armed_vacation", "armed_custom_bypass")
        return state is not None and state.state not in over

    async def _see_to(self, key: str, kind: str, where: str) -> None:
        """From the first sound until it stops."""
        what = f"The {_NAMES[kind]}{where}"
        loud = kind in self._settings[WAKE_FOR]
        title = f"{_NAMES[kind].capitalize()} going off" if kind != WATER else "Water leak"
        going = "is going off" if kind != WATER else "has found water"
        act = "Go home or call home now." if loud else ""
        tell = [self._tell(phone, title, f"{what} {going}. {act}".strip(), loud) for phone in self._settings[PHONES]]
        if not self._settings[PHONES]:
            _LOGGER.warning("A detector is going off, and no phone has been chosen to tell")
        try:
            await asyncio.gather(*tell, self._say(key, kind, what))
            waited = 0.0
            while self._is_sounding(key, kind):
                await asyncio.sleep(1)
                waited += 1
                if loud and waited == _REMIND:
                    await asyncio.gather(
                        *(self._tell(phone, title, f"{what} is still going off. {act}", loud) for phone in self._settings[PHONES])
                    )
        finally:
            if (state := self._hass.states.get(key)) is not None:
                self._ended[key] = state.last_updated
        await asyncio.gather(
            *(self._tell(phone, "It has stopped", f"{what} has stopped.", False) for phone in self._settings[PHONES])
        )

    async def _tell(self, phone: str, title: str, message: str, loud: bool) -> bool:
        """Keeps trying, since the internet may be back in a minute."""
        for attempt in range(_TRIES):
            if attempt:
                await asyncio.sleep(_TRY_AGAIN)
            if await async_tell(self._hass, phone, title, message, LOUD if loud else PLAIN):
                return True
        _LOGGER.error("A phone couldn't be told about a detector")
        return False

    async def _say(self, key: str, kind: str, what: str) -> None:
        """Everywhere, whatever the hour, with a child's words in a child's room."""
        if not self._settings[SAY_ALOUD] or advice(kind, self._settings) is None:
            return
        young = childrens_rooms(self._options)
        for attempt in range(_SPOKEN_TIMES):
            if attempt:
                await asyncio.sleep(_BETWEEN)
            if not self._is_sounding(key, kind):
                return
            await asyncio.gather(
                *(
                    aloud.async_say(
                        self._hass, speaker,
                        f"{what} is going off. {advice(kind, self._settings, child=speaker.area_id in young)}",
                        sound=aloud.ALARM_SOUND,
                    )
                    for speaker in aloud.speakers(self._hass)
                    if aloud.is_there(self._hass, speaker)
                )
            )

    def _where(self, key: str) -> str:
        """" in the Kitchen", or what it's called if it has no room."""
        entry = er.async_get(self._hass).async_get(key)
        device = entry and entry.device_id and dr.async_get(self._hass).async_get(entry.device_id)
        area_id = entry and entry.area_id or (device.area_id if device else None)
        area = area_id and ar.async_get(self._hass).async_get_area(area_id)
        if area:
            return f" in {area.name}" if "\u2019s " in area.name or "'s " in area.name else f" in the {area.name}"
        state = self._hass.states.get(key)
        return f", {state.name}," if state and not key.startswith("alarm_control_panel") else ""

    @callback
    def _check_them(self, now: datetime) -> None:
        """A smoke alarm that has gone silent, or is low on battery, is worth knowing about
        before it's needed. Said once, until it's working again."""
        if NOT_WORKING not in (*self._settings[WAKE_FOR], *self._settings[TELL_FOR]):
            return
        for state in self._hass.states.async_all("binary_sensor"):
            if self._kind(state) is None:
                continue
            silent = state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN) and now - state.last_changed >= _SILENT_FOR
            wrong = "hasn't been heard from for a while" if silent else "is low on battery" if self._battery_low(state) else ""
            if not wrong:
                self._told_about.discard(state.entity_id)
            elif state.entity_id not in self._told_about:
                self._told_about.add(state.entity_id)
                what = f"The {_NAMES[self._kind(state)]}{self._where(state.entity_id)}"
                for phone in self._settings[PHONES]:
                    self._hass.async_create_background_task(
                        self._tell(phone, "A detector needs a look", f"{what} {wrong}.", NOT_WORKING in self._settings[WAKE_FOR]),
                        "inglenook detector check",
                    )

    def _battery_low(self, state: State) -> bool:
        registry = er.async_get(self._hass)
        entry = registry.async_get(state.entity_id)
        if entry is None or entry.device_id is None:
            return False
        for other in er.async_entries_for_device(registry, entry.device_id):
            now = self._hass.states.get(other.entity_id)
            if now is None or now.attributes.get("device_class") != "battery":
                continue
            if other.domain == "binary_sensor" and now.state == STATE_ON:
                return True
            try:
                if other.domain == "sensor" and float(now.state) <= _LOW_BATTERY:
                    return True
            except ValueError:
                continue
        return False

    async def async_test(self) -> dict[str, bool]:
        """A real loud alert, so the owner can find out if each phone will make a noise."""
        words = "This is only a test. If your phone made a noise on silent, it's working."
        phones = list(self._settings[PHONES])
        done = await asyncio.gather(*(async_tell(self._hass, phone, "Test alert", words, LOUD) for phone in phones))
        return dict(zip(phones, done, strict=True))
