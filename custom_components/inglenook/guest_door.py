"""The guests' own front door: a small web server on a port of its own.

Home Assistant's pages are on another port, sign-in and all. So a router can let a guest
network reach this port and nothing else, and what's here is only this:

- the guest's page, and its two files
- one socket, that the page talks over

Any other address gets a plain 404, whatever Home Assistant has there. Nothing leads from here
to Home Assistant's own pages.

It turns away anybody who isn't on the home's network before a word has been said, or anything
is encrypted, and never believes a header about where somebody is. It's only on IPv4, because a home's IPv6 addresses
can often be reached from the internet.
"""
from __future__ import annotations

import asyncio
import json
import logging
import ssl
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import WSCloseCode, WSMsgType, web
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import TrackStates, async_call_later, async_track_state_change_event, async_track_state_change_filtered, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import guest_page, guest_rules as rules
from .const import (
    CONF_GUEST_CALENDARS,
    CONF_GUEST_CERTIFICATE,
    CONF_GUEST_CERTIFICATE_KEY,
    CONF_GUEST_HOST,
    CONF_GUEST_MINUTES,
    CONF_GUEST_PORT,
    CONF_GUESTS,
    CONF_SCREEN,
    CONF_SCREEN_MEALS,
    DEFAULT_GUEST_PORT,
)
from .guest_heat import Heat
from .guests import NO, WAITING, YES, Guests, Knock

_LOGGER = logging.getLogger(__name__)

# Why a page was closed, for it to say
ENDED, NOT_KNOWN, FULL, REFUSED, BAD_CODE, OFF = 4001, 4003, 4008, 4010, 4011, 4013
# Places on the port. A stranger is anyone with no key that's been said yes to, and no request
# waiting. They can't have every place, and the one that has said nothing longest makes room
MOST_CONNECTED, MOST_STRANGERS, MOST_EACH, MOST_PAGES = 64, 32, 12, 3
MOST_UNSAID, MOST_UNSAID_EACH = 24, 3  # connected, and not yet said who they are
_MOST_COMING, _EVERY = 60, 10.0  # connections from one address, in so many seconds
_SAY_WHO_WITHIN, _SAY_SOMETHING_WITHIN = 10, 10
_MOST_BYTES = 2048
_MOST_ASKED, _IN = 40, 10.0  # things asked for, in so many seconds
_SOON = 0.3  # so a room of lights going off is said once
_FILES = Path(__file__).parent / "guest"
_SERVED = {"/": ("page.html", "text/html"), "/guest.js": ("guest.js", "text/javascript"), "/guest.css": ("guest.css", "text/css")}
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; connect-src 'self' ws: wss:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "Server": "guests",  # and not which version of what
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex",
}


_ANSWERS = {"keepalive_timeout": _SAY_SOMETHING_WITHIN, "lingering_time": 1, "max_line_size": 2048, "max_field_size": 4096, "max_headers": 64, "access_log": None}


class CannotOpen(Exception):
    """With which of the two it was: the port, or the certificate."""


async def _own_addresses(hass: HomeAssistant) -> set[str]:
    from homeassistant.components.network import async_get_adapters

    try:
        return {each["address"] for adapter in await async_get_adapters(hass) for each in adapter["ipv4"]}
    except Exception:  # noqa: BLE001  not set up. The one a phone comes in on is still known
        return set()


def _here(transport: asyncio.BaseTransport | None) -> str:
    """Which of this machine's own addresses it came in on."""
    found = transport.get_extra_info("sockname") if transport else None
    return str(found[0]) if found else ""


def _address(transport: asyncio.BaseTransport | None) -> str:
    """Where the connection itself comes from. Nothing a phone says is asked."""
    found = transport.get_extra_info("peername") if transport else None
    return str(found[0]) if found else ""


class _Handler(web.RequestHandler):
    """The web server's own, but with nothing to say to nonsense."""

    __slots__ = ()

    def handle_error(self, request: web.BaseRequest, status: int = 500, exc: BaseException | None = None, message: str | None = None) -> web.StreamResponse:
        if status >= 500:
            _LOGGER.error("Something went wrong with the guests' page", exc_info=exc)
        reply = web.Response(status=status, headers=_HEADERS)
        reply.force_close()
        return reply


