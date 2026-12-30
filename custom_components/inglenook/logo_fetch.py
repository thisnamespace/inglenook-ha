"""Getting one company's logo from its own website. logo_rules.py says where this may go.

The name is looked up here, every address it has must be a public one, and the connection goes to
the address that was looked at. Asking again to connect would let a name answer with one address
first and the router's next. Nothing about a site is ever logged: for some of them it's where
somebody has spent money.
"""
from __future__ import annotations

import asyncio
import socket
from dataclasses import dataclass, field
from types import TracebackType
from typing import Self
from urllib.parse import urljoin

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from homeassistant.core import HomeAssistant
from homeassistant.util.ssl import client_context

from . import logo_rules as rules

WITHIN = 8  # seconds, for one site
_MOST_PAGE, _MOST_MOVES = 256 * 1024, 4
# No name of ours, so a company isn't told what this family runs at home
_SAYS = {"User-Agent": "Mozilla/5.0 (compatible; icon)", "Accept": "text/html,image/png,image/*;q=0.8", "Accept-Encoding": "identity"}


class _OnlyPublic(AbstractResolver):
    async def resolve(self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_UNSPEC) -> list[ResolveResult]:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM, family=family, flags=socket.AI_ADDRCONFIG)
        if not found or not all(rules.is_public(at[0]) for *_, at in found):
            raise OSError("not a public address")
        return [ResolveResult(hostname=host, host=at[0], port=at[1], family=kind, proto=proto, flags=socket.AI_NUMERICHOST) for kind, _, proto, _, at in found]

    async def close(self) -> None:
        """Nothing is held open."""


@dataclass
class _Left:
    """How much more may come from this site."""

    bytes: int = field(default=rules.MOST_FETCHED)


class Fetcher:
    """Use it for a few and close it. It keeps no cookies and nothing about where it's been."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._web = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=_OnlyPublic(), use_dns_cache=False, force_close=True, ssl=client_context(), limit=10),
            cookie_jar=aiohttp.DummyCookieJar(), headers=_SAYS, auto_decompress=False, trust_env=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, _kind: type[BaseException] | None, _error: BaseException | None, _trace: TracebackType | None) -> None:
        await self._web.close()

    async def logo(self, site: str) -> bytes | None:
        """A small PNG, or None for any reason at all."""
        try:
            async with asyncio.timeout(WITHIN):
                return await self._logo(site)
        except Exception:  # noqa: BLE001  said to nobody, since the error would name the site
            return None

    async def _logo(self, site: str) -> bytes | None:
        left = _Left()
        at, page = await self._get(f"https://{site}/", site, left, _MOST_PAGE)
        for url in await self._hass.async_add_executor_job(rules.icons, page or b"", at, site):
            _, raw = await self._get(url, site, left, left.bytes)
            if raw and (drawn := await self._hass.async_add_executor_job(rules.draw, raw)):
                return drawn
        return None

    async def _get(self, url: str, site: str, left: _Left, most: int) -> tuple[str, bytes | None]:
        """Where it ended up, and what was there. Each move is looked at before it's followed."""
        for _ in range(_MOST_MOVES + 1):
            if not rules.is_on(url, site):
                break
            try:
                async with self._web.get(url, allow_redirects=False) as reply:
                    if reply.status in (301, 302, 303, 307, 308) and (to := reply.headers.get("Location")):
                        url = urljoin(url, to)
                        continue
                    if reply.status != 200 or reply.headers.get("Content-Encoding", "identity") != "identity":
                        break  # a little that unpacks to a lot
                    return url, await _some(reply, left, most)
            except (aiohttp.ClientError, OSError, ValueError):
                break
        return (url if rules.is_on(url, site) else f"https://{site}/"), None


async def _some(reply: aiohttp.ClientResponse, left: _Left, most: int) -> bytes:
    """Of a page, the top will do. A picture with some of it missing can't be drawn, so it isn't used."""
    out = bytearray()
    async for part in reply.content.iter_chunked(16 * 1024):
        out += part
        left.bytes -= len(part)
        if len(out) > most or left.bytes < 0:
            return bytes(out[:most])
    return bytes(out)
