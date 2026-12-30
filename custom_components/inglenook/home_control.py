"""Working the home from a grown-up's linked phone.

home_link_door.py opens a phone's message, checks whose it is and hands it here. This decides
what that phone may work, does it, and says what happened.

- **Nothing until an administrator ticks it for that phone.** Lights, music, heating, blinds,
  scenes and automations by kind, and each lock, garage door and alarm by itself.
- **What a thing is gets looked up each time,** for listing it and for working it, with
  everything inside a group (home_things.py). Nothing about it is remembered.
- **A lock, a garage door or the alarm needs a pass,** asked for and then used within 15
  seconds, and never goes with anything else (home_passes.py).
- "Done" means that Home Assistant says it has changed, not that it was asked to.
- Automations are kept and run from here, never written to Home Assistant's own.

Only a linked phone can reach any of this. It registers no action, event or command with Home
Assistant, and nothing that answers a room, a guest or a wall screen imports it. A test checks
both. Nothing here is ever sent to an AI.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Collection, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components import conversation
from homeassistant.components.alarm_control_panel import DATA_COMPONENT as ALARMS, AlarmControlPanelEntityFeature as AlarmCan
from homeassistant.components.climate import ClimateEntityFeature as ClimateCan
from homeassistant.components.cover import CoverEntityFeature as CoverCan
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.components.light import brightness_supported, color_supported
from homeassistant.components.lock import DATA_COMPONENT as LOCKS
from homeassistant.components.media_player import MediaPlayerEntityFeature as PlayerCan
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_CORE_CONFIG_UPDATE, UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from . import home_acts as acts, home_automations as rules
from .const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN, CONF_PHONES, CONF_PHONES_WHO_COUNTS
from .groups import everything_in, parts_of, room_of
from .home_link import ALARM, AUTOMATIONS, BLIND, GARAGE, GUARDED, HEATING, LIGHT, LOCK, MUSIC, PLAIN, SCENE, Phone, Refused
from .home_passes import LIFE, Passes
from .home_things import Seen, kind_of, names_apart
from .place_rule import valid_band
from .planner import shown

_LOGGER = logging.getLogger(__name__)

MOST_THINGS, MOST_ROOMS, MOST_AT_ONCE, LONGEST_ROOM, LONGEST_ID = 300, 60, 40, 40, 64
ANSWER_WITHIN = 7.5  # seconds, of the 8 there are
_DEEPEST = 5  # groups in groups
_LOOK_AGAIN = timedelta(hours=6)  # at what's due, in case nothing is in the next week
_DOMAINS = ("light", "media_player", "climate", "cover", "scene", "lock", "alarm_control_panel")

NOT_ALLOWED, UNREACHABLE, FAILED, EXPIRED, JAMMED, OPEN = "not_allowed", "unreachable", "failed", "expired", "jammed", "open"

_SERVICES = {
    (LIGHT, "on"): ("light", "turn_on"), (LIGHT, "off"): ("light", "turn_off"), (LIGHT, "brightness"): ("light", "turn_on"), (LIGHT, "colour"): ("light", "turn_on"),
    (MUSIC, "play"): ("media_player", "media_play"), (MUSIC, "pause"): ("media_player", "media_pause"),
    (MUSIC, "next"): ("media_player", "media_next_track"), (MUSIC, "volume"): ("media_player", "volume_set"),
    (HEATING, "temperature"): ("climate", "set_temperature"),
    (BLIND, "open"): ("cover", "open_cover"), (BLIND, "close"): ("cover", "close_cover"), (BLIND, "stop"): ("cover", "stop_cover"), (BLIND, "position"): ("cover", "set_cover_position"),
    (SCENE, "start"): ("scene", "turn_on"),
    (LOCK, "lock"): ("lock", "lock"), (LOCK, "unlock"): ("lock", "unlock"),
    (GARAGE, "open"): ("cover", "open_cover"), (GARAGE, "close"): ("cover", "close_cover"),
    (ALARM, "arm_home"): ("alarm_control_panel", "alarm_arm_home"), (ALARM, "arm_away"): ("alarm_control_panel", "alarm_arm_away"), (ALARM, "disarm"): ("alarm_control_panel", "alarm_disarm"),
}
_FEATURES = {
    MUSIC: {"play": PlayerCan.PLAY, "pause": PlayerCan.PAUSE, "next": PlayerCan.NEXT_TRACK, "volume": PlayerCan.VOLUME_SET},
    BLIND: {"open": CoverCan.OPEN, "close": CoverCan.CLOSE, "stop": CoverCan.STOP, "position": CoverCan.SET_POSITION},
    GARAGE: {"open": CoverCan.OPEN, "close": CoverCan.CLOSE},
    ALARM: {"arm_home": AlarmCan.ARM_HOME, "arm_away": AlarmCan.ARM_AWAY},
}
# How each is put in the home's log
_WORDS = {
    "lock": "lock it", "unlock": "unlock it", "open": "open it", "close": "close it",
    "arm_home": "set it for home", "arm_away": "set it for away", "disarm": "turn it off",
}
_MODES = {"disarmed": "off", "armed_home": "home", "armed_night": "home", "armed_away": "away", "armed_vacation": "away"}


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.home_automations", private=True)


async def async_forget_automations(hass: HomeAssistant, entry_id: str) -> None:
    """Inglenook is being removed."""
    await _store(hass, entry_id).async_remove()


# --- what there is ------------------------------------------------------------

def _seen(hass: HomeAssistant, entity_id: str, deep: int = _DEEPEST) -> Seen | None:
    state, entry = hass.states.get(entity_id), er.async_get(hass).async_get(entity_id)
    if state is None or deep < 0:
        return None
    parts = parts_of(state)
    names = [each for each in entry.aliases if isinstance(each, str)] if entry else []
    if relay := bool(entry and entry.platform == "switch_as_x"):
        names += _behind(hass, entry)
    return Seen(
        state.domain, state.name, tuple(names),
        shows=state.attributes.get("device_class"),
        made_as=entry.original_device_class if entry else None,
        heats=_heats(hass, state),
        relay=relay,
        parts=None if parts is None else tuple(_seen(hass, part, deep - 1) for part in parts),
    )


def _behind(hass: HomeAssistant, entry: er.RegistryEntry) -> list[str]:
    """What the switch behind it is called. Somebody may have renamed only the light."""
    registry, made = er.async_get(hass), hass.config_entries.async_get_entry(entry.config_entry_id or "")
    its = er.async_resolve_entity_id(registry, made.options.get("entity_id", "")) if made else None
    if its is None:
        return ["a door, for all anybody can tell"]
    there, state = registry.async_get(its), hass.states.get(its)
    called = [state and state.name, there and there.name, there and there.original_name, its.partition(".")[2].replace("_", " ")]
    return [each for each in called if isinstance(each, str)]


def _heats(hass: HomeAssistant, state: State) -> bool:
    """The limits are in Celsius, so a home that isn't has no heating here."""
    return (
        state.domain == "climate"
        and hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS
        and bool(ClimateCan.TARGET_TEMPERATURE & (state.attributes.get("supported_features") or 0))
        and bool({"heat", "auto", "heat_cool"} & set(state.attributes.get("hvac_modes") or ()))
    )


