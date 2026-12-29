"""What's on a guest's page, read now and stored nowhere, and the few things it can do.

What they may have comes from their kind of guest and the owner's ticks (guest_rules.py), and
from nothing the page says. Lights and music are only those in the rooms the owner picked,
that are shown to Assist, and that are a light or a speaker now. It's all checked again each
time something is asked for.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.components.light import DOMAIN as LIGHT, brightness_supported
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER, MediaPlayerEntityFeature as Can
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from . import guest_rules as rules, safety
from .const import (
    CONF_GUEST_ALLERGIES,
    CONF_GUEST_BEDTIMES,
    CONF_GUEST_CALENDARS,
    CONF_GUEST_CONTACTS,
    CONF_GUEST_ROOMS,
    CONF_GUEST_SHARED_ROOMS,
    CONF_GUEST_WIFI,
    CONF_GUEST_WIFI_PASSWORD,
    CONF_GUESTS,
    CONF_SAFETY,
    CONF_SCREEN,
    CONF_SCREEN_MEALS,
)
from .guest_heat import Heat
from .household import async_events
from .planner import DAYS, shown, week
from .spaces import childrens_rooms

_LOGGER = logging.getLogger(__name__)

_ANSWER_WITHIN = 10
_NOT_THERE = ("unavailable", "unknown")
_PRESS = {
    "play": ("media_play", Can.PLAY), "pause": ("media_pause", Can.PAUSE), "next": ("media_next_track", Can.NEXT_TRACK),
    "previous": ("media_previous_track", Can.PREVIOUS_TRACK), "volume": ("volume_set", Can.VOLUME_SET),
}


def parts(options: Mapping[str, Any], kind: str) -> frozenset[str]:
    return rules.parts(kind, options.get(CONF_GUESTS, {}).get(kind))


def _rooms(options: Mapping[str, Any], kind: str) -> list[str]:
    """The rooms this kind of guest may use, and never a child's for a visiting friend."""
    settings = options.get(CONF_GUESTS, {})
    if kind == rules.FRIEND:
        return [each for each in settings.get(CONF_GUEST_SHARED_ROOMS, []) if each not in childrens_rooms(options)]
    return list(settings.get(CONF_GUEST_ROOMS, []))


def _room_of(hass: HomeAssistant, entity_id: str) -> str | None:
    if (entry := er.async_get(hass).async_get(entity_id)) is None:
        return None
    if entry.area_id or not entry.device_id:
        return entry.area_id
    device = dr.async_get(hass).async_get(entry.device_id)
    return device.area_id if device else None


def _usable(hass: HomeAssistant, options: Mapping[str, Any], kind: str, domain: str, entity_id: str) -> State | None:
    """The one check for a light or a player, for showing it and for working it."""
    rooms = _rooms(options, kind)
    state, entry = hass.states.get(entity_id), er.async_get(hass).async_get(entity_id)
    if state is None or state.domain != domain or state.state in _NOT_THERE or entry is None:
        return None
    if entry.hidden_by or entry.entity_category or not async_should_expose(hass, conversation.DOMAIN, entity_id):
        return None
    if _room_of(hass, entity_id) not in rooms:
        return None
    if domain == MEDIA_PLAYER and state.attributes.get("device_class") not in (None, "speaker", "receiver"):
        return None  # a TV says what somebody was watching
    if not _all_here(hass, domain, state, rooms):
        return None
    return state


def _all_here(hass: HomeAssistant, domain: str, state: State, rooms: list[str], deep: int = 5) -> bool:
    """A group works everything in it, and in the groups in it, so all of that has to be the
    right kind of thing in the right rooms too."""
    members: list[Any] = []
    for name in (ATTR_ENTITY_ID, "group_entities"):  # an older way of saying what's in it, and Home Assistant's own
        if (found := state.attributes.get(name)) is None:
            continue
        if not isinstance(found, list | tuple | set | frozenset):
            return False
        members += found
    for each in members:
        inside = hass.states.get(str(each))
        if inside is None or inside.domain != domain or _room_of(hass, inside.entity_id) not in rooms or not deep or not _all_here(hass, domain, inside, rooms, deep - 1):
            return False
    return True