class _Holding(asyncio.Protocol):
    """Keeps what a phone says in the moment between being encrypted and being listened to."""

    def __init__(self) -> None:
        self.said: list[bytes] = []
        self.gone = False

    def data_received(self, data: bytes) -> None:
        self.said.append(data)

    def connection_lost(self, _exc: Exception | None) -> None:
        self.gone = True


class _Gate(asyncio.Protocol):
    """Decides about each connection before anything on it is read, or encrypted."""

    def __init__(self, door: Door, server: web.Server, secure: ssl.SSLContext | None) -> None:
        self._door, self._server, self._secure = door, server, secure

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        if not self._door.admit(transport):
            transport.abort()  # type: ignore[attr-defined]
        elif self._secure:
            transport.pause_reading()  # type: ignore[attr-defined]  # until there's something to read it with
            self._door.shaking.add(transport)
            self._door.hass.async_create_background_task(self._shake_hands(transport), "inglenook guest certificate")
        else:
            self._begin(transport)

    async def _shake_hands(self, transport: Any) -> None:
        holding = _Holding()
        try:
            secured = await self._door.hass.loop.start_tls(
                transport, holding, self._secure, server_side=True, ssl_handshake_timeout=_SAY_SOMETHING_WITHIN  # type: ignore[arg-type]
            )
        except (OSError, asyncio.CancelledError):  # ssl's own are among these. It has gone, or isn't speaking https
            transport.abort()
            return
        finally:
            self._door.shaking.discard(transport)
        if secured is None or holding.gone:
            return
        handler = self._begin(secured)
        for each in holding.said:
            handler.data_received(each)

    def _begin(self, transport: Any) -> web.RequestHandler:
        handler = _Handler(self._server, loop=self._door.hass.loop, **_ANSWERS)
        transport.set_protocol(handler)
        handler.connection_made(transport)
        return handler


@dataclass
class _Place:
    transport: Any
    address: str
    known: bool


