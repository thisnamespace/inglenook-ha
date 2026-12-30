"""Company logos, for the phones to show beside bills. Home gets them, so the phones don't have
to go to each company themselves, and no logo has to come with Inglenook.

**The set.** A phone always sends the app's whole list and collects the whole set, so home learns
nothing about where anybody spends. Home gets each one slowly, and again when it's three months
old. They're kept in the folder for things that can be fetched again, which a backup leaves out.

**One that isn't on the list** does say where somebody spends. Home gets it, answers and forgets:
it isn't kept, logged or shown. All that's remembered is how many there were in the last hour.
"""
from __future__ import annotations

import asyncio
import json
import shutil
from collections import deque
from collections.abc import Collection
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import link_seal as seal, logo_rules as rules
from .link_message import BAD, SLOW_DOWN, a_number, refused
from .logo_fetch import Fetcher

BETWEEN, SETTLE = 15, 60  # seconds from one site to the next, and to let Home Assistant start
GOOD_FOR, TRY_AGAIN, MOST_TRIES = 90 * 86400, 86400, 3
MOST_FOUND, MOST_AN_HOUR = 10, 100
FIND_WITHIN = 10
MOST_PAGE = 190 * 1024  # of a page's own text, well inside what a message may hold


def _folder(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.cache_path(f"inglenook_logos_{entry_id}"))


def _name(site: str) -> str:
    return f"{sha256(site.encode()).hexdigest()[:32]}.png"


class Logos:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass, self._entry, self._at = hass, entry, _folder(hass, entry.entry_id)
        self._lists: dict[str, list[list[str]]] = {}  # each phone's, since two may have different versions of the app
        self._tried: dict[str, dict[str, Any]] = {}  # each site: when, whether there's a picture, and how many tries failed
        self._writing, self._closed = asyncio.Lock(), False
        self._working: asyncio.Task[None] | None = None
        self._lately: deque[float] = deque(maxlen=MOST_AN_HOUR)

    async def async_load(self) -> None:
        kept = await self._hass.async_add_executor_job(_read, self._at)
        self._lists, self._tried = kept.get("lists", {}), kept.get("tried", {})
        self._work()

    async def async_close(self) -> None:
        """Once this returns, nothing more is fetched or written."""
        self._closed = True
        if self._working:
            self._working.cancel()
            with suppress(asyncio.CancelledError):
                await self._working
        async with self._writing:
            pass

    async def only(self, phones: Collection[str]) -> None:
        """The phones that may ask. Another's list goes, with every picture that only it wanted."""
        if self._lists.keys() - set(phones):
            self._lists = {phone: each for phone, each in self._lists.items() if phone in phones}
            await self._tidy()

    # --- a message --------------------------------------------------------------

    async def answer(self, phone: str, body: dict[str, Any]) -> dict[str, Any]:
        asked = [each for each in ("list", "from", "find") if each in body]
        if len(asked) != 1:
            raise refused(BAD)
        if asked == ["find"]:
            return await self._find(body["find"])
        if asked == ["list"]:
            try:
                its = rules.a_list(body["list"])
            except ValueError as err:
                raise refused(BAD) from err
            if its != self._lists.get(phone):
                self._lists[phone] = its
                await self._tidy()
            self._work()
            return self._so_far(phone)
        if not a_number(body["from"]):
            raise refused(BAD)
        self._work()  # some may be three months old
        return await self._page(phone, body["from"])

    def _so_far(self, phone: str) -> dict[str, Any]:
        its = self._lists.get(phone, [])
        return {"ready": sum(self._has(site) for _, site in its), "of": len(its)}

    def _has(self, site: str) -> bool:
        return bool(self._tried.get(site, {}).get("has"))

    async def _page(self, phone: str, start: int) -> dict[str, Any]:
        """From one place in the phone's list, as many as fit. The ones that aren't here yet are
        passed over, and it asks again another day."""
        its, out, size = self._lists.get(phone, []), [], 0
        for place, (name, site) in enumerate(its[start:], start):
            if not self._has(site) or (raw := await self._hass.async_add_executor_job(_picture, self._at, site)) is None:
                continue
            each = {"id": name, "png": seal.to_text(raw)}
            size += len(each["png"]) + len(name) + 30
            if size > MOST_PAGE:
                return {"logos": out, "next": place, **self._so_far(phone)}
            out.append(each)
        return {"logos": out, **self._so_far(phone)}

    async def _find(self, asked: Any) -> dict[str, Any]:
        if not isinstance(asked, list) or len(asked) > MOST_FOUND:
            raise refused(BAD)
        sites = {each: site for each in asked if (site := rules.a_site(each))}
        found = {site: await self._hass.async_add_executor_job(_picture, self._at, site) for site in set(sites.values()) if self._has(site)}
        if wanted := [site for site in dict.fromkeys(sites.values()) if not found.get(site)]:
            now = monotonic()
            while self._lately and now - self._lately[0] > 3600:
                self._lately.popleft()
            if len(self._lately) + len(wanted) > MOST_AN_HOUR:
                raise refused(SLOW_DOWN)
            self._lately.extend([now] * len(wanted))
            async with Fetcher(self._hass) as fetcher:
                getting = {site: asyncio.ensure_future(fetcher.logo(site)) for site in wanted}
                try:
                    await asyncio.wait(getting.values(), timeout=FIND_WITHIN)
                    found |= {site: each.result() for site, each in getting.items() if each.done()}
                finally:
                    for each in getting.values():
                        each.cancel()
                    await asyncio.gather(*getting.values(), return_exceptions=True)
        return {"logos": [{"id": each, "png": seal.to_text(raw)} for each, site in sites.items() if (raw := found.get(site))]}

    # --- getting the set, a little at a time --------------------------------------

    def _due(self) -> str | None:
        now = dt_util.utcnow().timestamp()
        for site in dict.fromkeys(site for its in self._lists.values() for _, site in its):
            tried = self._tried.get(site)
            if tried is None or now - tried["at"] > (TRY_AGAIN if 0 < tried["failed"] < MOST_TRIES else GOOD_FOR) or now < tried["at"]:
                return site
        return None

    def _work(self) -> None:
        if not self._closed and (self._working is None or self._working.done()) and self._due():
            self._working = self._entry.async_create_background_task(self._hass, self._get_them(), "Company logos")

    async def _get_them(self) -> None:
        await asyncio.sleep(SETTLE)
        async with Fetcher(self._hass) as fetcher:
            while site := self._due():
                drawn, before = await fetcher.logo(site), self._tried.get(site, {})
                async with self._writing:
                    # An old one is better than none, so it's only ever replaced by a new one
                    self._tried[site] = {"at": dt_util.utcnow().timestamp(), "has": bool(drawn) or bool(before.get("has")), "failed": 0 if drawn else before.get("failed", 0) % MOST_TRIES + 1}
                    if self._wanted(site):
                        self._tried[site]["has"] &= await self._hass.async_add_executor_job(_write, self._at, self._kept(), site, drawn)
                    else:  # a phone changed its mind meanwhile
                        del self._tried[site]
                await asyncio.sleep(BETWEEN)

    def _wanted(self, site: str) -> bool:
        return any(site == each for its in self._lists.values() for _, each in its)

    def _kept(self) -> str:
        """Written out here and not where it's saved, since a phone could change it meanwhile."""
        return json.dumps({"lists": self._lists, "tried": self._tried})

    async def _tidy(self) -> None:
        async with self._writing:
            if self._closed:
                return
            gone = [site for site in self._tried if not self._wanted(site)]
            for site in gone:
                del self._tried[site]
            await self._hass.async_add_executor_job(_forget, self._at, self._kept() if self._lists else "", gone)