def _by_room(hass: HomeAssistant, options: Mapping[str, Any], kind: str, domain: str, tell: Any) -> list[dict[str, Any]]:
    areas = ar.async_get(hass)
    out = []
    for room in _rooms(options, kind):
        found = [state for state in hass.states.async_all(domain) if _room_of(hass, state.entity_id) == room and _usable(hass, options, kind, domain, state.entity_id)]
        if found and (area := areas.async_get_area(room)):
            out.append({"room": area.name, "things": [tell(state) for state in sorted(found, key=lambda each: each.name)]})
    return out


def _light(state: State) -> dict[str, Any]:
    dims = brightness_supported(state.attributes.get("supported_color_modes"))
    level = state.attributes.get("brightness")
    return {
        "id": state.entity_id, "name": state.name, "on": state.state == "on",
        "level": (max(1, round(level / 2.55)) if isinstance(level, int | float) else 0) if dims else None,
    }


def _player(state: State) -> dict[str, Any]:
    can, volume = Can(state.attributes.get("supported_features", 0)), state.attributes.get("volume_level")
    playing = state.state in ("playing", "buffering")
    # What's on a screen is what somebody has been watching, so it isn't named
    there = (playing or state.state == "paused") and state.attributes.get("media_content_type") in (None, "music", "track", "album", "playlist", "podcast", "url", "channel")
    words = lambda *names: next((shown(str(found), 90) for name in names if there and (found := state.attributes.get(name))), None)  # noqa: E731
    return {
        "id": state.entity_id, "name": state.name, "playing": playing, "title": words("media_title", "media_channel", "source"), "by": words("media_artist", "media_album_artist"),
        "level": round(volume * 100) if isinstance(volume, int | float) else None, "most": rules.LOUDEST,
        "does": [press for press, (_, needs) in _PRESS.items() if needs in can],
    }


def _warms_here(hass: HomeAssistant, options: Mapping[str, Any], kind: str, entity_id: str) -> bool:
    """A visiting friend has only the ones in their own rooms, whatever has been picked."""
    return kind != rules.FRIEND or _room_of(hass, entity_id) in _rooms(options, kind)


def live(hass: HomeAssistant, options: Mapping[str, Any], kind: str, heat: Heat) -> dict[str, Any]:
    """What changes from one moment to the next."""
    has = parts(options, kind)
    return {
        **({"lights": _by_room(hass, options, kind, LIGHT, _light)} if rules.LIGHTS in has else {}),
        **({"music": _by_room(hass, options, kind, MEDIA_PLAYER, _player)} if rules.MUSIC in has else {}),
        **({"heating": [each for each in heat.every() if _warms_here(hass, options, kind, each["id"])]} if rules.HEATING in has else {}),
    }


def emergency_number(hass: HomeAssistant, options: Mapping[str, Any]) -> str:
    """The home's own, picked for its country unless somebody has changed it. Empty if there's
    none, or if what was typed isn't one plain number to call."""
    number = str({**safety.defaults(hass.config.country), **options.get(CONF_SAFETY, {})}[safety.NUMBER] or "").strip()
    return number if rules.to_dial(number) else ""