def kind_now(hass: HomeAssistant, entity_id: str) -> str | None:
    """What this is at this moment, or None if it isn't for a phone at all."""
    entry = er.async_get(hass).async_get(entity_id)
    if len(entity_id) > LONGEST_ID or entry and (entry.hidden_by or entry.entity_category):
        return None
    kind = kind_of(_seen(hass, entity_id))
    # A lock is ticked by its own name, so nobody has to show their locks to Assist for this
    return kind if kind in GUARDED or kind and async_should_expose(hass, conversation.DOMAIN, entity_id) else None


def choices(hass: HomeAssistant) -> list[tuple[str, str, str]]:
    """The locks, garage doors and alarms that an administrator can tick for a phone."""
    kinds = {state.entity_id: kind for state in hass.states.async_all(("lock", "cover", "alarm_control_panel")) if (kind := kind_now(hass, state.entity_id)) in GUARDED}
    names = names_apart((each, room_of(hass, each), shown(hass.states.get(each).name)) for each in kinds)
    return sorted(((each, names[each], kind) for each, kind in kinds.items()), key=lambda each: (each[1].casefold(), each[0]))


def ticks(hass: HomeAssistant, things: Collection[str]) -> dict[str, str | None]:
    """To keep. Each with its own mark in Home Assistant, which stays with it when it's renamed."""
    registry = er.async_get(hass)
    return {each: entry.id if (entry := registry.async_get(each)) else None for each in things}


