"""The family's own screen: a page inside Home Assistant that any browser at home can
open. It's a corkboard while nobody is using it.

It shows only the calendars and lists the owner picked, read live and never stored. It can
tick something off one of those lists, pin a photo, run a timer and turn a recipe's steps.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from hashlib import sha256
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import (
    TrackStates,
    async_track_state_change_event,
    async_track_state_change_filtered,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .const import (
    CONF_FAMILY,
    CONF_NAME,
    CONF_SCREEN_HOOKS,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_CHORES,
    CONF_SCREEN_DAYS,
    CONF_SCREEN_LOOK,
    CONF_SCREEN_DAYS,
    CONF_SCREEN_LOOK,
    CONF_SCREEN_MEALS,
    CONF_SCREEN_ON,
    CONF_SCREEN_PINS,
    CONF_SCREEN_REST,
    CONF_SCREEN_SHOPPING,
    CONF_SCREEN_WEATHER,
    DEFAULT_SCREEN_REST,
    DOMAIN,
)
from .day import parse_events
from .household import async_skies
from .household import ask
from .persona import DEFAULT_NAME
from . import link_fridge, link_shared, phone_pins, playing, timers
from .links import PAGE_URL, Links, ScreenConnection, ScreenPage, ScreenSocket
from .pins import CannotPin, Pins
from .detectors import SOUNDING, sounding
from .planner import DAYS, coming_up, items, shown, week
from .recipes import KEEP_SECONDS, Cooking, Recipe
from .reminder_words import SNOOZE_MINUTES, on_a_screen
from .reminders import REMINDERS, RINGING
from .season import KINDS, theme
from .showing import CAMERA_CHANGED, SCREENS
from .spaces import within_reach
from .whos_home import Person, hooks

_LOGGER = logging.getLogger(__name__)

PAGE = "family-screen"
_FILES = Path(__file__).parent / "screen"
_FILES_URL = "/inglenook_screen"
_READY = f"{DOMAIN}_screen_ready"
_PINS = f"{DOMAIN}_pins"
CHANGED = f"{DOMAIN}_screen_changed"
_TURN = f"{DOMAIN}_screen_turn"
_RECIPE = f"{DOMAIN}_screen_recipe"
_COOKING = f"{DOMAIN}_cooking"
_WATCH = f"{DOMAIN}_timers"
_LINKS = f"{DOMAIN}_links"
_SAID_YES = f"{DOMAIN}_said_yes"  # who has said they may be on a hook
_AHEAD = 42  # days, for what's coming up
_OPEN_IN = f"{DOMAIN}_screens_open"  # how many screens are open in each room
THIS_SCREEN = "family-screen"  # the one for people who are signed in. A room's own id never has a - in it
_MOST_NAMED = 20


def _stamp() -> str:
    """Goes on the end of every address the page asks for, and changes when any file does.
    Without it a browser can hold on to last month's pictures after an update."""
    files = sorted(each for each in _FILES.rglob("*") if each.is_file())
    return sha256(b"".join(sha256(each.read_bytes()).digest() for each in files)).hexdigest()[:12]