def typed(hass: HomeAssistant, options: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """What the owner has typed for them, just as it was."""
    has, settings = parts(options, kind), options.get(CONF_GUESTS, {})
    out: dict[str, Any] = {}
    if kind != rules.FRIEND:
        # Whatever's ticked, for anybody who may be alone with a child. None is said too
        number = emergency_number(hass, options)
        out["emergency"] = {"number": number, "dial": rules.to_dial(number)} if number else None
    if rules.CALL in has:
        out["call"] = [{**each, "dial": rules.to_dial(each["number"])} for each in rules.rows(settings.get(CONF_GUEST_CONTACTS), "name", "number", "note")]
    if rules.BEDTIMES in has:
        out["bedtimes"] = [{**each, "time": each["time"][:5]} for each in rules.rows(settings.get(CONF_GUEST_BEDTIMES), "name", "time", "note")]
    if rules.ALLERGIES in has:
        out["allergies"] = settings.get(CONF_GUEST_ALLERGIES) or ""  # and nothing written isn't the same as none
    if rules.WIFI in has and settings.get(CONF_GUEST_WIFI):
        out["wifi"] = {"name": settings[CONF_GUEST_WIFI], "password": settings.get(CONF_GUEST_WIFI_PASSWORD, "")}
    return out


async def day(hass: HomeAssistant, options: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """Today and tonight's meal, and the week if the owner has ticked it. Anything whose words
    say the house will be empty is left out, and so are surprises. Something could be left out
    of any of these, so an empty one never says that there's nothing on."""
    has, today = parts(options, kind), dt_util.now().date()
    wants_days = has & {rules.TODAY, rules.WEEK}
    calendars = options.get(CONF_GUESTS, {}).get(CONF_GUEST_CALENDARS, []) if wants_days else []
    menus = options.get(CONF_SCREEN, {}).get(CONF_SCREEN_MEALS, []) if rules.MEALS in has else []
    last = today + timedelta(days=DAYS - 1 if rules.WEEK in has else 0)
    found, meals = await asyncio.gather(async_events(hass, calendars, today, last), async_events(hass, menus, today, today))
    named: dict[str, list] = {}
    for name, event in found or []:
        if not rules.fit_for_a_guest(event.title):
            continue
        named.setdefault(name, []).append(event)
    days = week(today, named, [event for _, event in meals or [] if rules.fit_for_a_guest(event.title)])
    out: dict[str, Any] = {"date": today.isoformat()}
    if calendars and rules.TODAY in has:
        out["today"] = None if found is None else rules.for_a_guest(days[0])["events"]
    if calendars and rules.WEEK in has:
        out["week"] = None if found is None else [rules.for_a_guest(each) for each in days[1:]]
    if menus:
        out["meals"] = None if meals is None else days[0]["meals"]
    return out


async def async_do(hass: HomeAssistant, options: Mapping[str, Any], kind: str, heat: Heat, said: Mapping[str, Any]) -> bool | None:
    """One thing a guest has asked for. False if it didn't work, or it isn't there for them to
    work now. None if it's nothing their page would ever ask."""
    if (what := rules.asked(said, parts(options, kind))) is None:
        return None
    if what.part == rules.HEATING:
        if not _warms_here(hass, options, kind, what.entity_id):
            return False
        change = heat.warmer(what.entity_id) if what.do == "warmer" else heat.as_before(what.entity_id) if what.to is None else heat.set(what.entity_id, what.to)
        # Seen through even if the phone goes, or the heating could be left up with nobody to put it back
        return await asyncio.shield(hass.async_create_task(change))
    domain = LIGHT if what.part == rules.LIGHTS else MEDIA_PLAYER
    if (state := _usable(hass, options, kind, domain, what.entity_id)) is None:
        return False
    data: dict[str, Any] = {}
    if what.part == rules.LIGHTS:
        service = "turn_on" if what.on else "turn_off"
        if what.level is not None:
            if not brightness_supported(state.attributes.get("supported_color_modes")):
                return False
            data["brightness_pct"] = what.level
    else:
        service, needs = _PRESS[what.press or ""]
        if needs not in Can(state.attributes.get("supported_features", 0)):
            return False
        if what.level is not None:
            data["volume_level"] = what.level / 100
    try:
        async with asyncio.timeout(_ANSWER_WITHIN):
            await hass.services.async_call(domain, service, {ATTR_ENTITY_ID: what.entity_id, **data}, blocking=True)
    except Exception:  # noqa: BLE001  each kind of thing fails in its own way
        _LOGGER.warning("%s didn't do what a guest's page asked", what.entity_id)
        return False
    return True