def ticked(hass: HomeAssistant, kept: Mapping[str, str | None]) -> frozenset[str]:
    """What those are called now. A different lock that has been given an old one's name isn't
    the one that was ticked."""
    registry = er.async_get(hass)
    marks = {entry.id: entry.entity_id for entry in registry.entities.values()}
    now = (marks.get(mark) if mark else each if registry.async_get(each) is None else None for each, mark in kept.items())
    return frozenset(filter(None, now))


def _when(moment: datetime) -> str:
    return dt_util.as_utc(moment).strftime("%Y-%m-%dT%H:%M:%SZ")


class Control:
    """What linked phones may work, their passes and their automations."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass, self._entry = hass, entry
        self._store = _store(hass, entry.entry_id)
        self._passes = Passes(lambda: hass.loop.time())
        self._phones: dict[str, Phone] = {}
        self._kept: dict[str, list[dict[str, Any]]] = {}
        self._stops: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._due: dict[tuple[str, str], datetime] = {}
        self._last_in: str | None = None  # whether anyone's in, when that was last certain
        self._started = self._closed = False

    async def async_load(self) -> None:
        kept = await self._store.async_load() or {}
        self._kept = {phone: [made for each in every if (made := rules.checked(each))][: rules.MOST] for phone, every in kept.items()}

        async def started(_hass: HomeAssistant) -> None:
            """Not before, or everything that hasn't been set up yet would look as if it had gone."""
            if self._closed:
                return
            self._started = True
            self._last_in, _ = rules.turned(None, self._whos_in())
            if people := self._people():
                self._stops.append(async_track_state_change_event(self._hass, people, self._somebody_moved))
            self._stops.append(self._hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._clock_changed))
            await self._tidy()

        self._stops.append(async_at_started(self._hass, started))

    async def async_close(self) -> None:
        self._closed = True
        for stop in [*self._stops, *([self._timer] if self._timer else [])]:
            stop()
        self._stops, self._timer = [], None
        self._passes = Passes(lambda: self._hass.loop.time())

    async def phones_changed(self, phones: Collection[Phone]) -> None:
        """Every phone there is, with what each may work now."""
        now = {phone.id: phone for phone in phones}
        for each in set(self._phones) | set(now):
            if self._phones.get(each) != now.get(each):
                self._passes.spend(each)  # whatever was unticked may be what it was for
        self._phones = now
        await self._tidy()

    async def drop(self, phone_id: str) -> None:
        """A phone has gone, and so has everything it made."""
        self._phones.pop(phone_id, None)
        self._passes.drop(phone_id)
        if self._kept.pop(phone_id, None) is not None:
            await self._save()
        self._plan()

    async def answer(self, phone: Phone, kind: str, body: Any) -> dict[str, Any]:
        if type(body) is not dict:
            raise Refused("bad_message", 400)
        may = _may_anything(phone)
        if kind == "things":
            return self._things(phone) if may else {"on": False}
        if kind == "secure":
            return await self._secure(phone, body, may)
        if not may or kind not in ("control", "ready", AUTOMATIONS):
            raise Refused(NOT_ALLOWED)
        if kind == "control":
            return await self._control(phone, body)
        return self._ready(phone, body) if kind == "ready" else await self._automations(phone, body)

    # --- what this phone may work ---------------------------------------------

    def _kind_for(self, phone: Phone, entity_id: str) -> str | None:
        """The one check, for showing a thing and for working it."""
        if not _may_anything(phone) or not rules.is_a_thing(entity_id):
            return None
        kind = kind_now(self._hass, entity_id)
        # A group of locks works every lock in it, and any that's added to it later. So each has to be ticked
        ticked = kind in phone.may.kinds if kind in PLAIN else kind in GUARDED and everything_in(self._hass, [entity_id]) <= phone.may.things
        return kind if ticked else None

    def _limits(self, state: State) -> tuple[float, float] | None:
        band = valid_band(self._entry.options.get(CONF_CLIMATE_MIN), self._entry.options.get(CONF_CLIMATE_MAX))
        return acts.limits(band, state.attributes.get("min_temp"), state.attributes.get("max_temp"), state.attributes.get("target_temp_step"))

    def _can(self, kind: str, state: State) -> list[str]:
        """What this one is able to do, of what a phone may ask."""
        does, features = state.attributes.get, state.attributes.get("supported_features") or 0
        if kind == LIGHT:
            modes = does("supported_color_modes")
            return ["on", "off", *(["brightness"] if brightness_supported(modes) else []), *(["colour"] if color_supported(modes) else [])]
        if kind == HEATING:
            return ["temperature"] if self._limits(state) else []
        if kind == LOCK:
            return list(acts.ACTS[LOCK]) if self._lock_has_its_code(state.entity_id) else []
        able = [act for act in acts.ACTS[kind] if _FEATURES.get(kind, {}).get(act, 0) & features or act not in _FEATURES.get(kind, {})]
        return [act for act in able if self._alarm_has_its_code(state.entity_id, act)] if kind == ALARM else able

    def _lock_has_its_code(self, entity_id: str) -> bool:
        """Home Assistant adds the code from its own setting for this lock, if it needs one."""
        lock = self._hass.data[LOCKS].get_entity(entity_id) if LOCKS in self._hass.data else None
        try:
            return lock is not None and lock.add_default_code({}) is not None
        except Exception:  # noqa: BLE001  it needs one, and there's none
            return False

    def _alarm_has_its_code(self, entity_id: str, act: str) -> bool:
        alarm = self._hass.data[ALARMS].get_entity(entity_id) if ALARMS in self._hass.data else None
        if alarm is None:
            return False
        needed = alarm.code_format is not None if act == "disarm" else alarm.code_arm_required
        return not needed or bool(alarm.code_or_default_code(None))

    # --- things ---------------------------------------------------------------

    def _things(self, phone: Phone) -> dict[str, Any]:
        every = {state.entity_id: (kind, state) for state in self._hass.states.async_all(_DOMAINS) if (kind := kind_now(self._hass, state.entity_id))}
        # Told apart by everything there is, and not only by what this phone may use
        names = names_apart((each, room_of(self._hass, each), shown(state.name)) for each, (_, state) in every.items())
        areas, rooms, things = ar.async_get(self._hass), {}, []
        # Doors first, so a very large home never loses one off the end
        for entity_id, (kind, state) in sorted(every.items(), key=lambda each: (each[1][0] in PLAIN, each[0])):
            if self._kind_for(phone, entity_id) != kind or not (can := self._can(kind, state)) and kind == HEATING:
                continue
            if len(things) == MOST_THINGS:
                break
            thing: dict[str, Any] = {"id": entity_id, "name": names[entity_id], "kind": kind, "state": _state(kind, state), "at": _when(state.last_reported), "can": can}
            room = room_of(self._hass, entity_id)
            if (area := areas.async_get_area(room) if room else None) and (room in rooms or len(rooms) < MOST_ROOMS):
                rooms[room] = shown(area.name, LONGEST_ROOM - 1)
                thing["room"] = room
            if kind == HEATING and (within := self._limits(state)):
                thing["limits"] = {"min": within[0], "max": within[1], "step": _step(state)}
            things.append(thing)
        triggers = [rules.TIME, rules.SUN, *([rules.HOME] if self._knows_whos_in() else [])] if AUTOMATIONS in phone.may.kinds else []
        return {"on": True, "rooms": [{"id": room, "name": name} for room, name in rooms.items()], "triggers": triggers, "things": things}

    # --- control --------------------------------------------------------------

    async def _control(self, phone: Phone, body: dict[str, Any]) -> dict[str, Any]:
        asked = body.get("do")
        if type(asked) is not list or not 1 <= len(asked) <= MOST_AT_ONCE or any(type(each) is not dict or type(each.get("thing")) is not str for each in asked):
            raise Refused("bad_message", 400)
        until, context = self._hass.loop.time() + ANSWER_WITHIN, Context()
        results: list[dict[str, Any]] = [{} for _ in asked]
        in_turn: dict[str, list[int]] = {}
        for number, each in enumerate(asked):
            in_turn.setdefault(each["thing"], []).append(number)

        async def work(numbers: list[int]) -> None:
            for number in numbers:  # two for one lamp are done one after the other
                results[number] = {"thing": shown(asked[number]["thing"], LONGEST_ID), **await self._change(phone, asked[number], context, until)}

        await asyncio.gather(*(work(numbers) for numbers in in_turn.values()))
        return {"results": results}

    async def _change(self, phone: Phone, asked: dict[str, Any], context: Context, until: float) -> dict[str, Any]:
        """One plain change. Checked here, straight before it's done, and never a door."""
        if (found := rules.change(asked)) is None:
            return _no(NOT_ALLOWED)
        thing, act, to = found
        kind, state = self._kind_for(phone, thing), self._hass.states.get(thing)
        if state is None or kind is None or not acts.is_plain(kind, act) or act not in self._can(kind, state):
            return _no(NOT_ALLOWED)
        return await self._do(kind, state, act, to, context, until)

    async def _do(self, kind: str, state: State, act: str, to: Any, context: Context, until: float) -> dict[str, Any]:
        """Do it, and wait until Home Assistant says it's so. Whoever calls this has checked
        that it may be done, with nothing waited for in between."""
        thing = state.entity_id
        if not acts.is_there(state.state) and kind != SCENE:
            return _no(UNREACHABLE)
        data: dict[str, Any] = {ATTR_ENTITY_ID: thing}
        if act == "brightness":
            data["brightness_pct"] = to
        elif act == "colour":
            data["rgb_color"] = list(to)
        elif act == "volume":
            data["volume_level"] = to / 100
        elif act == "position":
            data["position"] = to
        elif act == "temperature":
            if (within := self._limits(state)) is None:
                return _no(NOT_ALLOWED)
            data["temperature"] = to = acts.held(to, within, _step(state))
        changed = asyncio.Event()

        @callback
        def heard(_event: Event) -> None:
            changed.set()

        before, went_through = state, False
        stop = async_track_state_change_event(self._hass, [thing], heard)
        try:
            # If time runs out this is called off. A door that opened a minute after the phone
            # had said it hadn't would be worse than one that didn't
            async with asyncio.timeout_at(until):
                try:
                    await self._hass.services.async_call(*_SERVICES[(kind, act)], data, blocking=True, context=context)
                    went_through = True
                except Exception:  # noqa: BLE001  each thing fails in its own way
                    _LOGGER.debug("%s didn't do what a linked phone asked", thing)
                while went_through and act not in acts.NOTHING_TO_SEE and not self._is_so(kind, act, to, thing):
                    changed.clear()
                    if (now := self._hass.states.get(thing)) and now.state == "jammed" and now.last_updated != before.last_updated:
                        break
                    await changed.wait()
        except TimeoutError:
            pass
        finally:
            stop()
        now = self._hass.states.get(thing) or before
        if act in acts.NOTHING_TO_SEE:
            done = went_through
        else:
            # One that says it failed may have done it all the same, but only if something moved.
            # A lock that can't be reached may still say what it was an hour ago
            done = self._is_so(kind, act, to, thing) and (went_through or now.last_updated != before.last_updated)
        so = {"state": _state(kind, now), "at": _when(now.last_reported)}
        if done:
            return {"ok": True, **so}
        if not acts.is_there(now.state) and kind != SCENE:
            return _no(UNREACHABLE)
        why = JAMMED if now.state == "jammed" else OPEN if kind == ALARM and act != "disarm" and self._something_is_open(now) else FAILED
        return {**_no(why), **so}

    def _is_so(self, kind: str, act: str, to: Any, thing: str) -> bool:
        state = self._hass.states.get(thing)
        return state is not None and acts.is_so(kind, act, to, state.state, state.attributes)

    def _something_is_open(self, alarm: State) -> bool:
        """Going by the alarm's own list, or its own sensors."""
        if any(alarm.attributes.get(name) for name in ("open_sensors", "open_zones")):
            return True
        registry = er.async_get(self._hass)
        entry = registry.async_get(alarm.entity_id)
        if entry is None or entry.config_entry_id is None:
            return False
        return any(
            each.domain == "binary_sensor" and (state := self._hass.states.get(each.entity_id)) and state.state == "on"
            and state.attributes.get("device_class") in ("door", "window", "garage_door", "opening")
            for each in er.async_entries_for_config_entry(registry, entry.config_entry_id)
        )

    # --- a lock, a garage door or the alarm -----------------------------------

    def _guarded(self, phone: Phone, thing: object, act: object) -> tuple[str, State] | None:
        if not rules.is_a_thing(thing) or type(act) is not str:
            return None
        kind, state = self._kind_for(phone, thing), self._hass.states.get(thing)
        return (kind, state) if state and kind in GUARDED and act in self._can(kind, state) else None

    def _ready(self, phone: Phone, body: dict[str, Any]) -> dict[str, Any]:
        """Changes nothing. A pass for this one thing, if this phone may work it."""
        thing, act = body.get("thing"), body.get("act")
        if (found := self._guarded(phone, thing, act)) is None:
            raise Refused(NOT_ALLOWED)
        if (made := self._passes.make(phone.id, thing, act, found[0])) is None:
            raise Refused("slow_down", 429)
        return {"pass": made, "life": LIFE}

    async def _secure(self, phone: Phone, body: dict[str, Any], may: bool) -> dict[str, Any]:
        thing, act = body.get("thing"), body.get("act")
        if not may:
            self._passes.spend(phone.id)
            self._write_down(phone, thing if type(thing) is str else "", act, _no(NOT_ALLOWED), Context())
            raise Refused(NOT_ALLOWED)
        found = self._guarded(phone, thing, act)
        # Used up here, whatever else is wrong with the message, and before anything is waited for
        in_time = self._passes.use(phone.id, thing, act, found and found[0], body.get("pass"))
        if type(thing) is not str:
            raise Refused("bad_message", 400)
        context = Context()
        if found is None or body.get("checked") != "biometric" or type(body.get("checked_at")) is not str:
            result = _no(NOT_ALLOWED)
        elif not in_time:
            result = _no(EXPIRED)
        else:
            result = await self._do(*found, act, None, context, self._hass.loop.time() + ANSWER_WITHIN)
        self._write_down(phone, thing, act, result, context)
        return {"results": [{"thing": shown(thing, LONGEST_ID), **result}]}

    def _write_down(self, phone: Phone, thing: str, act: object, result: dict[str, Any], context: Context) -> None:
        """Every one that's tried, whether it worked or not. A phone chooses its own name and
        what it asks for, so neither can start a new line."""
        state = self._hass.states.get(thing)
        who, what = shown(phone.name), state.name if state else "something that isn't there"
        asked = f"asked to {_WORDS.get(act if type(act) is str else '', 'change it')}"
        came = "done" if result["ok"] else {EXPIRED: "refused, because its pass was no good", NOT_ALLOWED: "refused"}.get(result["why"], f"not done ({result['why']})")
        _LOGGER.warning("%s, a linked phone, %s: %s. %s", who, asked, shown(what), came)
        if "logbook" in self._hass.config.components:
            from homeassistant.components.logbook import async_log_entry

            async_log_entry(self._hass, who, f"{asked}: {shown(what)}. {came.capitalize()}", "inglenook", state.entity_id if state else None, context)

    # --- automations ----------------------------------------------------------

    async def _automations(self, phone: Phone, body: dict[str, Any]) -> dict[str, Any]:
        if AUTOMATIONS not in phone.may.kinds:
            raise Refused(NOT_ALLOWED)
        act = body.get("act")
        changed = self._started and self._pause_what_has_gone(phone)  # before then, much of the home isn't there yet
        mine = self._kept.get(phone.id, [])
        if act == "add":
            await self._add(phone, body.get("automation"))
        elif act in ("pause", "resume", "delete"):
            found = next((each for each in mine if each["id"] == body.get("id")), None)
            if act == "resume" and (found is None or not self._could_run(phone, found)):
                raise Refused(NOT_ALLOWED)
            if act == "delete":
                self._kept[phone.id] = [each for each in mine if each is not found]
            elif found:
                found["paused"] = act == "pause"
        elif act != "list":
            raise Refused(NOT_ALLOWED)
        if changed or act != "list":
            await self._save()
            self._plan()
        return {"automations": [_copy(each) for each in self._kept.get(phone.id, [])]}

    async def _add(self, phone: Phone, sent: Any) -> None:
        made = rules.checked(sent)
        if made is None or not self._could_run(phone, made):
            raise Refused(NOT_ALLOWED)
        mine = self._kept.setdefault(phone.id, [])
        for number, each in enumerate(mine):
            if each["id"] == made["id"]:
                if (each["when"], each["do"]) != (made["when"], made["do"]):
                    raise Refused(NOT_ALLOWED)  # an id stands for what it does
                mine[number] = made
                return
        if len(mine) >= rules.MOST:
            raise Refused(NOT_ALLOWED)
        mine.append(made)

    def _could_run(self, phone: Phone, automation: dict[str, Any]) -> bool:
        """Whether this phone may work everything in it now."""
        if automation["when"]["type"] == rules.HOME and not self._knows_whos_in():
            return False
        return all(self._may_use(phone, each) for each in automation["do"])

    def _may_use(self, phone: Phone, change: dict[str, Any]) -> bool:
        thing, act, _ = rules.change(change)
        kind, state = self._kind_for(phone, thing), self._hass.states.get(thing)
        return state is not None and kind is not None and acts.is_plain(kind, act) and act in self._can(kind, state)

    def _only_away(self, change: dict[str, Any]) -> bool:
        """Its add-on is starting again. It's still there to Home Assistant, so it hasn't gone."""
        entry = er.async_get(self._hass).async_get(change["thing"])
        return self._hass.states.get(change["thing"]) is None and entry is not None and entry.disabled_by is None

    def _pause_what_has_gone(self, phone: Phone | None, phone_id: str = "") -> bool:
        """Anything using what this phone may no longer work. True if any were."""
        changed = False
        for each in self._kept.get(phone.id if phone else phone_id, []):
            if each["paused"]:
                continue
            may = phone is not None and _may_anything(phone) and AUTOMATIONS in phone.may.kinds
            still = may and (each["when"]["type"] != rules.HOME or bool(self._people())) and all(self._only_away(one) or self._may_use(phone, one) for one in each["do"])
            if not still:
                each["paused"] = changed = True
        return changed

    async def _tidy(self) -> None:
        if not self._started or self._closed:
            return
        # One that isn't known is left as it is, and isn't run: the phones may not have been told yet
        if any([self._pause_what_has_gone(phone) for phone in self._phones.values()]):
            await self._save()
        self._plan()

    async def _save(self) -> None:
        if not self._closed:
            await self._store.async_save(self._kept)

    # --- when they run --------------------------------------------------------

    def _sun(self, event: str, day: date) -> datetime | None:
        try:
            return get_astral_event_date(self._hass, event, day)
        except ValueError:
            return None

    @callback
    def _plan(self) -> None:
        """Work out what's due next, and wait for that."""
        if self._timer:
            self._timer()
            self._timer = None
        if not self._started or self._closed:
            return
        now, zone = dt_util.utcnow(), dt_util.get_default_time_zone()
        self._due = {
            (phone, each["id"]): due
            for phone in self._phones
            for each in self._kept.get(phone, [])
            if not each["paused"] and (due := rules.next_time(each["when"], now, zone, self._sun))
        }
        if self._due or self._kept:
            self._timer = async_track_point_in_utc_time(self._hass, self._time_is_up, min([*self._due.values(), now + _LOOK_AGAIN]))

    async def _time_is_up(self, _now: datetime) -> None:
        self._timer = None
        now = dt_util.utcnow()
        due = [key for key, at in self._due.items() if rules.in_time(at, now)]
        self._plan()  # for the next, before any of these are waited for
        await self._run(due)

    @callback
    def _clock_changed(self, _event: Event) -> None:
        self._plan()

    async def _run(self, which: Collection[tuple[str, str]]) -> None:
        """Everything is checked again as it's done. One that uses something this phone may no
        longer work is paused, and none of it is done."""
        paused, waiting = False, []
        for phone_id, automation in which:
            phone = self._phones.get(phone_id)
            if phone is None:
                continue
            paused |= self._pause_what_has_gone(phone)
            each = next((each for each in self._kept.get(phone_id, []) if each["id"] == automation), None)
            if each and not each["paused"]:
                waiting.append(self._run_one(phone, _copy(each)))
        if paused:
            await self._save()
            self._plan()
        await asyncio.gather(*waiting)

    async def _run_one(self, phone: Phone, automation: dict[str, Any]) -> None:
        done = await self._control(phone, {"do": automation["do"]})
        if wrong := [each["thing"] for each in done["results"] if not each["ok"]]:
            _LOGGER.info("An automation from a linked phone couldn't change %s", ", ".join(wrong))

    # --- who's in -------------------------------------------------------------

    def _people(self) -> list[str]:
        """The ones an administrator has picked. None, until they do."""
        return [each for each in self._entry.options.get(CONF_PHONES, {}).get(CONF_PHONES_WHO_COUNTS, []) if each.startswith("person.")]

    def _knows_whos_in(self) -> bool:
        """Every one of them has something that says where they are."""
        people = [self._hass.states.get(each) for each in self._people()]
        return bool(people) and all(state is not None and state.attributes.get("device_trackers") for state in people)

    def _whos_in(self) -> list[str]:
        now, out = dt_util.utcnow(), []
        for each in self._people():
            state = self._hass.states.get(each)
            source = state and self._hass.states.get(state.attributes.get("source") or "")
            heard = now - (source or state).last_reported if state else timedelta()
            out.append(rules.where(state and state.state, heard, bool(state and state.attributes.get("device_trackers"))))
        return out

    async def _somebody_moved(self, _event: Event) -> None:
        self._last_in, event = rules.turned(self._last_in, self._whos_in())
        if event:
            await self._run([(phone, each["id"]) for phone in self._phones for each in self._kept.get(phone, []) if each["when"] == {"type": rules.HOME, "event": event, "days": []}])


