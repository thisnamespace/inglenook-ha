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
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import EventStateChangedData, async_track_time_interval

from . import aloud
from .alerts import LOUD, PLAIN, async_keep_telling, async_tell, phones
from .const import CONF_SAFETY, DOMAIN
from .safety import (
    BURGLAR, CARBON_MONOXIDE, GAS_FOUND, LEAVE_OUT, NOT_WORKING, PHONES, SAY_ALOUD, SMOKE, TELL_FOR, WAKE_FOR, WATER, advice, defaults,
)
from .spaces import childrens_rooms

_LOGGER = logging.getLogger(__name__)

DETECTORS = "inglenook_detectors"
# A heat alarm is what a kitchen has where smoke would set the other kind off
_CLASSES = {"smoke": SMOKE, "heat": SMOKE, "carbon_monoxide": CARBON_MONOXIDE, "gas": GAS_FOUND, "moisture": WATER}
_NAMES = {SMOKE: "smoke alarm", CARBON_MONOXIDE: "carbon monoxide alarm", GAS_FOUND: "gas alarm", WATER: "leak sensor", BURGLAR: "burglar alarm"}
_CALM = 60  # seconds of quiet before it counts as over, since one that comes and goes isn't
_AGAIN, _TIMES = 120, 6  # told again this often, until somebody taps that they've seen it
_SEEN = "INGLENOOK_SEEN_"
SOUNDING = f"{DOMAIN}_detector_sounding"  # sent when that changes, for the family's screens
NO_PHONES, PHONE_GONE = "no_phones", "phone_gone"
_SPOKEN_TIMES, _BETWEEN = 3, 10
_SILENT_FOR = timedelta(hours=1)
_LOW_BATTERY = 10


@callback
def sounding(hass: HomeAssistant) -> list[str]:
    """What every screen should be saying."""
    detectors = hass.data.get(DETECTORS)
    return list(detectors.on_screens.values()) if detectors else []


