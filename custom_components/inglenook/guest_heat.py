"""The heating, warmer for a while, for a guest who's cold.

A guest may turn a thermostat the owner picked up or down, inside the home's own limits, and
nobody has to say yes to it. After a set time it goes back by itself.

- What it was is written down before anything is changed, so it goes back after Home
  Assistant restarts too, however long that took.
- If somebody else changes it meanwhile, theirs wins and it's left alone. That's told by the
  thermostat no longer being where the guest put it, and by hearing anyone else ask for it.
- One that's off stays off. Somebody chose that.
- It goes on working if guests are switched off, or the guest has gone home.

It can't change a schedule. Nothing here can.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.climate import DOMAIN as CLIMATE, ClimateEntityFeature as Can
from homeassistant.const import ATTR_ENTITY_ID, ENTITY_MATCH_ALL, EVENT_CALL_SERVICE, UnitOfTemperature
from homeassistant.core import Context, Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids
from homeassistant.util import dt as dt_util

from . import guest_rules as rules
from .const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN, CONF_GUEST_MINUTES, CONF_GUEST_THERMOSTATS, CONF_GUESTS, DOMAIN
from .place_rule import valid_band

_LOGGER = logging.getLogger(__name__)

HEAT = f"{DOMAIN}_guest_heat"
_ANSWER_WITHIN = 15
_TRY_AGAIN = 60  # seconds
_NOT_THERE = ("unavailable", "unknown")
_SETS_IT = ("set_temperature", "set_hvac_mode", "set_preset_mode", "turn_on", "turn_off", "toggle")


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.guest_heat", private=True)


def _step(state: State) -> float:
    step = state.attributes.get("target_temp_step")
    return float(step) if type(step) in (int, float) and step > 0 else 0.5


def _set_to(state: State | None) -> float | None:
    """What it's set to, if it's there and has the one temperature."""
    if state is None or state.state in _NOT_THERE:
        return None
    found = state.attributes.get("temperature")
    return float(found) if type(found) in (int, float) else None


class Heat:
    """What guests have set, and what each thermostat was before."""

    def __init__(self, hass: HomeAssistant, entry_id: str, options: Mapping[str, Any]) -> None:
        self._hass, self._options = hass, options
        self._store = _store(hass, entry_id)
        self._kept: dict[str, dict[str, Any]] = {}
        self._timers: dict[str, Callable[[], None]] = {}
        self._stops: list[Callable[[], None]] = []
        self._watching: Callable[[], None] | None = None
        self._mine: dict[str, str] = {}  # what's being changed from here now, and in whose name
        self._busy = asyncio.Lock()

    async def async_load(self) -> None:
        self._kept = await self._store.async_load() or {}
        self._stops.append(self._hass.bus.async_listen(EVENT_CALL_SERVICE, self._somebody_asked))
        self._watch()

    @callback
    def async_start(self) -> None:
        """Once Home Assistant is up. Some of what's due may have been for hours."""
        for entity_id in list(self._kept):
            self._look(entity_id)

    @callback
    def async_stop(self) -> None:
        for stop in [*self._stops, *self._timers.values(), *([self._watching] if self._watching else [])]:
            stop()
        self._stops, self._timers, self._watching = [], {}, None

    # --- what may be set ------------------------------------------------------

    def _limits(self, state: State | None) -> tuple[float, float] | None:
        """None for one a guest may not touch now."""
        settings = self._options.get(CONF_GUESTS, {})
        if (
            state is None
            or state.entity_id not in settings.get(CONF_GUEST_THERMOSTATS, [])
            or not state.entity_id.startswith(f"{CLIMATE}.")
            or _set_to(state) is None
            or not Can.TARGET_TEMPERATURE & state.attributes.get("supported_features", 0)
            or self._hass.config.units.temperature_unit != UnitOfTemperature.CELSIUS  # the limits are
        ):
            return None
        band = valid_band(self._options.get(CONF_CLIMATE_MIN), self._options.get(CONF_CLIMATE_MAX))
        return rules.limits(band, state.attributes.get("min_temp"), state.attributes.get("max_temp"))

    def every(self) -> list[dict[str, Any]]:
        """The thermostats for a guest's page."""
        out = []
        for entity_id in self._options.get(CONF_GUESTS, {}).get(CONF_GUEST_THERMOSTATS, []):
            state = self._hass.states.get(entity_id)
            if (within := self._limits(state)) is None or state is None:
                continue
            kept, now = self._kept.get(entity_id), state.attributes.get("current_temperature")
            step = _step(state)
            out.append(
                {
                    "id": entity_id,
                    "name": state.name,
                    "on": state.state in rules.HEATS,
                    "now": round(float(now), 1) if type(now) in (int, float) else None,
                    "to": _set_to(state),
                    "low": rules.on_a_step(within[0], within, step),
                    "high": rules.on_a_step(within[1], within, step),
                    "step": max(step, 0.5),  # some can do tenths, and that's a lot of pressing
                    "until": kept and kept["until"],
                    "before": kept and kept["before"]["temperature"],
                }
            )
        return out

    # --- changing it ----------------------------------------------------------

    async def warmer(self, entity_id: str) -> bool:
        state = self._hass.states.get(entity_id)
        if (within := self._limits(state)) is None or state is None:
            return False
        return await self.set(entity_id, rules.warmer(_set_to(state) or within[0], within, _step(state)))

    async def set(self, entity_id: str, to: float) -> bool:
        """For now. False if it's outside the limits, or it isn't one a guest may touch."""
        async with self._busy:
            state = self._hass.states.get(entity_id)
            within = self._limits(state)
            if within is None or state is None or state.state not in rules.HEATS or not within[0] - 0.01 <= to <= within[1] + 0.01:
                return False
            was = _set_to(state)
            to = rules.on_a_step(to, within, _step(state))
            had = self._kept.get(entity_id)
            minutes = self._options.get(CONF_GUESTS, {}).get(CONF_GUEST_MINUTES, rules.MINUTES)
            now = dt_util.utcnow()
            self._kept[entity_id] = {
                # What it was before any guest touched it, however often they've changed it since
                "before": had["before"] if had else {"temperature": was, "mode": state.state, "preset": state.attributes.get("preset_mode")},
                "to": to, "was": was, "mode": state.state, "settled": False,
                "asked": now.isoformat(), "until": (now + timedelta(minutes=minutes)).isoformat(),
            }
            await self._save()  # first, so there's no moment when nobody knows what it was
            if not await self._call(entity_id, "set_temperature", temperature=to):
                if had:
                    self._kept[entity_id] = had
                else:
                    self._forget(entity_id)
                await self._save()
                return False
        self._watch()
        self._look(entity_id)
        return True

    async def as_before(self, entity_id: str) -> bool:
        """Sooner than it would have been."""
        return entity_id in self._kept and await self._put_back(entity_id)

    async def _put_back(self, entity_id: str) -> bool:
        async with self._busy:
            kept, state = self._kept.get(entity_id), self._hass.states.get(entity_id)
            if kept is None or state is None or _set_to(state) is None:
                return False
            before, done = kept["before"], True
            if state.state != before["mode"] and before["mode"] in state.attributes.get("hvac_modes", ()):
                done = await self._call(entity_id, "set_hvac_mode", hvac_mode=before["mode"])
            state = self._hass.states.get(entity_id) or state
            preset = before["preset"]
            changed = preset != state.attributes.get("preset_mode") and preset in (state.attributes.get("preset_modes") or ())
            if done and changed:
                done = await self._call(entity_id, "set_preset_mode", preset_mode=preset)
            if done and (not changed or preset == "none"):  # any other sets its own temperature
                done = await self._call(entity_id, "set_temperature", temperature=before["temperature"])
            if done:
                self._forget(entity_id)
                await self._save()
        if done:
            self._watch()
        else:
            self._later(entity_id, _TRY_AGAIN)
        return done

    async def _call(self, entity_id: str, service: str, **data: Any) -> bool:
        context = Context()
        self._mine[entity_id] = context.id
        try:
            async with asyncio.timeout(_ANSWER_WITHIN):
                await self._hass.services.async_call(CLIMATE, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True, context=context)
        except Exception:  # noqa: BLE001  each thermostat fails in its own way
            _LOGGER.warning("%s didn't do what a guest's page asked", entity_id)
            return False
        finally:
            self._mine.pop(entity_id, None)
        return True

    # --- watching it ----------------------------------------------------------

    @callback
    def _somebody_asked(self, event: Event) -> None:
        """Anyone else setting it, even to what it already is."""
        if not self._kept or event.data.get("domain") != CLIMATE or event.data.get("service") not in _SETS_IT:
            return
        data = event.data.get("service_data") or {}
        if data.get(ATTR_ENTITY_ID) == ENTITY_MATCH_ALL:
            found = set(self._kept)
        else:
            chosen = async_extract_referenced_entity_ids(self._hass, TargetSelection(data))
            found = chosen.referenced | chosen.indirectly_referenced
        if theirs := [each for each in self._kept if each in found and self._mine.get(each) != event.context.id]:
            for entity_id in theirs:
                self._forget(entity_id)
            self._hass.async_create_task(self._save())
            self._watch()

    @callback
    def _watch(self) -> None:
        if self._watching:
            self._watching()
            self._watching = None
        if self._kept:
            self._watching = async_track_state_change_event(self._hass, list(self._kept), self._changed)

    @callback
    def _changed(self, event: Event) -> None:
        self._look(event.data["entity_id"])

    @callback
    def _look(self, entity_id: str) -> None:
        """Whether it's still where a guest put it, and whether it's time to put it back."""
        kept, state = self._kept.get(entity_id), self._hass.states.get(entity_id)
        if kept is None or state is None or entity_id in self._mine:
            return
        # One that isn't there is looked at again when it comes back
        if state.state in _NOT_THERE or state.state in rules.HEATS and _set_to(state) is None:
            return
        now, asked = dt_util.utcnow(), dt_util.parse_datetime(kept["asked"])
        temperature = _set_to(state)
        set_ = rules.Set(kept["to"], kept["was"], kept["mode"], kept["settled"])
        whose = rules.whose(set_, temperature if temperature is not None else kept["to"], state.state, _step(state), now - asked)
        if whose == rules.THEIRS:
            self._forget(entity_id)
            self._hass.async_create_task(self._save())
            self._watch()
            return
        if whose == rules.OURS and temperature is not None and (not kept["settled"] or kept["mode"] != state.state):
            kept.update(settled=True, to=temperature, mode=state.state)
            self._hass.async_create_task(self._save())
        if (left := (dt_util.parse_datetime(kept["until"]) - now).total_seconds()) <= 0:
            self._hass.async_create_task(self._put_back(entity_id))
        else:
            self._later(entity_id, min(left, _TRY_AGAIN) if whose == rules.WAIT else left)

    @callback
    def _later(self, entity_id: str, seconds: float) -> None:
        if stop := self._timers.pop(entity_id, None):
            stop()

        @callback
        def now(_now: datetime) -> None:
            self._timers.pop(entity_id, None)
            self._look(entity_id)

        self._timers[entity_id] = async_call_later(self._hass, seconds, now)

    @callback
    def _forget(self, entity_id: str) -> None:
        self._kept.pop(entity_id, None)
        if stop := self._timers.pop(entity_id, None):
            stop()

    async def _save(self) -> None:
        await self._store.async_save(self._kept)

    async def async_finish(self) -> None:
        """Put back whatever is still a guest's, now. Nobody will be here to do it later."""
        for entity_id in list(self._kept):
            self._look(entity_id)
            if entity_id in self._kept:
                await self._put_back(entity_id)


async def async_forget_heat(hass: HomeAssistant, entry_id: str) -> None:
    """Inglenook is being removed."""
    left = Heat(hass, entry_id, {})
    await left.async_load()
    await left.async_finish()
    left.async_stop()
    await _store(hass, entry_id).async_remove()
