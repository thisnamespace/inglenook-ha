"""The family's own screen: a page inside Home Assistant that any browser at home can
open. It's a corkboard while nobody is using it.

It shows only the calendars and lists the owner picked, read live and never stored. The
one thing it can change is ticking something off one of those lists.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .const import (
    CONF_NAME,
    CONF_SCREEN,
    CONF_SCREEN_CALENDARS,
    CONF_SCREEN_CHORES,
    CONF_SCREEN_MEALS,
    CONF_SCREEN_ON,
    CONF_SCREEN_REST,
    CONF_SCREEN_SHOPPING,
    DEFAULT_SCREEN_REST,
    DOMAIN,
)
from .day import parse_events
from .household import ask
from .persona import DEFAULT_NAME
from .planner import DAYS, items, week

_LOGGER = logging.getLogger(__name__)

PAGE = "family-screen"
_FILES = Path(__file__).parent / "screen"
_FILES_URL = "/inglenook_screen"
_READY = f"{DOMAIN}_screen_ready"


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
        websocket_api.async_register_command(hass, _tick)
    script = _FILES / "board.js"
    age = await hass.async_add_executor_job(lambda: int(script.stat().st_mtime))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PAGE,
        webcomponent_name="inglenook-board",
        sidebar_title="Family screen",
        sidebar_icon="mdi:bulletin-board",
        module_url=f"{_FILES_URL}/board.js?{age}",
        config={"files": _FILES_URL},
        require_admin=False,
    )


@callback
def async_close_screen(hass: HomeAssistant) -> None:
    from homeassistant.components import frontend

    if hass.data.get(_READY):
        frontend.async_remove_panel(hass, PAGE, warn_if_unknown=False)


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
    entry, kept = found
    today = dt_util.now().date()
    calendars, unread = {}, False
    for entity_id in kept.get(CONF_SCREEN_CALENDARS, []):
        events = await _events(hass, entity_id, today)
        unread = unread or events is None
        calendars[_name(hass, entity_id)] = [*calendars.get(_name(hass, entity_id), []), *(events or [])]
    meals = []
    for entity_id in kept.get(CONF_SCREEN_MEALS, []):
        meals += await _events(hass, entity_id, today) or []
    connection.send_result(
        msg["id"],
        {
            "name": entry.options.get(CONF_NAME, DEFAULT_NAME),
            "days": week(today, calendars, meals),
            "unread": unread,
            "has_meals": bool(kept.get(CONF_SCREEN_MEALS)),
            "chores": [await _list(hass, each) for each in kept.get(CONF_SCREEN_CHORES, [])],
            "shopping": [await _list(hass, each) for each in kept.get(CONF_SCREEN_SHOPPING, [])],
            "rest_after": int(kept.get(CONF_SCREEN_REST, DEFAULT_SCREEN_REST)) * 60,
        },
    )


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


async def _events(hass: HomeAssistant, entity_id: str, today) -> list | None:
    start = dt_util.start_of_local_day(today)
    end = dt_util.start_of_local_day(today + timedelta(days=DAYS))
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
