"""Who has been let in, and how.

A grown-up who's signed in to Home Assistant makes a code. The guest's phone gives the code
and waits, with a number on its screen. The same number is shown to the grown-up, who says yes
or no. Only after a yes does the phone get a key of its own.

- Being on the Wi-Fi is never enough, and nor is a code: somebody has to say yes.
- A code works once, for ten minutes, and is kept in memory only.
- Only a fingerprint of each key is kept, so it can't be read back out of a backup.
- A key belongs to the phone's place on the network too. From anywhere else the phone has to
  wait for a grown-up again, so a key somebody overheard is little use to them.
- Everything about a guest is deleted when their time is up, or when they're taken off.
- What a guest did isn't written down. Only when their page was last open is.
"""
from __future__ import annotations

import asyncio
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import guest_rules as rules
from .const import CONF_GUEST_LET_IN, CONF_GUESTS, DOMAIN
from .links import fingerprint
from .planner import shown

GUESTS = f"{DOMAIN}_guests"
CHANGED = f"{DOMAIN}_guests_changed"  # for the grown-ups' list

MOST_GUESTS, MOST_CODES = 20, 5
CODE_LASTS = timedelta(minutes=10)
WAITS = timedelta(minutes=10)
LEFT_ALONE = timedelta(minutes=10)  # after a no
MOST_WRONG, WRONG_FOR = 5, timedelta(minutes=10)
_MOST_REMEMBERED = 200  # addresses that have had a code wrong
LONGEST_LABEL = 40

WAITING, YES, NO, GONE = "waiting", "yes", "no", "gone"


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.guests", private=True)


def may_let_in(hass: HomeAssistant, options: Mapping[str, Any], user: User | None) -> bool:
    """An administrator, or somebody the owner has picked."""
    if user is None or not user.is_active:
        return False
    if user.is_admin:
        return True
    picked = options.get(CONF_GUESTS, {}).get(CONF_GUEST_LET_IN, [])
    return any((state := hass.states.get(each)) and state.attributes.get("user_id") == user.id for each in picked)


@dataclass
class Code:
    label: str
    kind: str
    until: datetime
    lasts: datetime
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass
class Knock:
    """A phone that's waiting for a grown-up."""

    label: str
    kind: str
    until: datetime
    address: str
    lasts: datetime
    ticket: str  # its fingerprint. A phone that goes to sleep comes back with this
    guest: str | None = None  # one who has been let in before, from somewhere else
    number: str = field(default_factory=lambda: f"{secrets.randbelow(10_000):04d}")
    id: str = field(default_factory=lambda: uuid4().hex)
    said: str = WAITING
    by: str = ""
    answered: asyncio.Event = field(default_factory=asyncio.Event)


