"""Somebody's staying, so the spare room is kept warmer, and put back after.

A linked adult's phone says which room, from which day to which, and how warm. It's held to the
home's own limits. Nothing about it is shown on any screen or said in any room.

What each radiator was set to is written down before it's changed, so a restart half way
through still puts it back. If somebody has turned it since, theirs is left alone.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import date, timedelta
from math import isfinite
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import CoreState, HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import home_acts as acts
from .const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN
from .groups import room_of
from .home_control import kind_now
from .home_link import HEATING
from .place_rule import valid_band
from .planner import shown

MOST, LONGEST_STAY, AHEAD = 5, 60, 366  # rooms, and days
_LOOK, _ANSWER_WITHIN = timedelta(minutes=10), 15
NOT_CLEAR, NOT_ALLOWED, FULL, FAILED = "not_clear", "not_allowed", "full", "failed"


class Visitors:
    """`kept` is a part of what the link writes down, and `save` writes it."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any], kept: dict[str, Any], save: Callable[[], Awaitable[None]]) -> None:
        self._hass, self._options, self._kept, self._save = hass, options, kept, save
        self._stop: Callable[[], None] | None = None
        self._one_at_a_time, self._stopped = asyncio.Lock(), False

    @callback
    def async_start(self) -> None:
        async def look(_now: Any = None) -> None:
            await self.async_look()

        stops = [async_track_time_interval(self._hass, look, _LOOK), async_at_started(self._hass, look)]
        self._stop = lambda: [stop() for stop in stops]

    @callback
    def async_stop(self) -> None:
        """No more is warmed after this. What has been can still be put back."""
        self._stopped = True
        if self._stop:
            self._stop()
            self._stop = None

    # --- what there is --------------------------------------------------------

    def _limits(self, state: State) -> tuple[float, float] | None:
        band = valid_band(self._options.get(CONF_CLIMATE_MIN), self._options.get(CONF_CLIMATE_MAX))
        return acts.limits(band, state.attributes.get("min_temp"), state.attributes.get("max_temp"), state.attributes.get("target_temp_step"))

    def _radiators(self, room: str | None = None) -> dict[str, tuple[State, tuple[float, float]]]:
        return {
            state.entity_id: (state, within) for state in self._hass.states.async_all("climate")
            if (its := room_of(self._hass, state.entity_id)) and room in (None, its) and kind_now(self._hass, state.entity_id) == HEATING and (within := self._limits(state))
        }

    def every(self) -> dict[str, Any]:
        """For an adult's phone that's ticked for this, and nothing else."""
        areas, found = ar.async_get(self._hass), {}
        for each, (_, within) in self._radiators().items():
            if area := areas.async_get_area(room_of(self._hass, each) or ""):
                had = found.get(area.id, within)
                found[area.id] = (max(had[0], within[0]), min(had[1], within[1]))
        return {
            "rooms": [{"id": its, "name": shown(areas.async_get_area(its).name, 40), "min": within[0], "max": within[1]} for its, within in found.items() if within[0] < within[1]],
            "visitors": [{key: each[key] for key in ("room", "from", "until", "temperature")} for each in self._kept.values() if not each.get("over")],
        }

    # --- changing it ----------------------------------------------------------

    async def add(self, asked: object, phone: str) -> str | None:
        """Why not, or None."""
        if not isinstance(asked, dict) or not isinstance(room := asked.get("room"), str):
            return NOT_CLEAR
        if not self._radiators(room):
            return NOT_ALLOWED
        try:
            start, until = date.fromisoformat(asked["from"]), date.fromisoformat(asked["until"])
        except (KeyError, TypeError, ValueError):
            return NOT_CLEAR
        today, wanted = dt_util.now().date(), asked.get("temperature")
        if until < start or until < today or until - start > timedelta(LONGEST_STAY) or start - today > timedelta(AHEAD):
            return NOT_CLEAR
        if type(wanted) not in (int, float) or not -100 <= wanted <= 200 or not isfinite(wanted):
            return NOT_CLEAR
        if room not in self._kept and len(self._kept) >= MOST:
            return FULL
        await self.end(room)  # so what it was set to before is what it was before either
        if room in self._kept or self._stopped:
            return FAILED  # a radiator that can't be reached still has to be put back
        self._kept[room] = {"room": room, "from": start.isoformat(), "until": until.isoformat(), "temperature": float(wanted), "by": phone, "set": {}}
        await self._save()
        await self.async_look()
        return None

    async def end(self, room: str) -> None:
        async with self._one_at_a_time:
            if stay := self._kept.get(room):
                stay["over"] = True
                await self._save()
                await self._put_back(room, stay)

    async def only(self, phones: Collection[str]) -> None:
        """What was asked for by any phone but these is over."""
        for room in [room for room, stay in self._kept.items() if stay["by"] not in phones]:
            await self.end(room)

    async def async_look(self) -> None:
        """Warm what should be warm now, and put back what shouldn't."""
        async with self._one_at_a_time:
            today = dt_util.now().date().isoformat()
            for room, stay in list(self._kept.items()):
                if stay.get("over") or today > stay["until"]:
                    await self._put_back(room, stay)
                elif today >= stay["from"]:
                    await self._warm(stay)

    async def _warm(self, stay: dict[str, Any]) -> None:
        for each, (state, within) in self._radiators(stay["room"]).items():
            if self._stopped:
                return
            if each in stay["set"] or type(before := state.attributes.get("temperature")) not in (int, float):
                continue
            # The limits as they are now. They may be lower than when it was asked for
            to = acts.held(stay["temperature"], within, state.attributes.get("target_temp_step"))
            stay["set"][each] = {"before": before, "to": to}
            await self._save()
            if not await self._turn(each, to):
                del stay["set"][each]  # tried again next time
                await self._save()

    async def _put_back(self, room: str, stay: dict[str, Any]) -> None:
        for each, was in list(stay["set"].items()):
            state = self._hass.states.get(each)
            if state is None:
                if self._hass.state is not CoreState.running or (entry := er.async_get(self._hass).async_get(each)) and entry.disabled_by is None:
                    continue  # it may only be late
            elif type(now := state.attributes.get("temperature")) not in (int, float):
                continue  # it can't be reached, so it's tried again
            elif abs(now - was["to"]) < 0.3 and not await self._turn(each, was["before"]):
                continue
            del stay["set"][each]
        if not stay["set"] and self._kept.get(room) is stay:
            del self._kept[room]
        await self._save()

    async def _turn(self, entity_id: str, to: float) -> bool:
        try:
            async with asyncio.timeout(_ANSWER_WITHIN):
                await self._hass.services.async_call("climate", "set_temperature", {ATTR_ENTITY_ID: entity_id, "temperature": to}, blocking=True)
        except Exception:  # noqa: BLE001  each radiator fails in its own way
            return False
        return True


async def async_put_back(hass: HomeAssistant, options: Mapping[str, Any], kept: dict[str, Any]) -> None:
    """Everything, with nobody left to do it later."""

    async def no_need() -> None:
        pass

    await Visitors(hass, options, kept, no_need).only(())