def _may_anything(phone: Phone) -> bool:
    """A grown-up's, said yes to, with something ticked that can be worked."""
    return phone.linked is True and phone.child is False and bool(phone.may.kinds & PLAIN or phone.may.things)


def _no(why: str) -> dict[str, Any]:
    return {"ok": False, "why": why}


def _copy(automation: dict[str, Any]) -> dict[str, Any]:
    return {**automation, "when": {**automation["when"], "days": list(automation["when"]["days"])}, "do": [dict(each) for each in automation["do"]]}


def _step(state: State) -> float:
    step = state.attributes.get("target_temp_step")
    return float(step) if type(step) in (int, float) and step > 0 else 0.5


def _state(kind: str, state: State) -> dict[str, Any]:
    """How it is, in the contract's words. What isn't known is left out."""
    if kind == SCENE:
        return {}
    if not acts.is_there(state.state):
        return {"reachable": False}
    has, out = state.attributes.get, {}
    if kind == LIGHT:
        out = {"on": state.state == "on", "brightness": acts.percent(has("brightness"), 255), "colour": _colour(has("rgb_color"))}
    elif kind == MUSIC:
        out = {"playing": state.state in ("playing", "buffering"), "volume": acts.percent(has("volume_level"), 1)}
    elif kind == HEATING:
        out = {name: round(float(value), 2) if type(value := has(attribute)) in (int, float) else None for name, attribute in (("temperature", "current_temperature"), ("target", "temperature"))}
    elif kind == BLIND:
        at = acts.percent(has("current_position"), 100)
        out = {"open": at if at is not None else {"closed": 0, "open": 100}.get(state.state)}
    elif kind == LOCK:
        out = {"secure": state.state == "locked"}
    elif kind == GARAGE:
        out = {"secure": state.state == "closed"}
    elif kind == ALARM:  # one that's counting down, or sounding, is none of these
        out = {"mode": _MODES.get(state.state)}
    return {name: value for name, value in out.items() if value is not None}


def _colour(rgb: Any) -> str | None:
    if not isinstance(rgb, list | tuple) or len(rgb) != 3 or not all(type(each) in (int, float) and 0 <= each <= 255 for each in rgb):
        return None
    return "#" + "".join(f"{round(each):02x}" for each in rgb)


__all__ = ["Control", "async_forget_automations", "choices", "kind_now"]