class Guests:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass, self._store = hass, _store(hass, entry_id)
        self._kept: dict[str, dict[str, Any]] = {}
        self._codes: dict[str, Code] = {}
        self._knocks: dict[str, Knock] = {}
        self._wrong: dict[str, list[datetime]] = {}
        self._refused: dict[tuple[str, str], datetime] = {}
        self._pages: dict[Callable[[bool], None], str] = {}  # each open page, by how to close it. True if it's only moved
        self._stop: Callable[[], None] | None = None

    async def async_load(self) -> None:
        self._kept = await self._store.async_load() or {}
        await self._tidy()

    @callback
    def async_stop(self) -> None:
        if self._stop:
            self._stop()
            self._stop = None
        for knock in self._knocks.values():
            knock.said = GONE
            knock.answered.set()
        self._codes, self._knocks = {}, {}

    async def _save(self) -> None:
        await self._store.async_save(self._kept)

    @callback
    def _tell(self) -> None:
        async_dispatcher_send(self._hass, CHANGED)

    async def _tidy(self) -> None:
        """Take off everybody whose time is up, and be back for the next."""
        now = dt_util.utcnow()
        self._codes = {code: each for code, each in self._codes.items() if each.lasts > now}
        for key, knock in list(self._knocks.items()):
            if knock.lasts <= now:
                self._knocks.pop(key)
                if knock.said == WAITING:
                    knock.said = GONE
                    knock.answered.set()
        self._refused = {who: until for who, until in self._refused.items() if until > now}
        if over := [guest for guest, each in self._kept.items() if _when(each["until"]) <= now]:
            for guest in over:
                self._drop(guest)
            await self._save()
        soonest = min(
            [_when(each["until"]) for each in self._kept.values()]
            + [each.lasts for each in self._codes.values()] + [each.lasts for each in self._knocks.values()],
            default=None,
        )
        if self._stop:
            self._stop()
            self._stop = None
        if soonest:
            self._stop = async_track_point_in_utc_time(self._hass, self._time_is_up, soonest)
        self._tell()

    async def _time_is_up(self, _now: datetime) -> None:
        self._stop = None
        await self._tidy()

    @callback
    def _drop(self, guest: str) -> None:
        self._kept.pop(guest, None)
        for key in [key for key, knock in self._knocks.items() if knock.guest == guest]:
            knock = self._knocks.pop(key)
            knock.said = GONE
            knock.answered.set()
        self._close_pages(guest, False)

    @callback
    def _close_pages(self, guest: str, moved: bool) -> None:
        for close, whose in list(self._pages.items()):
            if whose == guest:
                close(moved)

    # --- for a grown-up -------------------------------------------------------

    def every(self) -> dict[str, Any]:
        now = dt_util.utcnow()
        open_now = set(self._pages.values())
        return {
            "guests": [
                {"id": key, **{each: guest[each] for each in ("label", "kind", "until", "seen")}, "open": key in open_now}
                for key, guest in sorted(self._kept.items(), key=lambda each: each[1]["until"])
                if _when(guest["until"]) > now
            ]
            # A yes that's waiting for a phone to wake up can be taken back too
            + [
                {"id": knock.id, "label": knock.label, "kind": knock.kind, "until": knock.until.isoformat(), "seen": None, "open": False}
                for knock in self._knocks.values()
                if knock.said == YES and not knock.guest and knock.lasts > now
            ],
            "waiting": [
                {"id": knock.id, "label": knock.label, "kind": knock.kind, "number": knock.number, "until": knock.until.isoformat(), "again": bool(knock.guest)}
                for knock in self._knocks.values()
                if knock.said == WAITING and knock.lasts > now
            ],
        }

    async def make(self, label: str, kind: str, until: datetime) -> tuple[str, Code] | None:
        """A code to give a guest. None if there are too many about."""
        await self._tidy()
        if len(self._kept) >= MOST_GUESTS or len(self._codes) >= MOST_CODES:
            return None
        code = "".join(secrets.choice(rules.LETTERS) for _ in range(rules.CODE_LENGTH))
        made = self._codes[code] = Code(shown(label)[:LONGEST_LABEL], kind, until, dt_util.utcnow() + CODE_LASTS)
        await self._tidy()
        return code, made

    async def forget_code(self, code: str) -> None:
        self._codes = {key: each for key, each in self._codes.items() if each.id != code}
        await self._tidy()

    async def answer(self, knock_id: str, yes: bool, by: str) -> bool:
        """A grown-up has said yes or no. False if it has gone, or was answered already."""
        await self._tidy()
        knock = next((each for each in self._knocks.values() if each.id == knock_id), None)
        if knock is None or knock.said != WAITING:
            return False
        if yes and (knock.until <= dt_util.utcnow() or knock.guest is None and len(self._kept) >= MOST_GUESTS):
            return False
        knock.said, knock.by = YES if yes else NO, shown(by)[:LONGEST_LABEL]
        if yes and knock.guest:
            self._kept[knock.guest]["address"] = knock.address
            self._close_pages(knock.guest, True)  # whatever's still open at the old one
            await self._save()
        if not yes and knock.guest:
            self._refused[(knock.guest, knock.address)] = dt_util.utcnow() + LEFT_ALONE
        knock.answered.set()
        self._tell()
        return True

    async def remove(self, guest: str) -> None:
        if guest in self._kept:
            self._drop(guest)
            await self._save()
        elif knock := self._knocks.pop(guest, None):
            knock.said = GONE
            knock.answered.set()
        await self._tidy()

    # --- for a guest's phone --------------------------------------------------

    def _has_guessed(self, address: str) -> bool:
        since = dt_util.utcnow() - WRONG_FOR
        self._wrong = {each: kept for each, when in self._wrong.items() if (kept := [at for at in when if at > since])}
        return len(self._wrong.get(address, ())) >= MOST_WRONG

    def _guessed(self, address: str) -> None:
        self._wrong.setdefault(address, []).append(dt_util.utcnow())
        if len(self._wrong) > _MOST_REMEMBERED:  # the one that has been quiet longest
            self._wrong.pop(min(self._wrong, key=lambda each: self._wrong[each][-1]))

    async def knock(self, typed: Any, address: str) -> tuple[Knock, str] | None:
        """Use a code. It's gone from here on, whatever happens next. None says nothing about
        why, or it could be used to find out which codes there are."""
        if self._has_guessed(address):
            return None
        code = rules.tidy_code(typed)
        found = next((each for each in self._codes if secrets.compare_digest(each, code)), None) if code else None
        made = self._codes.pop(found) if found else None
        if made is None or made.lasts <= dt_util.utcnow():
            self._guessed(address)
            return None
        return await self._wait(made.label, made.kind, made.until, address, None)

    async def _wait(self, label: str, kind: str, until: datetime, address: str, guest: str | None) -> tuple[Knock, str]:
        ticket = secrets.token_urlsafe(32)
        knock = Knock(label, kind, until, address, dt_util.utcnow() + WAITS, fingerprint(ticket), guest)
        self._knocks[knock.id] = knock
        await self._tidy()
        return knock, ticket

    def waiting(self, ticket: Any, address: str) -> Knock | None:
        """A phone that was waiting, and has come back."""
        if not _could_be_a_key(ticket):
            return None
        given = fingerprint(ticket)
        return next(
            (each for each in self._knocks.values() if secrets.compare_digest(each.ticket, given) and each.address == address and each.lasts > dt_util.utcnow()), None
        )

    async def collect(self, knock: Knock) -> str | None:
        """Somebody has said yes, so here's the phone's own key. Once."""
        if self._knocks.pop(knock.id, None) is None or knock.said != YES or knock.until <= dt_util.utcnow():
            return None
        if knock.guest:
            return ""  # it still has the one it had
        key = secrets.token_urlsafe(32)
        self._kept[uuid4().hex] = {
            "label": knock.label, "kind": knock.kind, "key": fingerprint(key), "address": knock.address,
            "until": knock.until.isoformat(), "by": knock.by, "seen": None,
        }
        await self._save()
        await self._tidy()
        return key

    def find(self, key: Any) -> str | None:
        """Whose key this is, if their time isn't up. Not whether they're where they were."""
        if not _could_be_a_key(key):
            return None
        given, now = fingerprint(key), dt_util.utcnow()
        for guest, each in self._kept.items():
            if secrets.compare_digest(each["key"], given):
                return guest if _when(each["until"]) > now else None
        return None

    def guest(self, guest: str, address: str) -> dict[str, Any] | None:
        """Asked again before everything a guest does."""
        each = self._kept.get(guest)
        return each if each and each["address"] == address and _when(each["until"]) > dt_util.utcnow() else None

    def knows(self, address: str) -> bool:
        """Whether somebody who's been let in is at this address."""
        return any(each["address"] == address for each in self._kept.values())

    async def somewhere_else(self, guest: str, address: str) -> tuple[Knock, str] | None:
        """The right key from another place on the network. The router may have moved the
        phone, or somebody may have overheard the key, so a grown-up says which. None if
        they've just said no, or it's being asked already."""
        await self._tidy()
        if guest not in self._kept or (guest, address) in self._refused or any(each.guest == guest and each.said == WAITING for each in self._knocks.values()):
            return None
        each = self._kept[guest]
        return await self._wait(each["label"], each["kind"], _when(each["until"]), address, guest)

    async def opened(self, guest: str, close: Callable[[bool], None]) -> None:
        self._pages[close] = guest
        await self._seen(guest)

    async def closed(self, close: Callable[[bool], None]) -> None:
        if guest := self._pages.pop(close, None):
            await self._seen(guest)

    def pages(self, guest: str) -> int:
        return list(self._pages.values()).count(guest)

    async def _seen(self, guest: str) -> None:
        if guest in self._kept:
            self._kept[guest]["seen"] = dt_util.utcnow().isoformat(timespec="minutes")
            await self._save()
        self._tell()


def _could_be_a_key(given: Any) -> bool:
    return isinstance(given, str) and given.isascii() and len(given) < 100


def _when(iso: str) -> datetime:
    return dt_util.as_utc(datetime.fromisoformat(iso))


async def async_forget_guests(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()