class Detectors:
    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        self._hass = hass
        self._options = options
        self._settings = {**defaults(hass.config.country), **options.get(CONF_SAFETY, {})}
        self._going: dict[str, asyncio.Task] = {}
        self.on_screens: dict[str, str] = {}
        self._heard: set[str] = set()  # sounded since it was last looked at, however briefly
        self._seen: set[str] = set()
        self._telling: set[asyncio.Task] = set()
        self._told_about: set[str] = set()  # detectors that aren't working
        self._stops: list[Any] = []

    @callback
    def async_start(self) -> None:
        """At once, without waiting for the rest of Home Assistant."""
        self._stops = [
            self._hass.bus.async_listen("state_changed", self._changed),
            self._hass.bus.async_listen("mobile_app_notification_action", self._somebody_has_seen),
            async_track_time_interval(self._hass, self._check_them, _SILENT_FOR / 4),
        ]
        self.async_look_round(phones_too=False)

    @callback
    def async_look_round(self, *, phones_too: bool = True) -> None:
        """Anything already going off counts."""
        for state in self._hass.states.async_all(("binary_sensor", "alarm_control_panel")):
            self._look(state)
        if phones_too:
            self._check_the_phones()

    async def async_stop(self) -> None:
        for stop in self._stops:
            stop()
        self._stops = []
        tasks = [*self._going.values(), *self._telling]
        self._going.clear()
        self.on_screens.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    @callback
    def _somebody_has_seen(self, event: Event) -> None:
        action = str(event.data.get("action", ""))
        if action.startswith(_SEEN):
            self._seen.add(action.removeprefix(_SEEN))

    @callback
    def _check_the_phones(self) -> None:
        """Alerts with nobody to go to, or to a phone that has gone, should say so before
        they're needed."""
        chosen, there = self._settings[PHONES], phones(self._hass)
        watched = any(self._kind(state) for state in self._hass.states.async_all(("binary_sensor", "alarm_control_panel")))
        gone = [phone for phone in chosen if not self._hass.services.has_service("notify", phone)]
        for issue, wrong, names in (
            (NO_PHONES, not chosen and (watched or bool(there)), None),
            (PHONE_GONE, bool(gone), {"names": ", ".join(gone)}),
        ):
            if wrong:
                ir.async_create_issue(
                    self._hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                    translation_key=issue, translation_placeholders=names,
                )
            else:
                ir.async_delete_issue(self._hass, DOMAIN, issue)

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
        if state.state != ("triggered" if kind == BURGLAR else STATE_ON):
            return
        if state.entity_id in self._going:
            self._heard.add(state.entity_id)
            return
        if kind not in (*self._settings[WAKE_FOR], *self._settings[TELL_FOR]):
            return
        key = state.entity_id
        self._going[key] = self._hass.async_create_background_task(
            self._see_to(key, kind, self._name(state, kind) + self._where(key)), "inglenook detector"
        )

    def _is_sounding(self, key: str, kind: str) -> bool:
        """One that has gone silent hasn't said it's over."""
        state = self._hass.states.get(key)
        over = ("off",) if kind != BURGLAR else ("disarmed", "armed_home", "armed_away", "armed_night", "armed_vacation", "armed_custom_bypass")
        return state is not None and state.state not in over

    async def _see_to(self, key: str, kind: str, name: str) -> None:
        """From the first sound until it has been quiet for a minute. There's no time after
        one when another is ignored: a fire that starts again is a fire."""
        what, loud = f"The {name}", kind in self._settings[WAKE_FOR]
        title = f"{name.split(' in ')[0].split(',')[0].capitalize()} going off" if kind != WATER else "Water leak"
        going = "is going off" if kind != WATER else "has found water"
        act = " Go home or call home now." if loud else ""
        if not self._settings[PHONES]:
            _LOGGER.warning("A detector is going off, and no phone has been chosen to tell")
        self._seen.discard(key)
        self._tell_everyone(title, f"{what} {going}.{act}", loud, key)
        if kind != BURGLAR:  # that would only tell the burglar
            self.on_screens[key] = f"{what} {going}. {advice(kind, self._settings) or ''}".strip()
            async_dispatcher_send(self._hass, SOUNDING)
        self._in_the_background(self._say(key, kind, what))
        waited, quiet, told = 0, 0, 1
        while quiet < _CALM:
            await asyncio.sleep(1)
            waited += 1
            quiet = 0 if self._is_sounding(key, kind) or key in self._heard else quiet + 1
            self._heard.discard(key)
            if loud and not quiet and waited % _AGAIN == 0 and told < _TIMES and key not in self._seen:
                told += 1
                self._tell_everyone(title, f"{what} is still going off.{act}", loud, key)
        if self.on_screens.pop(key, None):
            async_dispatcher_send(self._hass, SOUNDING)
        self._tell_everyone("It has stopped", f"{what} has stopped.", False, key)
        self._going.pop(key, None)
        # In case it began again between the last look and now
        if (state := self._hass.states.get(key)) is not None:
            self._look(state)

    @callback
    def _tell_everyone(self, title: str, message: str, loud: bool, key: str) -> None:
        """Every phone on its own, so one that can't be reached doesn't hold up another."""
        how = {**LOUD, "actions": [{"action": f"{_SEEN}{key}", "title": "I've seen it"}]} if loud else PLAIN
        for phone in self._settings[PHONES]:
            self._in_the_background(self._tell(phone, title, message, how))

    async def _tell(self, phone: str, title: str, message: str, how: Mapping[str, Any]) -> None:
        if not await async_keep_telling(self._hass, phone, title, message, how):
            _LOGGER.error("An alert about a detector couldn't be sent to a phone")

    @callback
    def _in_the_background(self, work: Any) -> None:
        task = self._hass.async_create_background_task(work, "inglenook alert")
        self._telling.add(task)
        task.add_done_callback(self._telling.discard)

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
                        sound=aloud.ALARM_SOUND, at_least=aloud.LIFE_AND_LIMB,
                    )
                    for speaker in aloud.speakers(self._hass)
                    if aloud.is_there(self._hass, speaker)
                )
            )

    def _name(self, state: State, kind: str) -> str:
        return "heat alarm" if state.attributes.get("device_class") == "heat" else _NAMES[kind]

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
        self._check_the_phones()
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
                what = f"The {self._name(state, self._kind(state))}{self._where(state.entity_id)}"
                self._tell_everyone("A detector needs a look", f"{what} {wrong}.", NOT_WORKING in self._settings[WAKE_FOR], "")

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
