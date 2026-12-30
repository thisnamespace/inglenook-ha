"""A family screen that isn't signed in to Home Assistant.

Any Home Assistant sign-in can control everything, locks included. A tablet on the wall
that's signed in is a few taps from the front door, whoever is standing there. So a screen
can have a link of its own instead. It reaches the board and the few things on it, which
are listed below, and nothing else in Home Assistant.

- The key in the link is random and long. Only a fingerprint of it is kept here, so the
  link is shown once and can't be read back out of a backup.
- It belongs to one room, whatever the page asks for.
- It works on the home network only.
- The owner can take one back, and an open screen closes at once.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
from collections.abc import Callable, Mapping
from ipaddress import ip_address
from typing import Any
from uuid import uuid4

from aiohttp import WSMsgType, web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.network import is_local

_LOGGER = logging.getLogger(__name__)

PAGE_URL = "/inglenook/screen"
MOST_LINKS = 20
MOST_OPEN, MOST_EACH, MOST_WAITING = 40, 3, 10
CLOSED, NOT_KNOWN, FULL = 4001, 4003, 4008  # why, for the page to say
_SAY_WHO_WITHIN = 10
_MOST_BYTES = 16 * 1024

# Everything a link may do. Each is one of the board's own commands
MAY = frozenset(
    f"inglenook/board{what}" for what in ("", "/tick", "/listen", "/timer", "/step", "/hide_camera", "/ring", "/play", "/cover")
)
_GOES_BY_ROOM = frozenset(f"inglenook/board/{what}" for what in ("listen", "timer", "step", "hide_camera", "ring", "play", "cover"))
_PHOTO, _FRAME, _LISTEN = "inglenook/board/photo", "inglenook/board/frame", "inglenook/board/listen"


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.links", private=True)


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class Links:
    """The links the owner has made, and the screens using them now."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = _store(hass, entry_id)
        self._links: dict[str, dict[str, str]] | None = None
        self._open: dict[web.WebSocketResponse, str] = {}
        self.waiting = 0  # connected, and not yet said who they are

    async def _load(self) -> dict[str, dict[str, str]]:
        if self._links is None:
            self._links = await self._store.async_load() or {}
        return self._links

    async def make(self, room: str) -> str | None:
        """A new key, or None if there are too many already."""
        links = await self._load()
        if len(links) >= MOST_LINKS:
            return None
        key = secrets.token_urlsafe(32)
        links[uuid4().hex] = {"key": fingerprint(key), "room": room, "made": dt_util.now().date().isoformat()}
        await self._store.async_save(links)
        return key

    async def every(self) -> list[dict[str, Any]]:
        return [
            {"id": each, "room": link["room"], "made": link["made"], "open": each in self._open.values()}
            for each, link in (await self._load()).items()
        ]

    async def find(self, key: str) -> tuple[str, str] | None:
        """Its id and its room."""
        given = fingerprint(key)
        for each, link in (await self._load()).items():
            if secrets.compare_digest(link["key"], given):
                return each, link["room"]
        return None

    async def remove(self, link: str) -> None:
        links = await self._load()
        if links.pop(link, None):
            await self._store.async_save(links)
        await self.close(link)

    def opened(self, socket: web.WebSocketResponse, link: str) -> bool:
        """One link can't take every place, or a tablet in a loop would shut out the rest."""
        if len(self._open) >= MOST_OPEN or list(self._open.values()).count(link) >= MOST_EACH:
            return False
        self._open[socket] = link
        return True

    def closed(self, socket: web.WebSocketResponse) -> None:
        self._open.pop(socket, None)

    async def close(self, link: str | None = None) -> None:
        """Close the screens using this link, or every one."""
        for socket, uses in list(self._open.items()):
            if link in (None, uses):
                await socket.close(code=CLOSED, message=b"closed")

    async def forget_room(self, room: str) -> None:
        """A room that has gone takes its links with it."""
        for link in [each for each, kept in (await self._load()).items() if kept["room"] == room]:
            await self.remove(link)


