"""The heating, warmer for a while, for a guest who's cold.

A guest may turn a thermostat the owner picked up or down, inside the home's own limits, and
nobody has to say yes to it. After a set time it goes back by itself.

- What it was is written down before anything is changed, so it goes back after Home
  Assistant restarts too, however long that took.
- If somebody else changes it meanwhile, theirs wins and it's left alone. That's told by the
  thermostat no longer being where the guest put it, and by hearing anyone else ask for it.
- It isn't finished until the thermostat says it's back. Some take minutes, and some say they've
  done a thing and haven't, so it looks again and tries again.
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
from homeassistant.helpers import issue_registry as ir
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
# Putting it back is tried again after a minute, a few times, and then now and then for a day
_TRY_AGAIN, _TRY_LESS_OFTEN, _QUICK_TRIES, _MOST_TRIES = 60, 15 * 60, 5, 100
# What a thermostat says when it has only just turned up can be a guess
_FINDING_ITS_FEET = timedelta(minutes=2)
# One that never said it had taken in a change could still do it after it has been put back
_TO_BE_SURE = timedelta(minutes=15)
_LOOK, _RETRY = "look", "retry"
STUCK = "guest_heating"  # the repair issue
_NOT_THERE = ("unavailable", "unknown")
_SETS_IT = ("set_temperature", "set_hvac_mode", "set_preset_mode", "turn_on", "turn_off", "toggle")


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.guest_heat", private=True)


def _says_its_step(state: State) -> float | None:
    step = state.attributes.get("target_temp_step")
    return float(step) if type(step) in (int, float) and step > 0 else None


def _step(state: State) -> float:
    return _says_its_step(state) or 0.5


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
        self._timers: dict[str, tuple[str, Callable[[], None]]] = {}  # what each is for, and how to stop it
        self._stops: list[Callable[[], None]] = []
        self._watching: Callable[[], None] | None = None
        self._mine: dict[str, str] = {}  # what's being changed from here now, and in whose name
        self._seen: dict[str, datetime | None] = {}  # since when each has been there. None is all along
        self._starting: set[str] = set()  # about to be put back
        self._stopped = False  # another has taken over from this one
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
        self._stopped = True
        for stop in [*self._stops, *(stop for _, stop in self._timers.values()), *([self._watching] if self._watching else [])]:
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
            moved = kept is not None and not rules.same(_set_to(state) or 0, kept["before"]["temperature"])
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
                    "until": kept["until"] if kept and moved and not kept["back"] else None,
                    "before": kept["before"]["temperature"] if kept and moved else None,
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
            now, preset = dt_util.utcnow(), state.attributes.get("preset_mode")
            before = had["before"] if had else {"temperature": was, "mode": state.state, "preset": preset}
            # Asked for from here, and not known to have been taken in. Being put back is one of them
            asked = [*had["asked"], *([] if had["settled"] else [had["to"]]), *([had["to"], before["temperature"]] if had["back"] else [])] if had else []
            self._kept[entity_id] = {
                # What it was before any guest touched it, however often they've changed it since
                "before": before, "asked": sorted(set(asked)),
                "to": to, "was": was, "mode": state.state, "preset": preset, "settled": None, "back": 0,
                "until": (now + timedelta(minutes=minutes)).isoformat(),
            }
            self._seen[entity_id] = None
            self._stop_waiting(entity_id)
            ir.async_delete_issue(self._hass, DOMAIN, STUCK)
            await self._save()  # first, so there's no moment when nobody knows what it was
            done = await self._call(entity_id, "set_temperature", temperature=to)
            if self._stopped:
                return done  # whoever has taken over has read what was written, and looks after it
        # One that says it failed may have done it all the same, so what it was isn't thrown away
        self._watch()
        self._look(entity_id)
        return done or (now_at := _set_to(self._hass.states.get(entity_id))) is not None and rules.same(now_at, to)

    async def as_before(self, entity_id: str) -> bool:
        """Sooner than it would have been."""
        return entity_id in self._kept and await self._put_back(entity_id)

    async def _put_back(self, entity_id: str) -> bool:
        """Ask for what it was. It stays written down until the thermostat says it's so."""
        async with self._busy:
            self._starting.discard(entity_id)
            kept, state = self._kept.get(entity_id), self._hass.states.get(entity_id)
            if kept is None or self._stopped:
                return False
            self._stop_waiting(entity_id)
            kept["back"] += 1  # one that isn't there counts, or there'd be no end to it
            if not kept["settled"] or kept["asked"]:
                kept["sure"] = (dt_util.utcnow() + _TO_BE_SURE).isoformat()
            if state is None or _set_to(state) is None or not self._could_be_ours(kept, entity_id):
                await self._save()
                self._look(entity_id)
                return False
            before = kept["before"]
            preset, done = before["preset"], True
            if preset != state.attributes.get("preset_mode") and preset in (state.attributes.get("preset_modes") or ()):
                kept["by_preset"] = preset != "none"  # any other sets its own temperature
            steps = [
                ("set_hvac_mode", {"hvac_mode": before["mode"]}, state.state != before["mode"] and before["mode"] in state.attributes.get("hvac_modes", ())),
                ("set_preset_mode", {"preset_mode": preset}, "by_preset" in kept and preset != state.attributes.get("preset_mode")),
                ("set_temperature", {"temperature": before["temperature"]}, not kept.get("by_preset")),
            ]
            await self._save()
            for service, data, needed in steps:
                if needed and done:
                    done = await self._call(entity_id, service, **data)
                    # Somebody may have changed it while that was going on
                    if self._stopped or self._kept.get(entity_id) is not kept or not self._could_be_ours(kept, entity_id):
                        self._let_go(entity_id, kept)
                        return done
        self._look(entity_id)
        return done or (now := self._hass.states.get(entity_id)) is not None and self._is_back(kept, now)

    def _could_be_ours(self, kept: dict[str, Any], entity_id: str) -> bool:
        """While it's being put back it may still say what the guest set, or what it was. A
        preset brings a temperature of its own."""
        now = _set_to(self._hass.states.get(entity_id))
        return now is None or bool(kept.get("by_preset")) or any(rules.same(now, each) for each in (kept["to"], kept["was"], kept["before"]["temperature"], *kept["asked"]))

    @staticmethod
    def _is_back(kept: dict[str, Any], state: State) -> bool:
        before, preset = kept["before"], state.attributes.get("preset_mode")
        if state.state != before["mode"] and before["mode"] in state.attributes.get("hvac_modes", ()):
            return False
        if preset != before["preset"] and before["preset"] in (state.attributes.get("preset_modes") or ()):
            return False
        now = _set_to(state)
        return bool(kept.get("by_preset")) or now is not None and rules.same(now, before["temperature"])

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
        if kept is None or entity_id in self._mine or self._stopped:
            return
        now = dt_util.utcnow()
        left = (dt_util.parse_datetime(kept["until"]) - now).total_seconds()
        if state is None or state.state in _NOT_THERE or state.state in rules.HEATS and _set_to(state) is None:
            self._seen.pop(entity_id, None)
            # It's looked at when it comes back, and tried now and then in case it never does
            if kept["back"] or left <= 0:
                self._later(entity_id, _TRY_AGAIN if kept["back"] < _QUICK_TRIES else _TRY_LESS_OFTEN, _RETRY)
            else:
                self._later(entity_id, left)
            return
        just_here = entity_id not in self._seen
        since = self._seen.setdefault(entity_id, now)
        new_here = since is not None and now - since < _FINDING_ITS_FEET
        if kept["back"]:
            if self._is_back(kept, state):
                sure = (dt_util.parse_datetime(kept["sure"]) - now).total_seconds() if kept.get("sure") else 0
                if new_here:
                    sure = max(sure, (_FINDING_ITS_FEET - (now - since)).total_seconds() + 1)
                if sure > 0:
                    self._later(entity_id, sure)
                else:
                    self._let_go(entity_id, kept)
                return
            theirs = state.state not in rules.HEATS or not self._could_be_ours(kept, entity_id)
        else:
            whose = self._whose(kept, state, now)
            theirs = whose == rules.THEIRS
            if whose == rules.OURS and not kept["settled"]:
                kept.update(settled=now.isoformat(), to=_set_to(state))
            if whose == rules.OURS and (kept["mode"], kept["preset"]) != (state.state, state.attributes.get("preset_mode")) or kept["settled"] == now.isoformat():
                kept.update(mode=state.state, preset=state.attributes.get("preset_mode"))
                self._hass.async_create_task(self._save())
        if theirs and new_here:
            self._later(entity_id, (_FINDING_ITS_FEET - (now - since)).total_seconds() + 1)
        elif theirs:
            self._let_go(entity_id, kept)
        elif kept["back"] and not just_here:
            self._later(entity_id, _TRY_AGAIN if kept["back"] < _QUICK_TRIES else _TRY_LESS_OFTEN, _RETRY)
        elif kept["back"] or left <= 0:
            self._start_back(entity_id)
        else:
            self._later(entity_id, left)

    def _whose(self, kept: dict[str, Any], state: State, now: datetime) -> str:
        settled = dt_util.parse_datetime(kept["settled"]) if kept["settled"] else None
        temperature = _set_to(state)
        return rules.whose(
            rules.Set(kept["to"], kept["mode"], kept["preset"], (kept["was"], kept["before"]["temperature"]), tuple(kept["asked"])),
            kept["to"] if temperature is None else temperature,
            state.state, state.attributes.get("preset_mode"), _says_its_step(state), None if settled is None else now - settled,
        )

    @callback
    def _start_back(self, entity_id: str) -> None:
        if entity_id not in self._starting:
            self._starting.add(entity_id)
            self._hass.async_create_task(self._put_back(entity_id))

    @callback
    def _try_again(self, entity_id: str) -> None:
        kept, state = self._kept.get(entity_id), self._hass.states.get(entity_id)
        if kept is None:
            return
        if kept["back"] < _MOST_TRIES:
            self._start_back(entity_id)
            return
        _LOGGER.warning("%s wouldn't go back to what it was before a guest changed it", entity_id)
        ir.async_create_issue(
            self._hass, DOMAIN, STUCK, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=STUCK,
            translation_placeholders={"name": state.name if state else entity_id},
        )
        self._let_go(entity_id, kept)

    @callback
    def _let_go(self, entity_id: str, kept: dict[str, Any]) -> None:
        if self._stopped or self._kept.get(entity_id) is not kept:
            return
        self._forget(entity_id)
        self._hass.async_create_task(self._save())
        self._watch()

    @callback
    def _later(self, entity_id: str, seconds: float, what: str = _LOOK) -> None:
        if what == _RETRY and self._timers.get(entity_id, ("",))[0] == _RETRY:
            return  # one that says something every minute would never be asked again otherwise
        self._stop_waiting(entity_id)

        @callback
        def now(_now: datetime) -> None:
            self._timers.pop(entity_id, None)
            (self._try_again if what == _RETRY else self._look)(entity_id)

        self._timers[entity_id] = (what, async_call_later(self._hass, seconds, now))

    @callback
    def _stop_waiting(self, entity_id: str) -> None:
        if found := self._timers.pop(entity_id, None):
            found[1]()

    @callback
    def _forget(self, entity_id: str) -> None:
        self._kept.pop(entity_id, None)
        self._seen.pop(entity_id, None)
        self._stop_waiting(entity_id)

    async def _save(self) -> None:
        if not self._stopped:
            await self._store.async_save(self._kept)

    async def async_finish(self) -> None:
        """Put back whatever is still a guest's, now. Nobody will be here to do it later."""
        for entity_id, kept in list(self._kept.items()):
            state = self._hass.states.get(entity_id)
            if state and _set_to(state) is not None and (kept["back"] or self._whose(kept, state, dt_util.utcnow()) != rules.THEIRS):
                await self._put_back(entity_id)


async def async_forget_heat(hass: HomeAssistant, entry_id: str) -> None:
    """Inglenook is being removed."""
    left = Heat(hass, entry_id, {})
    await left.async_load()
    await left.async_finish()
    left.async_stop()
    await _store(hass, entry_id).async_remove()
