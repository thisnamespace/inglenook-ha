"""Where a grown-up lets a guest in: Guests, under Family on the family screen, for somebody who's
signed in to Home Assistant. A wall screen's link can't reach any of this (links.py lists what
it can), and nor can a guest.

It opens and closes the guests' own web server (guest_door.py) along with Inglenook.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from . import guest_rules as rules
from .const import CONF_GUEST_CERTIFICATE, CONF_GUEST_HOST, CONF_GUEST_PORT, CONF_GUESTS, CONF_GUESTS_ON, DEFAULT_GUEST_PORT, DOMAIN
from .guest_door import CannotOpen, Door
from .guest_heat import HEAT, Heat
from .guests import CHANGED, CODE_LASTS, GUESTS, LONGEST_LABEL, Guests, may_let_in

_LOGGER = logging.getLogger(__name__)
_READY = f"{DOMAIN}_guests_ready"
_DOOR = f"{DOMAIN}_guest_door"
_KEPT = f"{DOMAIN}_guests_kept"
_ISSUES = ("guest_port", "guest_certificate")


async def async_open_guests(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Nothing that goes wrong here may stop the rest of Inglenook."""
    await async_close_guests(hass, entry)  # anything left from a start that failed half way
    # On whether guests are or not, since one may have left the heating up
    heat = hass.data[HEAT] = Heat(hass, entry.entry_id, entry.options)
    await heat.async_load()
    if not hass.data.get(_READY):
        hass.data[_READY] = True
        for command in (_read, _listen, _make, _forget, _answer, _remove):
            websocket_api.async_register_command(hass, command)
    settings = entry.options.get(CONF_GUESTS, {})
    trouble = None
    # Read even while guests are off, so what's kept about them still goes when their time is up
    guests = hass.data[_KEPT] = Guests(hass, entry.entry_id)
    await guests.async_load()
    if settings.get(CONF_GUESTS_ON):
        hass.data[GUESTS] = guests
        door = Door(hass, entry.options, guests, heat)
        try:
            await door.async_open()
            hass.data[_DOOR] = door

            async def stopping(_event: Event) -> None:
                await door.async_close()

            entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, stopping))
        except CannotOpen as err:
            trouble = str(err)
            _LOGGER.warning("The guests' page couldn't open: %s", err.__cause__)
    for issue in _ISSUES:
        if issue == trouble:
            ir.async_create_issue(
                hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=issue,
                translation_placeholders={"port": str(settings.get(CONF_GUEST_PORT, DEFAULT_GUEST_PORT))},
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue)


async def async_close_guests(hass: HomeAssistant, entry: ConfigEntry) -> None:
    hass.data.pop(GUESTS, None)
    if guests := hass.data.pop(_KEPT, None):
        guests.async_stop()
    if door := hass.data.pop(_DOOR, None):
        # Switched off, or only starting again with a changed setting
        await door.async_close(for_good=bool(entry.disabled_by) or not entry.options.get(CONF_GUESTS, {}).get(CONF_GUESTS_ON))
    if heat := hass.data.pop(HEAT, None):
        if entry.disabled_by:  # there'd be nobody to put it back later
            await heat.async_finish()
        heat.async_stop()


async def _address(hass: HomeAssistant, settings: dict[str, Any], port: int) -> str | None:
    """Where a guest's phone should go. The number of this machine, since many phones can't
    find it by a name, unless the owner has typed one."""
    host = settings.get(CONF_GUEST_HOST)
    if not host:
        from homeassistant.components.network import async_get_source_ip

        try:
            host = await async_get_source_ip(hass)
        except Exception:  # noqa: BLE001  no network, or not set up
            return None
        if not rules.is_at_home(host):
            return None
    return f"{'https' if settings.get(CONF_GUEST_CERTIFICATE) else 'http'}://{host}:{port}/"


