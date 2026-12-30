"""Reads the calendars, lists and weather for the day ahead, live, through Home
Assistant. Nothing is stored, and nothing read here may reach a model."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .day import Event, Household, Weather, parse_events

_LOGGER = logging.getLogger(__name__)

LONGEST_READ = 8  # seconds. Somebody is standing there waiting


async def async_read(
    hass: HomeAssistant, now: datetime, calendars: Sequence[str], lists: Sequence[str], *, tomorrow: bool
) -> Household:
    """Read what the owner picked, and only that."""
    start = dt_util.start_of_local_day(now.date() + timedelta(days=tomorrow))
    end = dt_util.start_of_local_day(start.date() + timedelta(days=1))
    household = Household(
        weather=await _weather(hass, start, tomorrow), has_calendars=bool(calendars)
    )
    for found in await _all_events(hass, calendars, start, end):
        if found is None:
            household.events = None
            break
        household.events += parse_events(found["events"], dt_util.as_local)
    for entity_id in [] if tomorrow else lists:
        state = hass.states.get(entity_id)
        found = await ask(hass, "todo", "get_items", entity_id, status=["needs_action"])
        household.lists[state.name if state else "a list"] = found and [
            item["summary"]
            for item in found["items"]
            if not item.get("due") or item["due"][:10] <= now.date().isoformat()
        ]
    return household


async def async_events(
    hass: HomeAssistant, calendars: Sequence[str], first: date, last: date
) -> list[tuple[str, Event]] | None:
    """Every event in these days, with the name of its calendar. None if any calendar
    couldn't be read, since "nothing on" might then be wrong."""
    found: list[tuple[str, Event]] = []
    start, end = dt_util.start_of_local_day(first), dt_util.start_of_local_day(last + timedelta(days=1))
    for calendar, read in zip(calendars, await _all_events(hass, calendars, start, end), strict=True):
        if read is None:
            return None
        state = hass.states.get(calendar)
        found += [(state.name if state else "", event) for event in parse_events(read["events"], dt_util.as_local)]
    return found


async def _all_events(
    hass: HomeAssistant, calendars: Sequence[str], start: datetime, end: datetime
) -> list[dict[str, Any] | None]:
    """Asked all at once, so it takes as long as the slowest and not all of them together."""
    when = {"start_date_time": start.isoformat(), "end_date_time": end.isoformat()}
    return await asyncio.gather(*(ask(hass, "calendar", "get_events", each, **when) for each in calendars))


async def async_lists(hass: HomeAssistant, lists: Sequence[str]) -> dict[str, list[str] | None]:
    """What still needs doing or buying on each, by the list's name."""
    kept: dict[str, list[str] | None] = {}
    for entity_id in lists:
        state = hass.states.get(entity_id)
        found = await ask(hass, "todo", "get_items", entity_id, status=["needs_action"])
        kept[state.name if state else "a list"] = found and [item["summary"] for item in found["items"]]
    return kept


async def ask(
    hass: HomeAssistant, domain: str, service: str, entity_id: str, **data: Any
) -> dict[str, Any] | None:
    """One read. None if it didn't work, with no detail in the log but its name."""
    try:
        async with asyncio.timeout(LONGEST_READ):
            reply = await hass.services.async_call(
                domain, service, {"entity_id": entity_id, **data}, blocking=True, return_response=True
            )
        return reply[entity_id]
    except Exception:  # noqa: BLE001  any integration can fail in its own way
        _LOGGER.warning("Couldn't read %s for the day ahead", entity_id)
        return None


async def _weather(hass: HomeAssistant, start: datetime, tomorrow: bool) -> Weather | None:
    """From the first weather entity shown to Assist."""
    for state in hass.states.async_all("weather"):
        if not async_should_expose(hass, conversation.DOMAIN, state.entity_id):
            continue
        if state.state in ("unavailable", "unknown"):
            continue
        found = await ask(hass, "weather", "get_forecasts", state.entity_id, type="daily") or {}
        day = next(
            (
                f
                for f in found.get("forecast") or []
                if dt_util.as_local(datetime.fromisoformat(f["datetime"])).date() == start.date()
            ),
            {},
        )
        return Weather(
            now=state.state,
            degrees=state.attributes.get("temperature"),
            later=day.get("condition"),
            high=day.get("temperature"),
            low=day.get("templow"),
            rain=day.get("precipitation_probability"),
        )
    return None


# What the sky looks like, by a picture that goes with it
_SKIES = {
    "clear-night": "sunny", "sunny": "sunny", "partlycloudy": "part", "cloudy": "cloudy", "fog": "fog", "hail": "snow", "snowy": "snow", "snowy-rainy": "snow",
    "rainy": "rain", "pouring": "rain", "lightning": "storm", "lightning-rainy": "storm", "windy": "windy", "windy-variant": "windy",
}


async def async_skies(hass: HomeAssistant, entity_id: str | None) -> dict[str, dict[str, Any]]:
    """Each day's weather from the one picked for the screen, by date. A day it doesn't know
    is left out, and so is a sky there's no picture for."""
    if not entity_id:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for each in (await ask(hass, "weather", "get_forecasts", entity_id, type="daily") or {}).get("forecast") or []:
        try:
            day = dt_util.as_local(datetime.fromisoformat(each["datetime"])).date().isoformat()
            if day not in out and (picture := _SKIES.get(each.get("condition"))):
                out[day] = {"picture": picture, "high": round(float(each["temperature"]))}
        except (KeyError, TypeError, ValueError):
            continue
    return out