class Door:
    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any], guests: Guests, heat: Heat) -> None:
        self.hass = self._hass = hass
        self._options, self._guests, self._heat = options, guests, heat
        self._own: set[str] = set()  # this machine's addresses
        self.shaking: set[asyncio.BaseTransport] = set()  # being encrypted
        self._places: dict[Any, _Place] = {}  # by the far end's address and port, oldest first
        self._coming: dict[str, int] = {}
        self._coming_since = 0.0
        self._files: dict[str, tuple[bytes, str]] = {}
        self._runner: web.AppRunner | None = None
        self._server: asyncio.Server | None = None
        self._lines: set[_Line] = set()
        self._unsaid: list[str] = []  # an address each

    @callback
    def admit(self, transport: Any) -> bool:
        address = _address(transport)
        if not rules.is_at_home(address) or rules.is_this_machine(address, _here(transport), self._own):
            return False
        now = self._hass.loop.time()
        if now - self._coming_since > _EVERY:
            self._coming, self._coming_since = {}, now
        self._coming[address] = self._coming.get(address, 0) + 1
        self._places = {far: each for far, each in self._places.items() if not each.transport.is_closing()}
        there = self._places.values()
        if self._coming[address] > _MOST_COMING or len(there) >= MOST_CONNECTED or sum(each.address == address for each in there) >= MOST_EACH:
            return False
        if not (known := self._guests.knows(address)):
            strangers = [each for each in there if not each.known]
            if len(strangers) >= MOST_STRANGERS:
                strangers[0].transport.abort()
        self._places[transport.get_extra_info("peername")] = _Place(transport, address, known)
        return True

    @callback
    def _is_known(self, request: web.Request) -> None:
        """Whoever this is has a key or a grown-up to answer them, so they keep their place."""
        if place := self._places.get(request.transport.get_extra_info("peername") if request.transport else None):
            place.known = True

    async def async_open(self) -> None:
        settings = self._options.get(CONF_GUESTS, {})
        certificate, key = settings.get(CONF_GUEST_CERTIFICATE), settings.get(CONF_GUEST_CERTIFICATE_KEY)

        def read() -> ssl.SSLContext | None:
            self._files = {path: ((_FILES / name).read_bytes(), kind) for path, (name, kind) in _SERVED.items()}
            if not certificate:
                return None
            context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            context.load_cert_chain(certificate, key or None)
            return context

        try:
            secure = await self._hass.async_add_executor_job(read)
        except (OSError, ValueError) as err:  # ssl's own errors are among these
            # Never without it. The owner was told it would be encrypted
            raise CannotOpen("guest_certificate") from err
        self._own = await _own_addresses(self._hass)
        app = web.Application(client_max_size=_MOST_BYTES, middlewares=[self._only_this])
        app.router.add_get("/socket", self._socket)
        for path in _SERVED:
            app.router.add_get(path, self._file)
        app.on_response_prepare.append(_say_little)
        self._runner = web.AppRunner(
            app, handle_signals=False, shutdown_timeout=2, **_ANSWERS)
        await self._runner.setup()
        server = self._runner.server
        assert server is not None
        try:
            self._server = await self._hass.loop.create_server(
                lambda: _Gate(self, server, secure), "0.0.0.0", settings.get(CONF_GUEST_PORT, DEFAULT_GUEST_PORT), backlog=32, reuse_address=True  # noqa: S104
            )
        except (OSError, OverflowError) as err:
            await self.async_close()
            raise CannotOpen("guest_port") from err

    @property
    def port(self) -> int | None:
        return self._server.sockets[0].getsockname()[1] if self._server and self._server.sockets else None

    async def async_close(self, for_good: bool = False) -> None:
        if self._server:
            self._server.close()
            self._server = None
        for line in self._lines:
            # Not "ended". They come back by themselves if only a setting was changed
            line.leave(OFF if for_good else WSCloseCode.GOING_AWAY)
        for transport in self.shaking:
            transport.abort()  # type: ignore[attr-defined]
        try:
            async with asyncio.timeout(3):
                await asyncio.gather(*(line.over.wait() for line in list(self._lines)))
        except TimeoutError:
            pass  # one that isn't listening is cut off below
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    @web.middleware
    async def _only_this(self, request: web.Request, handler: Callable[[web.Request], Awaitable[web.StreamResponse]]) -> web.StreamResponse:
        """The gate has already looked at the connection. This looks at what's on it."""
        address, here, typed = _address(request.transport), _here(request.transport), self._options.get(CONF_GUESTS, {}).get(CONF_GUEST_HOST)
        if not rules.is_at_home(address) or rules.was_passed_on(request.headers) or not rules.is_the_right_name(request.host, here, typed):
            reply: web.StreamResponse = web.Response(status=404)
        else:
            try:
                reply = await handler(request)
            except web.HTTPException as err:  # one with no words of the web server's own
                reply = web.Response(status=err.status)
        if not isinstance(reply, web.WebSocketResponse):
            reply.force_close()  # one each, or thousands could be asked for down one connection
        return reply

    async def _file(self, request: web.Request) -> web.Response:
        raw, kind = self._files[request.path]
        return web.Response(body=raw, content_type=kind, charset="utf-8")

    async def _socket(self, request: web.Request) -> web.StreamResponse:
        # Another site open in the same browser can start one of these, and says which it is
        if urlsplit(request.headers.get("Origin", "")).netloc.lower() != request.host.lower():
            return web.Response(status=403)
        address = _address(request.transport)
        if len(self._unsaid) >= MOST_UNSAID or self._unsaid.count(address) >= MOST_UNSAID_EACH:
            return web.Response(status=503)
        line = _Line(web.WebSocketResponse(heartbeat=30, max_msg_size=_MOST_BYTES, compress=False, autoping=False), self._hass.loop.create_future())
        self._lines.add(line)
        self._unsaid.append(address)
        try:
            try:
                await line.socket.prepare(request)
                first = await line.socket.receive(timeout=_SAY_WHO_WITHIN)
            finally:
                self._unsaid.remove(address)
            said = (_read(first.data) if first.type is WSMsgType.TEXT else None) or {}
            talk = self._hass.async_create_background_task(self._welcome(line, said, address, lambda: self._is_known(request)), "inglenook guest")
            try:
                await asyncio.wait({talk, line.left}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                talk.cancel()
            (went,) = await asyncio.gather(talk, return_exceptions=True)  # it was reading, and only one may at a time
            if isinstance(went, Exception):
                _LOGGER.error("Something went wrong with a guest's page", exc_info=went)
            if line.left.done():
                await line.close(line.left.result())
        except TimeoutError:
            await line.close(WSCloseCode.POLICY_VIOLATION)
        finally:
            self._lines.discard(line)
            line.over.set()
        return line.socket

    async def _welcome(self, line: _Line, said: dict[str, Any], address: str, known: Callable[[], None]) -> None:
        guests = self._guests
        if "ticket" in said and (knock := guests.waiting(said["ticket"], address)):
            known()
            await self._wait(line, knock)
        elif "code" in said:
            if (made := await guests.knock(said["code"], address)) is None:
                await asyncio.sleep(1)
                line.leave(BAD_CODE)
                return
            known()
            await line.send({"type": "ticket", "ticket": made[1]})
            await self._wait(line, made[0])
        elif (guest := guests.find(said.get("key"))) is None:
            await asyncio.sleep(1)
            line.leave(NOT_KNOWN)
        elif guests.guest(guest, address) is None:
            if (made := await guests.somewhere_else(guest, address)) is None:
                line.leave(REFUSED)
                return
            known()
            await line.send({"type": "ticket", "ticket": made[1]})
            await self._wait(line, made[0])
        elif guests.pages(guest) >= MOST_PAGES:
            line.leave(FULL)
        else:
            known()
            await self._stay(line, guest, address)

    async def _wait(self, line: _Line, knock: Knock) -> None:
        """Until a grown-up has said yes or no, or the phone has gone. It has nothing to say
        meanwhile, so one that does is closed."""
        if knock.said in (WAITING, YES):
            await line.send({"type": "waiting", "number": knock.number, "again": bool(knock.guest)})
        answered = self._hass.async_create_background_task(knock.answered.wait(), "inglenook guest waiting")
        gone = self._hass.async_create_background_task(line.until_gone(), "inglenook guest gone")
        try:
            await asyncio.wait({answered, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            answered.cancel()
            gone.cancel()
        await asyncio.gather(gone, return_exceptions=True)
        if line.socket.closed or knock.said == WAITING:
            line.leave(WSCloseCode.POLICY_VIOLATION)
            return
        if knock.said == YES and (key := await self._guests.collect(knock)) is not None:
            await line.send({"type": "yes", **({"key": key} if key else {})})
            line.leave(WSCloseCode.OK)
        else:
            line.leave(REFUSED if knock.said == NO else BAD_CODE)

    async def _stay(self, line: _Line, guest: str, address: str) -> None:
        hass, guests = self._hass, self._guests
        if (known := guests.guest(guest, address)) is None:
            return

        @callback
        def close(moved: bool = False) -> None:
            page.async_stop()  # so nothing more is said while it closes
            line.leave(REFUSED if moved else ENDED)

        @callback
        def still_theirs() -> bool:
            """Asked before anything is said or done. A clock that has been put right can be
            past the end before anything has noticed."""
            if guests.guest(guest, address) is None:
                close()
                return False
            return True

        page = _Page(hass, self._options, self._heat, known, line.send, still_theirs)

        await guests.opened(guest, close)
        asked: list[float] = []
        try:
            await page.async_start()
            while True:
                message = await line.socket.receive()
                if message.type not in (WSMsgType.TEXT, WSMsgType.PING, WSMsgType.PONG) or not still_theirs():
                    break
                now = hass.loop.time()
                asked = [*(each for each in asked if each > now - _IN), now]
                if len(asked) > _MOST_ASKED:  # no person is this quick
                    line.leave(WSCloseCode.POLICY_VIOLATION)
                    break
                if message.type is WSMsgType.PING:
                    await line.socket.pong(message.data)
                said = _read(message.data) if message.type is WSMsgType.TEXT else None
                if said is None or type(said.get("n")) is not int:
                    continue
                done = await guest_page.async_do(hass, self._options, known["kind"], self._heat, said)
                await line.send({"type": "done", "n": said["n"], "done": bool(done)})
                if done is False:
                    await page.async_again()
        finally:
            page.async_stop()
            await guests.closed(close)


class _Line:
    """One phone's connection. Whoever wants it closed says so here, and what's reading it
    does the closing, or a phone could be cut off before it had been told why."""

    def __init__(self, socket: web.WebSocketResponse, left: asyncio.Future[int]) -> None:
        self.socket, self.left, self.over = socket, left, asyncio.Event()

    @callback
    def leave(self, why: int) -> None:
        if not self.left.done():
            self.left.set_result(why)

    async def send(self, what: dict[str, Any]) -> None:
        try:
            async with asyncio.timeout(10):  # a phone that has stopped listening
                await self.socket.send_str(json.dumps(what, default=str))
        except (ConnectionError, RuntimeError, TimeoutError):
            self.leave(WSCloseCode.GOING_AWAY)

    async def close(self, why: int) -> None:
        try:
            async with asyncio.timeout(2):
                await self.socket.close(code=why, message=b"")
        except (ConnectionError, RuntimeError, TimeoutError):
            pass

    async def until_gone(self) -> None:
        """Or has said something. A browser answers a ping twice a minute, and nothing more."""
        since, pongs = asyncio.get_running_loop().time(), 0
        while (await self.socket.receive()).type is WSMsgType.PONG:
            pongs += 1
            if pongs > 5 + (asyncio.get_running_loop().time() - since) / 10:
                return


class _Page:
    """Keeps one open page up to date."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any], heat: Heat, guest: Mapping[str, Any], send: Callable[[dict[str, Any]], Awaitable[None]], still_theirs: Callable[[], bool]) -> None:
        self._hass, self._options, self._heat, self._guest, self._send, self._still_theirs = hass, options, heat, guest, send, still_theirs
        self._stops: list[Callable[[], None]] = []
        self._soon: Callable[[], None] | None = None
        self._said: dict[str, Any] = {}
        self._stopped = False

    async def async_start(self) -> None:
        kind, hass = self._guest["kind"], self._hass
        hello = {
            "type": "hello", "label": self._guest["label"], "until": self._guest["until"], "ask": self._guest["by"], "zone": hass.config.time_zone,
            "now": dt_util.utcnow().isoformat(), "minutes": self._options.get(CONF_GUESTS, {}).get(CONF_GUEST_MINUTES, rules.MINUTES),
            **guest_page.typed(hass, self._options, kind),
        }
        await self._send(hello)
        await self._live()
        await self._day()
        if self._stopped:
            return
        calendars = [*self._options.get(CONF_GUESTS, {}).get(CONF_GUEST_CALENDARS, []), *self._options.get(CONF_SCREEN, {}).get(CONF_SCREEN_MEALS, [])]
        self._stops = [
            async_track_state_change_filtered(hass, TrackStates(False, set(), {"light", "media_player", "climate"}), self._changed).async_remove,
            async_track_time_interval(hass, self._every_so_often, timedelta(minutes=2)),
            *([async_track_state_change_event(hass, calendars, self._new_day)] if calendars else []),
        ]

    @callback
    def async_stop(self) -> None:
        self._stopped = True
        for stop in [*self._stops, *([self._soon] if self._soon else [])]:
            stop()
        self._stops, self._soon = [], None

    @callback
    def _changed(self, _event: Event) -> None:
        if self._soon is None:

            async def now(_now: datetime) -> None:
                self._soon = None
                await self._live()

            self._soon = async_call_later(self._hass, _SOON, now)

    async def _new_day(self, _event: Event) -> None:
        await self._day()

    async def _every_so_often(self, _now: datetime) -> None:
        await self._live()
        await self._day()

    async def async_again(self) -> None:
        """Something didn't work, so what the phone shows may be wrong."""
        self._said.pop("live", None)
        await self._live()

    async def _live(self) -> None:
        await self._tell("live", guest_page.live(self._hass, self._options, self._guest["kind"], self._heat))

    async def _day(self) -> None:
        await self._tell("day", await guest_page.day(self._hass, self._options, self._guest["kind"]))

    async def _tell(self, what: str, found: dict[str, Any]) -> None:
        if not self._stopped and self._still_theirs() and self._said.get(what) != found:
            self._said[what] = found
            await self._send({"type": what, **found})


async def _say_little(_request: web.Request, response: web.StreamResponse) -> None:
    response.headers.update(_HEADERS)


def _read(raw: str) -> dict[str, Any] | None:
    try:
        said = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return said if isinstance(said, dict) else None