def _squares(words: str) -> list[str]:
    """A QR code as rows of 0 and 1, for the page to draw."""
    import pyqrcode

    return ["".join(str(each) for each in row) for row in pyqrcode.create(words, error="M").code]


# --- for a grown-up, signed in ------------------------------------------------

def _command(name: str, **more: Any) -> Any:
    return websocket_api.websocket_command({vol.Required("type"): f"inglenook/guests{name}", **{vol.Required(key): kind for key, kind in more.items()}})


def _may(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> tuple[Guests, ConfigEntry] | None:
    """Asked afresh each time, so somebody taken off the owner's list is off it at once."""
    guests = hass.data.get(GUESTS)
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if guests is None or entry is None or not may_let_in(hass, entry.options, connection.user):
        return None
    return guests, entry


def _allowed(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> tuple[Guests, ConfigEntry] | None:
    if (found := _may(hass, connection)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't let guests in")
    return found


def _now(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> dict[str, Any]:
    if (found := _may(hass, connection)) is None:
        return {"may": False}
    return {"may": True, "open": _DOOR in hass.data, "kinds": list(rules.KINDS), "most_days": rules.MOST_DAYS, "today": dt_util.now().date().isoformat(), **found[0].every()}


@_command("")
@callback
def _read(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_result(msg["id"], _now(hass, connection))


@_command("/listen")
@callback
def _listen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Who's waiting and who's in, whenever that changes."""
    if _allowed(hass, connection, msg) is None:
        return

    @callback
    def changed() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _now(hass, connection)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, CHANGED, changed)
    connection.send_result(msg["id"])
    changed()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "inglenook/guests/make",
        vol.Required("label"): vol.All(str, vol.Strip, vol.Length(min=1, max=LONGEST_LABEL)),
        vol.Required("kind"): vol.In(rules.KINDS),
        vol.Required("until"): vol.In(rules.UNTIL),
        vol.Optional("day"): vol.All(str, vol.Length(max=10)),
    }
)
@websocket_api.async_response
async def _make(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (found := _allowed(hass, connection, msg)) is None:
        return
    guests, entry = found
    door: Door | None = hass.data.get(_DOOR)
    address = await _address(hass, entry.options[CONF_GUESTS], door.port) if door and door.port else None
    if address is None:
        words = "Guests can't connect just now. Look under Repairs in Home Assistant" if door is None else "Type this machine's address in Inglenook's settings, under Guests"
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, words)
        return
    try:
        day = date.fromisoformat(msg["day"]) if msg.get("day") else None
    except ValueError:
        day = None
    if (until := rules.ends(msg["until"], dt_util.now(), day)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, f"Pick a day in the next {rules.MOST_DAYS}")
        return
    if (made := await guests.make(msg["label"], msg["kind"], until)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "There are too many guests or codes. Take one off first")
        return
    code, kept = made
    connection.send_result(
        msg["id"],
        {
            "code": f"{code[:4]}-{code[4:]}", "id": kept.id, "address": address, "until": until.isoformat(), "seconds": int(CODE_LASTS.total_seconds()),
            # After the #, where a browser keeps it to itself
            "squares": await hass.async_add_executor_job(_squares, f"{address}#{code}"),
        },
    )


@_command("/forget", code=str)
@websocket_api.async_response
async def _forget(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The code wasn't needed after all."""
    if found := _allowed(hass, connection, msg):
        await found[0].forget_code(msg["code"])
        connection.send_result(msg["id"])


@_command("/answer", request=str, yes=bool)
@websocket_api.async_response
async def _answer(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if found := _allowed(hass, connection, msg):
        if await found[0].answer(msg["request"], msg["yes"], connection.user.name or ""):
            connection.send_result(msg["id"], _now(hass, connection))
        else:
            connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "They aren't waiting any more. Make them another code")


@_command("/remove", guest=str)
@websocket_api.async_response
async def _remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if found := _allowed(hass, connection, msg):
        await found[0].remove(msg["guest"])
        connection.send_result(msg["id"], _now(hass, connection))