async def async_forget_links(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()


class ScreenConnection:
    """Stands in for one of Home Assistant's own connections, so the board's commands work
    as they are. It has no user, so a command that needed one would fail."""

    user = None

    def __init__(self, hass: HomeAssistant, send: Callable[[dict[str, Any]], None], room: str) -> None:
        self._hass, self._send = hass, send
        self.room = room  # its link's own, whatever the page asks for
        self.subscriptions: dict[int, Callable[[], Any]] = {}
        self.last_id = 0

    @callback
    def send_message(self, message: dict[str, Any]) -> None:
        camera = (message.get("event") or {}).get("camera")
        if camera and (state := self._hass.states.get(camera)):
            # Its name and nothing more. Home Assistant's own key to a camera works from
            # anywhere, for minutes after the camera is closed
            message = {**message, "event": {**message["event"], "camera_state": {"friendly_name": state.name}}}
        self._send(message)

    @callback
    def send_result(self, msg_id: int, result: Any = None) -> None:
        self._send({"id": msg_id, "type": "result", "success": True, "result": result})

    @callback
    def send_error(self, msg_id: int, code: str, message: str, *_: Any, **__: Any) -> None:
        self._send({"id": msg_id, "type": "result", "success": False, "error": {"code": code, "message": message}})

    @callback
    def async_handle_exception(self, msg: Mapping[str, Any], err: Exception) -> None:
        _LOGGER.debug("A screen asked for something that failed", exc_info=err)
        self.send_error(msg["id"], "failed", "That didn't work")

    def stop(self) -> None:
        for stop in self.subscriptions.values():
            stop()
        self.subscriptions.clear()


class ScreenPage(HomeAssistantView):
    """The page itself. There's nothing private in it: the key is after the #, which a
    browser never sends."""

    url = PAGE_URL
    name = "inglenook:screen"
    requires_auth = False

    def __init__(self, files: str, age: str) -> None:
        self._page = _PAGE.replace("FILES", files).replace("AGE", age)

    async def get(self, request: web.Request) -> web.Response:
        return web.Response(
            text=self._page,
            content_type="text/html",
            headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
                    "img-src 'self' blob:; connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
                ),
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Family screen</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><meta name="apple-mobile-web-app-title" content="Family screen">
<link rel="icon" href="FILES/real/pin-red.webp?AGE"><link rel="stylesheet" href="FILES/wall.css?AGE"></head>
<body><div class="told"><h1>Family screen</h1><p>One moment. If this doesn&rsquo;t change, this browser is too old to show it.
It needs Safari 16, Chrome 105 or Firefox 110, or anything newer.</p></div>
<script type="module" src="FILES/wall.js?AGE"></script></body></html>
"""


class ScreenSocket(HomeAssistantView):
    """What the page talks to."""

    url = "/api/inglenook/screen"
    name = "api:inglenook:screen"
    requires_auth = False

    def __init__(self, links: Callable[[], Links | None], commands: Mapping[str, tuple], photo: Callable, frame: Callable, age: str) -> None:
        self._links, self._photo, self._frame, self._age = links, photo, frame, age
        self._commands = {name: found for name, found in commands.items() if name in MAY}

    async def get(self, request: web.Request) -> web.StreamResponse:
        hass, links = request.app["hass"], self._links()
        if links is None or not at_home(hass, request):
            return web.Response(status=404)
        if links.waiting >= MOST_WAITING:
            return web.Response(status=503)
        links.waiting += 1
        still_waiting = True
        socket = web.WebSocketResponse(heartbeat=30, max_msg_size=_MOST_BYTES)
        waiting: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        connection = sending = None
        try:
            await socket.prepare(request)
            first = await socket.receive(timeout=_SAY_WHO_WITHIN)
            said = _read(first.data) if first.type is WSMsgType.TEXT else None
            key = said.get("key") if said else None
            found = await links.find(key) if isinstance(key, str) else None
            if found is None:
                await asyncio.sleep(1)
                await socket.close(code=NOT_KNOWN, message=b"not known")
                return socket
            links.waiting, still_waiting = links.waiting - 1, False
            if not links.opened(socket, found[0]):
                await socket.close(code=FULL, message=b"full")
                return socket
            room = found[1]

            @callback
            def send(message: dict[str, Any]) -> None:
                try:
                    waiting.put_nowait(message)
                except asyncio.QueueFull:  # it has stopped listening, so let it start again
                    hass.async_create_background_task(socket.close(), "inglenook screen close")

            async def pass_on() -> None:
                while True:
                    message = await waiting.get()
                    await socket.send_str(json.dumps(message, default=str))

            sending = hass.async_create_background_task(pass_on(), "inglenook screen")
            connection = ScreenConnection(hass, send, room)
            send({"type": "ready", "room": room, "age": self._age})  # so an old page knows to load again
            async for message in socket:
                if message.type is not WSMsgType.TEXT:
                    break
                await self._do(hass, connection, room, _read(message.data))
        except TimeoutError:
            await socket.close()
        finally:
            links.waiting -= still_waiting
            links.closed(socket)
            if connection:
                connection.stop()
            if sending:
                sending.cancel()
        return socket

    async def _do(self, hass: HomeAssistant, connection: ScreenConnection, room: str, msg: dict | None) -> None:
        if msg is None or type(msg.get("id")) is not int:
            return
        if msg["id"] <= connection.last_id:
            # Home Assistant's own rule. An id used twice would lose hold of what it opened
            connection.send_error(msg["id"], "id_reuse", "Each message needs a higher id")
            return
        connection.last_id = msg["id"]
        kind = msg.get("type")
        if kind == "stop":
            subscription = msg.get("subscription")
            if type(subscription) is int and (stop := connection.subscriptions.pop(subscription, None)):
                stop()
            return
        if kind == _LISTEN:
            connection.stop()  # once is enough for one screen
        if kind == _PHOTO:
            path = await self._photo(hass, str(msg.get("pin")), room)
            raw = await hass.async_add_executor_job(path.read_bytes) if path else None
            connection.send_result(msg["id"], raw and base64.b64encode(raw).decode())
            return
        if kind == _FRAME:
            raw = await self._frame(hass, room)
            connection.send_result(msg["id"], raw and base64.b64encode(raw).decode())
            return
        if kind not in self._commands:
            connection.send_error(msg["id"], "not_allowed", "This screen can't do that")
            return
        handler, schema = self._commands[kind]
        if kind in _GOES_BY_ROOM:
            msg = {**msg, "room": room}  # its own, whatever it said
        try:
            handler(hass, connection, msg if schema is False else schema(msg))
        except Exception as err:  # noqa: BLE001  a bad message, most likely
            connection.async_handle_exception(msg, err)


def _read(raw: str) -> dict[str, Any] | None:
    try:
        said = json.loads(raw)
    except ValueError:
        return None
    return said if isinstance(said, dict) else None


def at_home(hass: HomeAssistant, request: web.Request) -> bool:
    if is_cloud_connection(hass):  # it comes from this machine, by way of the internet
        return False
    try:
        return is_local(ip_address(request.remote or ""))
    except ValueError:
        return False