def _read(at: Path) -> dict[str, Any]:
    """Nothing here is worth stopping for. If it's gone or broken, the phones send their lists again."""
    try:
        kept = json.loads((at / "list.json").read_text("utf-8"))
        lists = {phone: [[str(its), str(site)] for its, site in each] for phone, each in kept["lists"].items()}
        return {"lists": lists, "tried": {site: {"at": float(each["at"]), "has": bool(each["has"]), "failed": int(each["failed"])} for site, each in kept["tried"].items()}}
    except Exception:  # noqa: BLE001  whatever's wrong with it, it mustn't stop Inglenook starting
        return {}


def _picture(at: Path, site: str) -> bytes | None:
    try:
        return (at / _name(site)).read_bytes()
    except OSError:
        return None


def _write(at: Path, kept: str, site: str | None = None, drawn: bytes | None = None) -> bool:
    try:
        at.mkdir(mode=0o700, parents=True, exist_ok=True)
        if site and drawn:
            (at / _name(site)).write_bytes(drawn)
        (at / "list.new").write_text(kept, "utf-8")
        (at / "list.new").replace(at / "list.json")
        return True
    except OSError:  # a full disk. They're only logos
        return False


def _forget(at: Path, kept: str, gone: list[str]) -> None:
    if not kept:
        shutil.rmtree(at, ignore_errors=True)
        return
    for site in gone:
        with suppress(OSError):
            (at / _name(site)).unlink(missing_ok=True)
    _write(at, kept)


async def async_forget_logos(hass: HomeAssistant, entry_id: str) -> None:
    await hass.async_add_executor_job(lambda: shutil.rmtree(_folder(hass, entry_id), ignore_errors=True))