async def async_open_screen(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Add the page, if the owner has switched it on."""
    if not entry.options.get(CONF_SCREEN, {}).get(CONF_SCREEN_ON):
        return
    if not await async_setup_component(hass, "panel_custom", {}):
        _LOGGER.warning("The family screen needs Home Assistant's own pages, which aren't running")
        return
    from homeassistant.components import panel_custom
    from homeassistant.components.http import StaticPathConfig

    if not hass.data.get(_READY):
        hass.data[_READY] = True
        await hass.http.async_register_static_paths([StaticPathConfig(_FILES_URL, str(_FILES), False)])
        websocket_api.async_register_command(hass, _read_board)
        commands = (_read_board, _tick, _listen, _unpin, _hide_camera, _timer, _step, _ring, _play, _cover)
        for command in (*commands[1:], _links, _hook):
            websocket_api.async_register_command(hass, command)
        age = hass.data[_READY] = await hass.async_add_executor_job(_stamp)
        hass.http.register_view(ScreenPage(_FILES_URL, age))
        hass.http.register_view(
            ScreenSocket(
                lambda: hass.data.get(_LINKS),  # gone while the screen is off
                {each._ws_command: (each, each._ws_schema) for each in commands},  # noqa: SLF001
                _photo,
                _frame,
                age,
            )
        )
        hass.http.register_view(PinView)
        hass.http.register_view(PhotoView)
    hass.data[_PINS] = Pins(hass, entry.entry_id)
    links = hass.data[_LINKS] = Links(hass, entry.entry_id)
    kept = _yes_store(hass, entry.entry_id)
    hass.data[_SAID_YES] = set((await kept.async_load() or {}).get("people", []))

    async def gone(room: str) -> None:
        await links.forget_room(room)
        async_dispatcher_send(hass, phone_pins.SCREENS_CHANGED)

    @callback
    def room_changed(event: Event) -> None:
        if event.data["action"] == "remove":
            hass.async_create_task(gone(event.data["area_id"]))

    entry.async_on_unload(hass.bus.async_listen(ar.EVENT_AREA_REGISTRY_UPDATED, room_changed))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PAGE,
        webcomponent_name="inglenook-board",
        sidebar_title="Family screen",
        sidebar_icon="mdi:bulletin-board",
        module_url=f"{_FILES_URL}/board.js?{hass.data[_READY]}",
        config={"files": _FILES_URL},
        require_admin=False,
    )


@callback
def async_close_screen(hass: HomeAssistant) -> None:
    if links := hass.data.pop(_LINKS, None):
        # They come back by themselves if the settings were only changed
        hass.async_create_task(links.close())
    from homeassistant.components import frontend

    if hass.data.get(_READY):
        frontend.async_remove_panel(hass, PAGE, warn_if_unknown=False)


def is_on(hass: HomeAssistant) -> bool:
    return _settings(hass) is not None


def is_open_in(hass: HomeAssistant, area_id: str | None) -> bool:
    return bool(area_id and hass.data.get(_OPEN_IN, {}).get(area_id))


def cooking_in(hass: HomeAssistant, area_id: str | None) -> Cooking | None:
    """The recipe up in this room, for a few hours. In memory only."""
    kept = hass.data.get(_COOKING, {})
    cooking = kept.get(area_id)
    if cooking and hass.loop.time() > cooking.until:
        kept.pop(area_id)
        return None
    return cooking


def screen_near(hass: HomeAssistant, rooms: Sequence[str]) -> str | None:
    """The nearest room with a screen open: this one, or else one it shares a space with."""
    return next((room for room in rooms if is_open_in(hass, room)), None)


def cooking_near(hass: HomeAssistant, rooms: Sequence[str]) -> tuple[str, Cooking] | None:
    """The recipe up here, or else the latest one in the space it shares."""
    found = [(room, cooking) for room in rooms if (cooking := cooking_in(hass, room))]
    if found and found[0][0] != rooms[0]:
        return max(found, key=lambda each: each[1].until)
    return found[0] if found else None


def _reach(hass: HomeAssistant, area_id: str | None) -> tuple[str, ...]:
    found = _settings(hass)
    return within_reach(area_id, found[0].options if found else {})


@callback
def async_put_up_recipe(hass: HomeAssistant, area_id: str, recipe: Recipe | None) -> None:
    """None takes it down."""
    kept = hass.data.setdefault(_COOKING, {})
    if recipe:
        kept[area_id] = Cooking(recipe, hass.loop.time() + KEEP_SECONDS)
    else:
        kept.pop(area_id, None)
    async_show_recipe(hass, area_id)


@callback
def async_show_recipe(hass: HomeAssistant, area_id: str) -> None:
    async_dispatcher_send(hass, _RECIPE, area_id)


@callback
def async_turn_page(hass: HomeAssistant, rooms: Sequence[str], page: str) -> bool:
    """Turn the nearest screen. False if none is open here or in the space it shares."""
    if (room := screen_near(hass, rooms)) is None:
        return False
    async_dispatcher_send(hass, _TURN, room, page)
    return True


def _settings(hass: HomeAssistant) -> tuple[ConfigEntry, dict[str, Any]] | None:
    """What the owner picked, or None if there's no screen."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        kept = entry.options.get(CONF_SCREEN, {})
        if kept.get(CONF_SCREEN_ON):
            return entry, kept
    return None


@websocket_api.websocket_command({vol.Required("type"): "inglenook/board"})
@websocket_api.async_response
async def _read_board(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (found := _settings(hass)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "The family screen is off")
        return
    now = await async_board(hass, found[0])
    # Only here, on the way to one screen. What async_board gives is drawn for a TV as well, and
    # that's an entity
    if theirs := phone_pins.shown_on(hass, _which(connection)):
        now["from_phones"] = theirs
    connection.send_result(msg["id"], now)


def _which(connection: Any) -> str:
    """The screen that's asking: a wall screen by its link's own room, or the one for people who
    are signed in."""
    return connection.room if isinstance(connection, ScreenConnection) else THIS_SCREEN


async def async_screens(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str] | None:
    """Every screen that has a name, by its id: the one for people who are signed in, and each room
    with a link of its own. A link is known only by its room, so two in the kitchen are one here.
    None if that can't be told just now. A child's frame isn't one of these."""
    if not entry.options.get(CONF_SCREEN, {}).get(CONF_SCREEN_ON):
        return {}
    links: Links | None = hass.data.get(_LINKS)
    if links is None:
        return None
    areas = ar.async_get(hass)
    rooms = {each["room"]: shown(area.name, 40) for each in await links.every() if (area := areas.async_get_area(each["room"]))}
    return dict([(THIS_SCREEN, "Family screen"), *rooms.items()][:_MOST_NAMED])


def _look(hass: HomeAssistant, kept: dict[str, Any], today: date, calendars: dict[str, list]) -> dict[str, Any] | None:
    if (look := kept.get(CONF_SCREEN_LOOK)) not in ("season", "framed"):
        return None
    found = theme(today, calendars, kept.get(CONF_SCREEN_DAYS, KINDS), country=hass.config.country, south=hass.config.latitude < 0)
    if look == "framed":
        # Its first box is already called This week
        found |= {"framed": True, "title": "Our week" if found["title"] == "This week" else found["title"]}
    return found


def picked(entry: ConfigEntry) -> list[str]:
    """Every calendar and list on the board."""
    kept = entry.options.get(CONF_SCREEN, {})
    return [
        each
        for key in (CONF_SCREEN_CALENDARS, CONF_SCREEN_MEALS, CONF_SCREEN_CHORES, CONF_SCREEN_SHOPPING)
        for each in kept.get(key, [])
    ] + ([kept[CONF_SCREEN_WEATHER]] if kept.get(CONF_SCREEN_WEATHER) else [])


async def async_photos(hass: HomeAssistant, pins: list[dict[str, Any]], most: int) -> list[tuple[dict[str, Any], bytes]]:
    """The first few pinned photos that are there, each with what it's called, for the
    picture of the week."""
    paths = [(pin, await hass.data[_PINS].photo(pin["id"])) for pin in pins]

    def read() -> list[tuple[dict[str, Any], bytes]]:
        return [(pin, path.read_bytes()) for pin, path in paths if path and path.is_file()][:most]

    return await hass.async_add_executor_job(read)


def _everyone(entry: ConfigEntry, calendars: dict[str, list]) -> list[str]:
    """Whose calendars are on the board, always in the same order so each keeps a colour. Only the
    family, if the owner has said who that is, or a calendar of bank holidays would get a face."""
    family = {name.strip().casefold() for name in entry.options.get(CONF_FAMILY, [])}
    return [name for name in calendars if name and (not family or name.strip().casefold() in family)]


async def async_board(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Everything on the board, read now and stored nowhere."""
    kept = entry.options.get(CONF_SCREEN, {})
    today = dt_util.now().date()
    calendars, unread, look = {}, False, kept.get(CONF_SCREEN_LOOK)
    ahead = _AHEAD if look == "framed" else DAYS
    # All at once, so one slow calendar doesn't hold up the rest
    theirs, menus = kept.get(CONF_SCREEN_CALENDARS, []), kept.get(CONF_SCREEN_MEALS, [])
    read = await asyncio.gather(*(_events(hass, each, today, ahead) for each in (*theirs, *menus)))
    for entity_id, events in zip(theirs, read, strict=False):
        unread = unread or events is None
        calendars[_name(hass, entity_id)] = [*calendars.get(_name(hass, entity_id), []), *(events or [])]
    shared = link_shared.shared(hass, today)  # and what the family's phones have put on the fridge
    for name, event in shared.events:
        calendars.setdefault(name, []).append(event)
    meals = shared.with_meals([meal for found in read[len(theirs):] for meal in found or []])
    days, skies = week(today, calendars, meals), await async_skies(hass, kept.get(CONF_SCREEN_WEATHER))
    for day in days:
        day["sky"] = skies.get(day["date"])
    link_fridge.with_uses(days, shared.meals)
    return {
        "name": entry.options.get(CONF_NAME, DEFAULT_NAME),
        "days": days,
        "everyone": _everyone(entry, calendars),
        "unread": unread,
        "has_meals": bool(kept.get(CONF_SCREEN_MEALS)) or shared.has_meals,
        "chores": shared.with_lists("chores", await asyncio.gather(*(_list(hass, each) for each in kept.get(CONF_SCREEN_CHORES, [])))),
        "shopping": shared.with_lists("shopping", await asyncio.gather(*(_list(hass, each) for each in kept.get(CONF_SCREEN_SHOPPING, [])))),
        # Somebody's phone hasn't sent anything for two days. The page only says that some of
        # this may be out of date, because a quiet phone could say who's away
        "quiet": shared.quiet,
        "pins": await hass.data[_PINS].showing(today) if kept.get(CONF_SCREEN_PINS) else None,
        # A picture along the top that goes with the week, in place of the corkboard
        "look": _look(hass, kept, today, calendars),
        "soon": coming_up(today, calendars) if look == "framed" else [],
        # Never in the picture for a TV, which would still say it after they'd gone out
        "hooks": hooks(_people(hass, kept), days[0]["events"], dt_util.now()) if look == "framed" else [],
        "rest_after": int(kept.get(CONF_SCREEN_REST, DEFAULT_SCREEN_REST)) * 60,
    }


def _yes_store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.hooks", private=True)


async def async_forget_hooks(hass: HomeAssistant, entry_id: str) -> None:
    hass.data.pop(_SAID_YES, None)
    await _yes_store(hass, entry_id).async_remove()


def _people(hass: HomeAssistant, kept: dict[str, Any]) -> list[Person]:
    """Everyone the owner picked who may be shown. Somebody with a sign-in says yes for
    themselves, so nobody can be put on a hook by another grown-up."""
    out = []
    for each in kept.get(CONF_SCREEN_HOOKS, []):
        if (state := hass.states.get(each)) is None:
            continue
        signs_in = bool(state.attributes.get("user_id"))
        if signs_in and each not in hass.data.get(_SAID_YES, ()):
            continue
        phone = hass.states.get(state.attributes.get("source") or "")
        out.append(Person(state.name, state.state, signs_in, (phone or state).last_reported))
    return out


@websocket_api.websocket_command({vol.Required("type"): "inglenook/board/hook", vol.Optional("on"): bool})
@websocket_api.async_response
async def _hook(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Whether the person asking is on a hook, and their own yes or no. Nobody else's."""
    found = _settings(hass)
    picked_here = found[1].get(CONF_SCREEN_HOOKS, []) if found and found[1].get(CONF_SCREEN_LOOK) == "framed" else []
    me = next(
        (each for each in picked_here if (state := hass.states.get(each)) and state.attributes.get("user_id") == connection.user.id), None
    )
    said_yes: set[str] = hass.data.setdefault(_SAID_YES, set())
    if "on" in msg and me and found:
        (said_yes.add if msg["on"] else said_yes.discard)(me)
        await _yes_store(hass, found[0].entry_id).async_save({"people": sorted(said_yes)})
        async_dispatcher_send(hass, CHANGED)
    connection.send_result(msg["id"], {"on": me in said_yes if me else None})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/tick",
        vol.Required("list"): str,
        vol.Required("uid"): str,
        vol.Required("done"): bool,
    }
)
@websocket_api.async_response
async def _tick(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tick something off, or put it back. Only on a list the owner picked."""
    found = _settings(hass)
    kept = found[1] if found else {}
    if (ticked := await link_shared.async_tick(hass, msg["list"], msg["uid"], msg["done"]) if found else None) is not None:
        if ticked:
            connection.send_result(msg["id"])
        else:
            connection.send_error(msg["id"], websocket_api.ERR_UNKNOWN_ERROR, "That didn't work")
        return
    if msg["list"] not in [*kept.get(CONF_SCREEN_CHORES, []), *kept.get(CONF_SCREEN_SHOPPING, [])]:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "That list isn't on the screen")
        return
    try:
        await hass.services.async_call(
            "todo",
            "update_item",
            {
                "entity_id": msg["list"],
                "item": msg["uid"],
                "status": "completed" if msg["done"] else "needs_action",
            },
            blocking=True,
        )
    except Exception:  # noqa: BLE001  each kind of list fails in its own way
        connection.send_error(msg["id"], websocket_api.ERR_UNKNOWN_ERROR, "That didn't work")
        return
    connection.send_result(msg["id"])
    if link_shared.shared(hass, dt_util.now().date()).lists:  # it may be on somebody's phone as well
        there = await ask(hass, "todo", "get_items", msg["list"], status=["needs_action", "completed"])
        if same := next((each for each in (there or {}).get("items", ()) if each.get("uid") == msg["uid"]), None):
            kind = "chores" if msg["list"] in kept.get(CONF_SCREEN_CHORES, []) else "shopping"
            await link_shared.async_tick_alike(hass, kind, same["summary"], msg["done"])


@websocket_api.websocket_command(
    {vol.Required("type"): "inglenook/board/listen", vol.Optional("room"): vol.Any(str, None)}
)
@callback
def _listen(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Hear about a change made on another screen, and what's asked for in this room.

    It starts with how everything is now, what isn't there included. A screen that was
    away can't know that a timer has finished or a camera has closed unless it's told."""
    room, open_in = msg.get("room"), hass.data.setdefault(_OPEN_IN, {})

    @callback
    def say(**what: Any) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], what))

    @callback  # needed on each, or Home Assistant calls it from another thread
    def changed() -> None:
        say(changed=True)

    @callback
    def turn(area_id: str, page: str) -> None:
        if area_id == room:
            say(page=page)

    def its_camera() -> dict[str, Any]:
        return {"camera": _camera_in(hass, room)}

    def its_recipe() -> dict[str, Any]:
        cooking = cooking_in(hass, room)
        return {
            "recipe": cooking and cooking.recipe.as_dict(), "step": cooking.step if cooking else 0,
            "keep": cooking.until - hass.loop.time() if cooking else 0,
        }

    def its_timers(now: list[timers.Timer], done: list[timers.Timer]) -> dict[str, Any]:
        near = _reach(hass, room)

        def one(timer: timers.Timer) -> dict[str, Any]:
            # Worth interrupting this screen for, or only worth listing
            here = not room or not timer.area_id or timer.area_id in near
            return {**timer.as_dict(hass), "here": here}

        return {"timers": [one(t) for t in now], "done": [one(t) for t in done]}

    @callback
    def camera(area_id: str) -> None:
        if area_id == room:
            say(**its_camera())

    @callback
    def recipe(area_id: str) -> None:
        if area_id == room:
            say(**its_recipe())

    @callback
    def ringing(area_id: str) -> None:
        if area_id in _reach(hass, room):
            say(ringing=_ringing_in(hass, room))

    @callback
    def timing(now: list[timers.Timer], done: list[timers.Timer]) -> None:
        say(**its_timers(now, done))

    @callback
    def alerts() -> None:
        say(alerts=sounding(hass))

    def its_playing() -> dict[str, Any]:
        found = _settings(hass)
        return {"playing": playing.playing(hass, found[0].options, room) if found else []}

    shown = its_playing()

    @callback
    def played(_now: Any = None) -> None:
        # A player reports how far it's got every few seconds, and that isn't worth saying
        nonlocal shown
        if (now := its_playing()) != shown:
            shown = now
            say(**now)

    if (watch := hass.data.get(_WATCH)) is None:
        watch = hass.data[_WATCH] = timers.Watch(hass)
    stops = [
        async_dispatcher_connect(hass, _RECIPE, recipe),
        async_dispatcher_connect(hass, RINGING, ringing),
        watch.listen(timing),
        async_dispatcher_connect(hass, CHANGED, changed),
        async_dispatcher_connect(hass, _TURN, turn),
        async_dispatcher_connect(hass, CAMERA_CHANGED, camera),
        async_dispatcher_connect(hass, SOUNDING, alerts),
        async_track_state_change_filtered(hass, TrackStates(False, set(), {"media_player"}), played).async_remove,
        async_track_time_interval(hass, played, timedelta(minutes=1)),  # one that's been paused too long
    ]
    if isinstance(connection, ScreenConnection) and (found := _settings(hass)):
        # It can't see Home Assistant's own list of what has changed
        @callback
        def one_changed(_event: Event) -> None:
            changed()

        stops.append(async_track_state_change_event(hass, picked(found[0]), one_changed))
    if (found := _settings(hass)) and (people := found[1].get(CONF_SCREEN_HOOKS)):
        @callback
        def came_or_went(event: Event) -> None:
            # Not every time a phone says how far it has got
            before, after = event.data["old_state"], event.data["new_state"]
            if (before and before.state) != (after and after.state):
                changed()

        stops.append(async_track_state_change_event(hass, people, came_or_went))
    if room:
        open_in[room] = open_in.get(room, 0) + 1

    @callback
    def stop() -> None:
        for each in stops:
            each()
        if room:
            open_in[room] -= 1

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    here = {**its_camera(), **its_recipe(), "ringing": _ringing_in(hass, room)} if room else {}
    say(alerts=sounding(hass), **its_timers(timers.running(hass), []), **shown, **here)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/play",
        vol.Required("player"): str,
        vol.Required("do"): vol.In(playing.DOES),
        vol.Optional("volume"): vol.All(int, vol.Range(min=0, max=100)),
        vol.Optional("other"): str,
        vol.Optional("room"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def _play(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """A button on the record player or the remote."""
    found = _settings(hass)
    options = found[0].options if found else {}
    if await playing.async_do(
        hass, options, msg.get("room"), msg["player"], msg["do"], msg.get("volume"), msg.get("other")
    ):
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "That didn't work")


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/cover",
        vol.Required("player"): str,
        vol.Optional("room"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def _cover(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    found = _settings(hass)
    options = found[0].options if found else {}
    connection.send_result(msg["id"], await playing.async_cover(hass, options, msg.get("room"), msg["player"]))


def _ringing_in(hass: HomeAssistant, room: str) -> dict[str, str] | None:
    """The alarm or reminder going off here, in words for the screen."""
    kept = hass.data.get(REMINDERS)
    if (now := kept.ringing_near(_reach(hass, room)) if kept else None) is None:
        return None
    return {"kind": now.item.kind, "words": on_a_screen(now.item.kind, now.item.what, now.item.who, now.item.at)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/ring",
        vol.Required("room"): str,
        vol.Required("do"): vol.In(["stop", "snooze"]),
    }
)
@websocket_api.async_response
async def _ring(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stop what's ringing in this room by touch, or have it ring again shortly."""
    kept = hass.data.get(REMINDERS)
    if now := kept.ringing_near(_reach(hass, msg["room"])) if kept else None:
        await (kept.stop(now) if msg["do"] == "stop" else kept.snooze(now, SNOOZE_MINUTES))
    connection.send_result(msg["id"])


def has_pins(hass: HomeAssistant) -> bool:
    return _pins(hass) is not None


async def _frame(hass: HomeAssistant, room: str) -> bytes | None:
    """One picture from the camera that's up in this room, and no other. A screen with a
    link asks for these one at a time, so it never holds a key to the camera, and there's
    nothing left to use once the camera is closed or the link is taken back."""
    if (camera := _camera_in(hass, room)) is None:
        return None
    from homeassistant.components.camera import async_get_image

    try:
        return (await async_get_image(hass, camera, timeout=5, width=1280)).content
    except Exception:  # noqa: BLE001  each camera fails in its own way
        return None


def _camera_in(hass: HomeAssistant, room: str) -> str | None:
    return next(
        (shown for screens in hass.data[SCREENS].values() if (shown := screens.on_screen(room))), None
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "inglenook/board/hide_camera", vol.Required("room"): str}
)
@websocket_api.async_response
async def _hide_camera(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Close it by touch. A camera is only ever opened by asking in the room."""
    for screens in hass.data[SCREENS].values():
        await screens.hide(msg["room"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "inglenook/board/unpin", vol.Required("pin"): str}
)
@websocket_api.async_response
async def _unpin(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (pins := _pins(hass)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Pinning is off")
        return
    await pins.remove(msg["pin"])
    async_dispatcher_send(hass, CHANGED)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/timer",
        vol.Required("do"): vol.In(["start", "pause", "go", "add", "cancel"]),
        vol.Optional("timer"): str,
        vol.Optional("owner"): str,
        vol.Optional("seconds"): vol.All(int, vol.Range(min=1, max=timers.LONGEST)),
        vol.Optional("name", default=""): vol.All(str, vol.Length(max=200)),
        vol.Optional("room"): vol.Any(str, None),
    }
)
@websocket_api.async_response
async def _timer(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Start a timer by touch, or change one that's running."""
    if not is_on(hass):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "The family screen is off")
        return
    if msg["do"] == "start":
        done = await timers.async_start(hass, msg.get("seconds", 0), msg["name"], msg.get("room"))
    else:
        done = await timers.async_change(hass, msg.get("owner", ""), msg.get("timer", ""), msg["do"])
    if done:
        connection.send_result(msg["id"], {"timer": done if msg["do"] == "start" else msg.get("timer")})
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "That didn't work")


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/step",
        vol.Required("room"): str,
        vol.Required("step"): vol.Any(None, vol.All(int, vol.Range(min=0))),  # None takes it down
    }
)
@callback
def _step(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Turned by touch, so "next step" carries on from the same place."""
    if msg["step"] is None:
        async_put_up_recipe(hass, msg["room"], None)
    elif cooking := cooking_in(hass, msg["room"]):
        cooking.step = min(msg["step"], len(cooking.recipe.steps) - 1)
        async_show_recipe(hass, msg["room"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/board/links",
        vol.Required("do"): vol.In(["list", "make", "remove"]),
        vol.Optional("room"): vol.All(str, vol.Length(min=1, max=200)),
        vol.Optional("link"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _links(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Links for screens that aren't signed in (links.py). Only an administrator may."""
    links: Links | None = hass.data.get(_LINKS)
    if links is None or not is_on(hass):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "The family screen is off")
        return
    made = None
    if msg["do"] == "make":
        if not ar.async_get(hass).async_get_area(msg.get("room", "")):
            connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Pick its room first")
            return
        if (made := await links.make(msg["room"])) is None:
            connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "There are too many. Take one back first")
            return
    elif msg["do"] == "remove":
        await links.remove(msg.get("link", ""))
        async_dispatcher_send(hass, phone_pins.SCREENS_CHANGED)
    connection.send_result(msg["id"], {"links": await links.every(), "path": made and f"{PAGE_URL}#{made}"})


async def _photo(hass: HomeAssistant, pin: str, screen: str) -> Path | None:
    """One that was pinned at home, or one from a phone if it's for this screen."""
    pins = _pins(hass)
    path = (await pins.photo(pin) if pins else None) or (phone_pins.file_on(hass, pin, screen) if is_on(hass) else None)
    return path if path and await hass.async_add_executor_job(path.is_file) else None


def _pins(hass: HomeAssistant) -> Pins | None:
    found = _settings(hass)
    return hass.data[_PINS] if found and found[1].get(CONF_SCREEN_PINS) else None


class PinView(HomeAssistantView):
    """Pin a photo. Home Assistant checks who is asking first."""

    url = "/api/inglenook/pins"
    name = "api:inglenook:pins"

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        if (pins := _pins(hass)) is None:
            return self.json_message("Pinning is off", 404)
        try:
            form = await request.post()
            photo, day = form.get("photo"), form.get("day")
            if not isinstance(photo, web.FileField):
                raise CannotPin("Choose a photo first.")
            raw = await hass.async_add_executor_job(photo.file.read)
            when = date.fromisoformat(str(day)) if day else None
            await pins.add(raw, str(form.get("title") or ""), when, dt_util.now().date())
        except (CannotPin, web.HTTPRequestEntityTooLarge) as err:
            words = str(err) if isinstance(err, CannotPin) else "That photo is too big."
            return self.json_message(words, 400)
        except ValueError:
            return self.json_message("That date doesn't look right.", 400)
        async_dispatcher_send(hass, CHANGED)
        return self.json({"ok": True})


class PhotoView(HomeAssistantView):
    """One pinned photo, for someone signed in."""

    url = "/api/inglenook/pins/{pin}"
    name = "api:inglenook:pin"

    async def get(self, request: web.Request, pin: str) -> web.StreamResponse:
        if (path := await _photo(request.app["hass"], pin, THIS_SCREEN)) is None:
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "private, no-store"})


async def _events(hass: HomeAssistant, entity_id: str, today: date, ahead: int = DAYS) -> list | None:
    start = dt_util.start_of_local_day(today)
    end = dt_util.start_of_local_day(today + timedelta(days=ahead))
    found = await ask(
        hass, "calendar", "get_events", entity_id,
        start_date_time=start.isoformat(), end_date_time=end.isoformat(),
    )
    return None if found is None else parse_events(found["events"], dt_util.as_local)


async def _list(hass: HomeAssistant, entity_id: str) -> dict[str, Any]:
    found = await ask(hass, "todo", "get_items", entity_id, status=["needs_action"])
    return {
        "id": entity_id,
        "name": _name(hass, entity_id),
        "items": None if found is None else items(found["items"]),
    }


def _name(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return state.name if state else ""
