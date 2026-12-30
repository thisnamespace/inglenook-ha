"""Phones linked to home, so the family's app can put things on the fridge and work the house.

Anybody who's signed in to Home Assistant can work every device, locks included. So a phone
gets no sign-in. It has keys of its own instead, and reaches only the few things here:

- **Linking.** An administrator shows a code for five minutes, for one person's one device. It
  carries home's own keys. **The code isn't a secret:** it's in Home Assistant's own page, which
  is often plain http, so somebody listening there can use it first. But a code is good for one
  phone, and a phone says it's linked only once it has checked home's signature. So the
  administrator is asked whether the phone in their hand says so, and until they've said yes a
  new link shows nothing, hears nothing and works nothing.
- **Every message** is sealed, signed, for one address, in time and in turn (link_seal.py and
  link_message.py), and comes from the home network or the family's own private one.
- **What each may work** is what an administrator ticked for that phone, looked up as each
  message arrives. home_control.py does the working. A child's phone works nothing, and somebody
  named as a child since is one.
- **Taking one back** deletes what came from it, at once.

docs/home-link.md says it in words, and tools/pretend_phone is a phone that isn't one.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import date
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from pathlib import Path
from types import MappingProxyType
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.http import current_request
from homeassistant.helpers.network import NoURLAvailableError, get_url, is_cloud_connection
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.network import is_local
from yarl import URL

from . import link_fridge as fridge, link_message as message, link_seal as seal
from .const import (
    CHILD,
    CONF_CHILD_NAME,
    CONF_CHILDREN,
    CONF_OLDER_NAMES,
    CONF_PHONE_ADULT,
    CONF_PHONE_KINDS,
    CONF_PHONE_NAME,
    CONF_PHONE_PERSON,
    CONF_PHONE_THINGS,
    CONF_PHONES,
    CONF_PHONES_ON,
    CONF_SCREEN,
    CONF_SCREEN_SHOPPING,
    CONF_YOUNGER_NAMES,
    DOMAIN,
    PHONE,
)
from .home_control import ticked
from .home_link import ABILITIES, EXTRAS, May, Phone, Refused, also
from .household import ask
from .link_extras import Extras, async_forget_extras
from .link_shared import LINK, Shared
from .link_steps import Letterbox
from .planner import shown

_LOGGER = logging.getLogger(__name__)

_READY = f"{DOMAIN}_home_link_ready"
READING = f"{DOMAIN}_home_link_reading"
PATH = "/api/inglenook/phone/"
RESTORED = "phones_after_a_backup"
MOST_PHONES = 20
OFFER_SECONDS = 5 * 60
_MOST_AT_ONCE, _READ_WITHIN = 8, 20
_FOR_ONE = 3  # being done at once, for one phone
MOST_A_MINUTE = 120  # from one phone. Somebody dragging a dimmer sends a few a second
MOST_FROM_ONE, _MOST_READING = 4, 32  # messages still arriving, from one address and from all
_PRIVATE_NETWORK = ip_network("100.64.0.0/10")  # what private networks such as a family's VPN use
# The only addresses the app will take from a code
_THE_APP_KNOWS = [ip_network(each) for each in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10")]
# Any of these means that something passed it on, and it could have come from anywhere
_PASSED_ON = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Forwarded", "Via", "CF-Connecting-IP", "True-Client-IP", "X-Ingress-Path")
_WORKS = ("things", "control", "ready", "secure", "automations")  # home_control.py's


def _links_store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.home_link", private=True)


def _shared_store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.home_link_fridge", private=True)


def _now() -> int:
    return int(dt_util.utcnow().timestamp())


@dataclass
class Offer:
    """A code that's on the owner's screen, for one phone."""

    person: str
    adult: bool
    text: str = field(repr=False)
    code: bytes = field(repr=False)
    until: int
    # Once a phone has used the code. What it sends waits in here for the administrator's yes
    phone: str | None = None
    name: str = ""
    its: dict[str, Any] = field(default_factory=dict, repr=False)
    fridges: list[tuple[int, dict[str, Any]]] = field(default_factory=list, repr=False)
    yes: bool = False

    def is_open(self) -> bool:
        return _now() < self.until


class Link:
    """The phones that are linked, and what they've sent."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, control: Any) -> None:
        self._hass, self._entry, self.control = hass, entry, control
        self._links, self._shares = _links_store(hass, entry.entry_id), _shared_store(hass, entry.entry_id)
        self._phones: dict[str, dict[str, Any]] = {}
        self._shared = fridge.nothing()
        self._keys = seal.HomeKeys()
        self._offer: Offer | None = None
        self._steps = Letterbox()
        self._counting, self._writing = asyncio.Lock(), asyncio.Lock()
        self._stopping = self._closed = False
        self._lately: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=MOST_A_MINUTE))
        self._opening = asyncio.Semaphore(_MOST_AT_ONCE)
        # One phone waiting for a lamp that doesn't answer mustn't keep the others out
        self._doing: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(_FOR_ONE))
        self._mark = ""
        self.extras = Extras(hass, entry, self._save_links)

    # --- starting and stopping -------------------------------------------------

    async def async_load(self) -> None:
        kept = await self._links.async_load() or {}
        if kept.get("keys"):
            self._keys = seal.HomeKeys.from_kept(kept["keys"])
        self._phones = kept.get("phones", {})
        self._shared = {**fridge.nothing(), **(await self._shares.async_load() or {})}
        self._mark = kept.get("mark", "")
        await self._look_for_a_backup()
        await self.extras.async_load()
        for each in list(self._linked().values()):
            if each.unique_id not in self._phones:
                _LOGGER.warning("A linked phone's keys are missing, so it has to be linked again")
                self._hass.config_entries.async_remove_subentry(self._entry, each.subentry_id)
        await self.async_tidy()
        await self.async_new_day()

    async def _look_for_a_backup(self) -> None:
        """Whether Home Assistant has been put back to how it was. A phone that was taken back
        since would be linked again, and could open the door. So none of them may work anything
        until somebody has looked.

        The same mark is kept in the storage, which goes in a backup, and in a folder that's left
        out of one. After a restore they don't match."""
        there = await self._hass.async_add_executor_job(_read, _beside(self._hass, self._entry.entry_id))
        if self._mark and self._mark not in there and self._linked():
            for its in self._phones.values():
                its["held"] = True  # saved with the new mark, so a power cut can't leave one without the other
            await self._new_mark()
            for each in list(self._linked().values()):
                self._hass.config_entries.async_update_subentry(self._entry, each, data={**each.data, CONF_PHONE_KINDS: [], CONF_PHONE_THINGS: {}})
            ir.async_create_issue(self._hass, DOMAIN, RESTORED, is_fixable=False, is_persistent=True, severity=ir.IssueSeverity.WARNING, translation_key=RESTORED)
        else:
            await self._new_mark()

    async def _new_mark(self) -> None:
        """At each start, and each time a phone is taken back or something's unticked. So an older
        copy of only the storage doesn't match either. The old one goes last: whichever moment the
        power goes, the two still agree."""
        beside, old, new = _beside(self._hass, self._entry.entry_id), self._mark, secrets.token_hex(16)
        if self._closed:
            return
        await self._hass.async_add_executor_job(_write, beside, [old, new])
        self._mark = new
        await self._save_links()
        if not self._closed:
            await self._hass.async_add_executor_job(_write, beside, [new])

    async def async_looked_at(self, phone: str | None) -> None:
        """An administrator has just chosen what this one may control."""
        if phone in self._phones:
            self._phones[phone].pop("held", None)
            await self._save_links()
            await self._tell_the_rest()

    async def _save_links(self) -> None:
        async with self._writing:
            if not self._closed:
                await self._links.async_save({"keys": self._keys.kept(), "phones": self._phones, "mark": self._mark})

    async def _save_shared(self) -> None:
        async with self._writing:
            if not self._closed:
                await self._shares.async_save(self._shared)

    async def async_close(self) -> None:
        """The settings have changed, or Inglenook has gone. A message may still be half done in
        here. It's told to stop, and once this returns nothing it does is written down. Otherwise
        it could undo what the next one of these knows, or bring back what was just deleted,
        home's own keys included.

        A change to one of the family's services comes first. It'll have happened whatever's done
        here, so the word for it has to be noted, or the phone would ask again and get it twice."""
        self._stopping, self._offer = True, None
        await self.extras.async_finish()
        self._closed = True
        async with self._writing:
            pass
        await self.extras.async_close()
        await self.control.async_close()

    async def async_tidy(self) -> None:
        """A phone that's been taken back in the settings takes what it sent with it."""
        for phone in self._phones.keys() - self._linked().keys():
            await self._forget(phone)
        await self._new_mark()
        await self._tell_the_rest()

    async def _tell_the_rest(self) -> None:
        phones = [self._phone(each) for each in self._linked()]
        await self.control.phones_changed(phones)
        await self.extras.phones_changed(phones, self._phones)

    async def async_new_day(self, _at: Any = None) -> None:
        fridge.tidy(self._shared, _now(), dt_util.now().date())
        await self._save_shared()
        self._say_changed()

    def _say_changed(self) -> None:
        from .board import CHANGED

        async_dispatcher_send(self._hass, CHANGED)

    # --- whose is it -------------------------------------------------------------

    def _linked(self) -> dict[str, ConfigSubentry]:
        """Looked up each time, so one that's just been taken back is out at once."""
        return {each.unique_id: each for each in self._entry.subentries.values() if each.subentry_type == PHONE and each.unique_id}

    def _phone(self, phone: str) -> Phone:
        """As it is now. An adult's unless it was said to be a child's when it was linked, or the
        owner has since given a child that name."""
        if (its := self._linked().get(phone)) is None:
            return Phone(phone, "", "")
        said, person = its.data, its.data[CONF_PHONE_PERSON]
        child = said.get(CONF_PHONE_ADULT) is not True or person.casefold() in childrens_names(self._entry)
        nothing = child or self._phones.get(phone, {}).get("held")
        may = May() if nothing else May(frozenset(said.get(CONF_PHONE_KINDS, ())), ticked(self._hass, said.get(CONF_PHONE_THINGS) or {}))
        return Phone(phone, said[CONF_PHONE_NAME], person, child, True, may)

    async def _forget(self, phone: str) -> None:
        """Take one back, with what came from it."""
        if self._offer and self._offer.phone == phone:
            self._offer = None  # and the code that linked it is no use for linking it again
        self._phones.pop(phone, None)
        self._doing.pop(phone, None)
        self._lately.pop(phone, None)
        self._steps.forget(phone)
        fridge.forget(self._shared, phone)
        await self._save_links()
        await self._save_shared()
        await self.control.drop(phone)
        left = [self._phone(each) for each in self._linked() if each != phone and each in self._phones]
        await self.extras.phones_changed(left, self._phones)
        if not any(not each.child for each in left):
            await self.extras.forget_own_stickers()
        self._say_changed()

    async def _take_out(self, phone: str) -> None:
        await self._forget(phone)
        if its := self._linked().get(phone):
            self._hass.config_entries.async_remove_subentry(self._entry, its.subentry_id)

    # --- linking -----------------------------------------------------------------

    async def async_offer(self, person: str, adult: bool, address: str, away: str | None) -> Offer | str:
        """A new code. The one before it stops working. Or a word for why there's none."""
        if len(self._phones) >= MOST_PHONES:
            return "too_many"
        code, until = secrets.token_bytes(16), _now() + OFFER_SECONDS
        said = {
            "inglenook": "home-link", "v": message.VERSION, "name": self.home_name, "address": address,
            "seal": seal.to_text(self._keys.seal), "sign": seal.to_text(self._keys.sign), "code": seal.to_text(code), "until": message.written(until),
            **({"away": away} if away and away != address else {}),
        }
        self._offer = Offer(person, adult, json.dumps(said, separators=(",", ":"), ensure_ascii=False), code, until)
        return self._offer

    @property
    def home_name(self) -> str:
        return shown(self._hass.config.location_name, 60) or "Home"

    @callback
    def close_offer(self, offer: Offer) -> None:
        """The window's been closed, or the answer was no. The code stops working, and a phone
        that had used it isn't linked."""
        if self._offer is offer and not offer.yes:
            self._offer = None

    async def async_yes(self, offer: Offer) -> bool:
        """The administrator has seen the phone say that it's linked. Now it is."""
        if self._stopping or self._offer is not offer or offer.phone is None or not offer.is_open() or offer.yes:
            return False
        # Nothing is waited for between here and the subentry, or a phone that asked at that
        # moment would be told that it isn't linked
        offer.yes, self._phones[offer.phone] = True, offer.its
        data = {CONF_PHONE_PERSON: offer.person, CONF_PHONE_ADULT: offer.adult, CONF_PHONE_NAME: offer.name, CONF_PHONE_KINDS: [], CONF_PHONE_THINGS: {}}
        self._hass.config_entries.async_add_subentry(
            self._entry, ConfigSubentry(data=MappingProxyType(data), subentry_type=PHONE, title=f"{offer.person}: {offer.name}", unique_id=offer.phone)
        )
        for sent, body in offer.fridges:
            self._take(offer.phone, offer.person, body, sent)
        offer.fridges.clear()
        await self._save_links()
        await self._save_shared()
        self._say_changed()
        return True

    def _link(self, found: message.Envelope) -> tuple[bytes, dict[str, Any]]:
        """Who to seal the answer to, and the answer."""
        offer = self._offer
        if offer is None or not offer.is_open():
            raise message.refused(message.CODE)  # there's nothing to link, so nothing to open
        about, box = seal.header(seal.TO_HOME, "link", found.phone, found.n, found.t), seal.from_text(found.box)
        said = message.read_json(self._keys.open(box, about))
        theirs = {key: seal.from_text(said.get(key), 32) for key in ("seal", "sign")}
        seal.is_from(theirs["sign"], seal.from_text(found.sig, 64), box, about)  # it holds the key it's giving
        seal.seal_to(theirs["seal"], b"", about)  # and the other one is a key
        message.in_time(found.t, dt_util.utcnow().timestamp())  # before the code is used up, so they can put it right
        if not secrets.compare_digest(offer.code, seal.from_text(said.get("code"))):
            raise message.refused(message.CODE)
        keys = {key: seal.to_text(each) for key, each in theirs.items()}
        if offer.phone is None and found.phone not in self._phones:  # once only, with nothing waited for in between
            offer.phone, offer.its, offer.until = found.phone, {**keys, "n": 0}, _now() + OFFER_SECONDS  # time to answer
            offer.name = (shown(said["phone_name"][:300], 60) if isinstance(said.get("phone_name"), str) else "") or "A phone"
        elif offer.phone != found.phone or {key: offer.its[key] for key in keys} != keys:
            raise message.refused(message.CODE)
        # The same phone again, whose answer was lost, gets it again
        self._in_turn(offer.its, found.n)
        return theirs["seal"], {"name": self.home_name, "voice": self._voice()}

    def _voice(self) -> str:
        from .const import CONF_NAME
        from .persona import DEFAULT_NAME

        return self._entry.options.get(CONF_NAME, DEFAULT_NAME)

    # --- one message ---------------------------------------------------------------

    @staticmethod
    def _in_turn(its: dict[str, Any], n: int) -> None:
        """Higher than any before it from this phone. That's what stops one being played back."""
        if n <= its["n"]:
            raise _Counter(its["n"])
        its["n"] = n

    def _still_open(self) -> None:
        """Phones may have been switched off a moment ago, with this one not told to stop yet."""
        if self._stopping or not self._entry.options.get(CONF_PHONES, {}).get(CONF_PHONES_ON):
            raise message.refused(message.SLOW_DOWN)

    def _not_too_many(self, phone: str) -> None:
        """Counted once it's known to be from that phone, so nobody else can use up its share."""
        lately, now = self._lately[phone], self._hass.loop.time()
        if len(lately) == MOST_A_MINUTE and now - lately[0] < 60:
            raise message.refused(message.SLOW_DOWN)
        lately.append(now)

    def _waiting(self) -> Offer | None:
        return self._offer if self._offer and self._offer.phone and self._offer.is_open() and not self._offer.yes else None

    async def async_handle(self, kind: str, raw: bytes) -> web.Response:
        try:
            found, key, answer = await self._open(kind, raw)
            said = json.dumps(answer, separators=(",", ":"), ensure_ascii=False).encode()
            t = message.written(_now())
            about = seal.header(seal.TO_PHONE, kind, found.phone, found.n, t)
            box = seal.seal_to(key, said, about)
            return _json({"v": message.VERSION, "kind": kind, "phone": found.phone, "n": found.n, "t": t, "box": seal.to_text(box), "sig": seal.to_text(self._keys.signed(box, about))})
        except _Counter as err:
            return refusal(message.COUNTER, last=err.last)
        except Refused as err:
            return refusal(err.error, err.status)
        except (seal.NotOpened, UnicodeEncodeError):
            return refusal(message.BAD)
        except Exception:  # noqa: BLE001  each kind of thing at home fails in its own way
            _LOGGER.exception("What a phone asked for went wrong")
            return refusal(message.BAD)

    async def _open(self, kind: str, raw: bytes) -> tuple[message.Envelope, bytes, dict[str, Any]]:
        async with _in_time_for(self._opening):
            self._still_open()
            if kind == "link":
                found = message.read(raw, kind)
                return found, *self._link(found)
            found, its, waiting, body = await self._read(kind, raw)
        key, sent = seal.from_text(its["seal"]), message.seconds(found.t) or 0
        async with _in_time_for(self._doing[found.phone]):
            self._still_open()
            if waiting is not None and its is waiting.its and not waiting.yes:
                if self._offer is not waiting:
                    raise message.refused(message.NOT_LINKED)
                return found, key, self._while_waiting(waiting, kind, body, sent)
            if found.phone not in self._linked() or found.phone not in self._phones:
                raise message.refused(message.NOT_LINKED)  # taken back while that was being written down
            return found, key, await self._act(found.phone, its, kind, body, sent)

    async def _read(self, kind: str, raw: bytes) -> tuple[message.Envelope, dict[str, Any], Offer | None, dict[str, Any]]:
        """Whose it is, and what it says. Everything about it has been checked once this returns."""
        waiting = self._waiting()
        if message.is_a_strangers(raw, [*self._phones, *([waiting.phone] if waiting else [])]):
            if len(raw) < 1024:
                message.read(raw, kind)  # a short one is told what's wrong with it
            raise message.refused(message.NOT_LINKED)
        found = message.read(raw, kind)
        its = waiting.its if waiting and waiting.phone == found.phone else self._phones.get(found.phone)
        if its is None or waiting is None and found.phone not in self._linked():
            raise message.refused(message.NOT_LINKED)
        about, box = seal.header(seal.TO_HOME, kind, found.phone, found.n, found.t), seal.from_text(found.box)
        seal.is_from(seal.from_text(its["sign"]), seal.from_text(found.sig, 64), box, about)
        message.in_time(found.t, dt_util.utcnow().timestamp())
        async with self._counting:
            self._not_too_many(found.phone)
            self._in_turn(its, found.n)
            await self._save_links()  # before it's acted on, so it can't be played again after a restart
        if self._stopping:
            raise message.refused(message.SLOW_DOWN)  # that may not have been written down, so it isn't done either
        plain = self._keys.open(box, about)
        if len(plain) > message.MOST_INSIDE:
            raise message.refused(message.TOO_BIG)
        return found, its, waiting, message.read_json(plain)

    def _while_waiting(self, offer: Offer, kind: str, body: dict[str, Any], sent: int) -> dict[str, Any]:
        """Before the yes it's answered as usual, and nothing it says is shown or done."""
        if kind == "fridge":
            offer.fridges = [*offer.fridges, (sent, body)][-20:]
            empty = fridge.nothing()
            accepted = fridge.take(empty, "", offer.person, body, min(sent, _now()), _now(), dt_util.now().date(), dt_util.as_local)
            return {"accepted": accepted, "at": message.written(_now()), "again": []}
        if kind == "leave":
            self._offer = None
            return {"deleted": True}
        if kind == "changes":
            return _no_changes(body)
        if kind == "things":
            return {"on": False}
        if kind == "steps":
            return {"put": [], "found": []}
        raise message.refused(message.NOT_ALLOWED)

    async def _act(self, phone: str, its: dict[str, Any], kind: str, body: dict[str, Any], sent: int) -> dict[str, Any]:
        who = self._phone(phone)
        if kind == "leave":
            await self._take_out(phone)
            return {"deleted": True}
        if kind == "steps":
            return self._steps.swap(phone, body, _now()) if not who.child else {"put": [], "found": []}
        if kind in EXTRAS or kind in ABILITIES:
            return await self.extras.answer(who, its, kind, body)
        if kind in _WORKS:
            answer = await self.control.answer(who, kind, body)
            more = also(who.may.kinds) if kind == "things" else []
            return {**answer, "also": more} if more else answer
        if kind == "changes":
            if who.child:
                return _no_changes(body)
            await self._offer_what_the_home_wants()
            answer = fridge.since(self._shared, body["since"] if message.a_number(body.get("since")) else 0)
            await self._save_shared()
            return {**answer, "changes": [{key: message.written(value) if key == "at" else value for key, value in each.items() if key != "given"} for each in answer["changes"]]}
        # After a backup, or after phones were switched off, home has forgotten what a phone sent
        lost = its.get("sent") and phone not in self._shared["phones"]
        done = self._ticked_off()
        accepted = self._take(phone, who.person, body, sent)
        its["sent"] = True
        await self._save_links()
        await self._save_shared()
        self._say_changed()
        await self._bought(self._ticked_off() - done)
        return {"accepted": accepted, "at": message.written(_now()), "again": [part for part in fridge.LISTS if lost and part in fridge.parts(body)]}

    def _take(self, phone: str, person: str, body: dict[str, Any], sent: int) -> dict[str, int]:
        now, today = _now(), dt_util.now().date()
        fridge.tidy(self._shared, now, today)
        return fridge.take(self._shared, phone, person, body, min(sent, now), now, today, dt_util.as_local)

    # --- the home's own shopping lists -----------------------------------------------

    async def _wanted(self) -> dict[str, tuple[str, str]] | None:
        """What's on them now, by its words: the list, and its id there. None if one couldn't be read."""
        found: dict[str, tuple[str, str]] = {}
        for each in self._entry.options.get(CONF_SCREEN, {}).get(CONF_SCREEN_SHOPPING, []):
            if (there := await ask(self._hass, "todo", "get_items", each, status=["needs_action"])) is None:
                return None
            for item in there.get("items", ()):
                if text := shown(item.get("summary") or "", 60):
                    found.setdefault(text, (each, item["uid"]))
        return found

    async def _offer_what_the_home_wants(self) -> None:
        if any(fridge.SHOPPING in its.get("parts", ()) for its in self._shared["phones"].values()) and (there := await self._wanted()) is not None:
            fridge.offer(self._shared, there, _now())

    def _ticked_off(self) -> set[tuple[str, str]]:
        return {(its, line["text"]) for its, line in self._shared[fridge.SHOPPING].items() if line.get("done")}

    async def _bought(self, lines: set[tuple[str, str]]) -> None:
        """Ticked off on a phone, so it comes off the home's own list as well. "Mince, 650 g" on a
        phone is "mince" by its id, and that's what's on the home's."""
        if not lines or not (there := await self._wanted()):
            return
        marks = {fridge.mark(each) for line in lines for each in line}
        for text, (which, uid) in there.items():
            if fridge.mark(text) in marks:
                with suppress(Exception):  # each kind of list fails in its own way
                    await self._hass.services.async_call("todo", "update_item", {"entity_id": which, "item": uid, "status": "completed"}, blocking=True)

    # --- what everybody sees --------------------------------------------------------

    def shared(self, today: date) -> Shared:
        linked, kept = [each for each in self._linked() if each in self._phones], self._shared
        lists = {kind: fridge.to_do(kept, kind, today) for kind in fridge.LISTS if any(kind in kept["phones"].get(each, {}).get("parts", ()) for each in linked)}
        return Shared(
            events=fridge.events(kept, linked, today, dt_util.as_local), meals=fridge.meals(kept, linked, today), lists=lists,
            any=any(fridge.EVENTS in kept["phones"].get(each, {}).get("parts", ()) for each in linked), quiet=fridge.is_quiet(kept, linked, _now()),
        )

    def people(self) -> list[str]:
        return [each.data[CONF_PHONE_PERSON] for each in self._linked().values()]

    def names(self) -> set[str]:
        """From the adults' phones. A child could put any word they liked in one, and it would be
        swapped for an alias in every question."""
        return fridge.names(self._shared, [each for each in self._linked() if not self._phone(each).child])

    async def async_tick(self, kind: str, its: str, done: bool) -> bool:
        if not fridge.tick(self._shared, kind, its, done, _now(), dt_util.now().date()):
            return False
        await self._save_shared()
        self._say_changed()
        return True

    async def async_tick_alike(self, kind: str, text: str, done: bool) -> None:
        for its, line in list(self._shared[kind].items()):
            if fridge.mark(line.get("text") or line.get("title") or "") == fridge.mark(text):
                await self.async_tick(kind, its, done)


class _Counter(Exception):
    def __init__(self, last: int) -> None:
        super().__init__(last)
        self.last = last


@asynccontextmanager
async def _in_time_for(places: asyncio.Semaphore) -> AsyncIterator[None]:
    """Wait a little for a place, and no longer."""
    try:
        async with asyncio.timeout(5):
            await places.acquire()
    except TimeoutError as err:
        raise message.refused(message.SLOW_DOWN) from err
    try:
        yield
    finally:
        places.release()


def _no_changes(body: Mapping[str, Any]) -> dict[str, Any]:
    return {"changes": [], "last": body["since"] if message.a_number(body.get("since")) else 0, "more": False}


def _beside(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.path(".cache", f"inglenook_home_link_{entry_id}"))


def _read(path: Path) -> list[str]:
    with suppress(OSError, ValueError):
        return path.read_text("ascii").split()
    return []


def _write(path: Path, marks: Sequence[str]) -> None:
    with suppress(OSError):  # then every start looks like a restore, and that's the safe way round
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(marks), "ascii")


# --- for the rest of Inglenook ------------------------------------------------------------


def childrens_names(entry: ConfigEntry) -> set[str]:
    """Everybody the owner has said is a child, in any of the places they can."""
    kept = entry.options.get(CONF_CHILDREN, {})
    names = [*kept.get(CONF_YOUNGER_NAMES, ()), *kept.get(CONF_OLDER_NAMES, ()), *(each.data[CONF_CHILD_NAME] for each in entry.subentries.values() if each.subentry_type == CHILD)]
    return {" ".join(name.split()).casefold() for name in names}


async def async_open_link(hass: HomeAssistant, entry: ConfigEntry) -> None:
    from .home_control import Control

    if not hass.data.get(_READY):  # there's nobody in while it's off
        hass.data[_READY] = True
        hass.data[READING] = defaultdict(list)
        for kind in message.KINDS:
            hass.http.register_view(PhoneView(kind))
    if not entry.options.get(CONF_PHONES, {}).get(CONF_PHONES_ON):
        # What the phones sent goes. The links stay, for when it's switched on again
        await _shared_store(hass, entry.entry_id).async_remove()
        await async_forget_extras(hass, entry)
        await async_tidy(hass, entry)
        return
    await async_close_link(hass)  # one that was left behind
    control = Control(hass, entry)
    await control.async_load()
    link = Link(hass, entry, control)
    await link.async_load()
    hass.data[LINK] = link
    # Called if the rest of Inglenook can't be set up, too. Then nothing else would close it, and
    # a phone could work the home with nobody able to see that it was linked
    entry.async_on_unload(lambda: async_close_link(hass, link))
    entry.async_on_unload(async_track_time_change(hass, link.async_new_day, hour=0, minute=0, second=3))


async def async_tidy(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A phone may have been taken back in the settings. That has to work while phones are
    switched off as well, or it would still be linked once they were on."""
    if link := hass.data.get(LINK):
        await link.async_tidy()
        return
    store = _links_store(hass, entry.entry_id)
    kept = await store.async_load() or {}
    linked = {each.unique_id for each in entry.subentries.values() if each.subentry_type == PHONE}
    if any(phone not in linked for phone in kept.get("phones", {})):
        kept["phones"] = {phone: its for phone, its in kept["phones"].items() if phone in linked}
        beside, old, kept["mark"] = _beside(hass, entry.entry_id), kept.get("mark", ""), secrets.token_hex(16)
        await hass.async_add_executor_job(_write, beside, [old, kept["mark"]])
        await store.async_save(kept)
        await hass.async_add_executor_job(_write, beside, [kept["mark"]])
        if not any(each.subentry_type == PHONE and each.data.get(CONF_PHONE_ADULT) is True for each in entry.subentries.values()):
            await Extras(hass, entry, store.async_remove).forget_own_stickers()


async def async_close_link(hass: HomeAssistant, only: Link | None = None) -> None:
    if (link := hass.data.get(LINK)) and only in (None, link):
        hass.data.pop(LINK)
        await link.async_close()


async def async_forget_link(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Inglenook is being removed. Home's own keys go too, so every link is dead for good."""
    from .home_control import async_forget_automations

    await async_close_link(hass)
    await _links_store(hass, entry.entry_id).async_remove()
    await _shared_store(hass, entry.entry_id).async_remove()
    await async_forget_extras(hass, entry)
    await async_forget_automations(hass, entry.entry_id)
    await hass.async_add_executor_job(lambda: _beside(hass, entry.entry_id).unlink(missing_ok=True))
    ir.async_delete_issue(hass, DOMAIN, RESTORED)


# --- the way in -----------------------------------------------------------------------------


async def async_addresses(hass: HomeAssistant) -> list[str]:
    """Where a phone can find home, the home network first and a private one after it. Only the
    kinds of address the app will take, and that home itself won't turn away.

    One that was typed in the settings is best. After that it's the one the administrator is
    using this minute, since another device has just reached home by it. What home believes its
    own address to be is a guess: in a container it's the container's, and no phone can reach it."""
    found = [hass.config.internal_url] if hass.config.internal_url else []
    if (request := current_request.get()) is not None and from_home(hass, request):
        found.append(str(request.url.origin()))
    with suppress(NoURLAvailableError):
        found.append(get_url(hass, allow_external=False, allow_cloud=False, allow_ip=True))
    if api := hass.config.api:
        hosts = [api.local_ip]
        if "network" in hass.config.components:
            from homeassistant.components import network

            hosts += [ip["address"] for adapter in await network.async_get_adapters(hass) for ip in adapter["ipv4"]]
        found += [f"{'https' if api.use_ssl else 'http'}://{host}:{api.port}" for host in hosts if host]
    good = [f"{url.scheme}://{url.host}:{url.port}" for url in map(URL, found) if _the_app_takes(url.host)]
    return sorted(dict.fromkeys(good), key=is_private)


def is_private(address: str) -> bool:
    """On the family's own private network, so it works while they're out as well."""
    with suppress(ValueError):
        return ip_address(URL(address).host or "") in _PRIVATE_NETWORK
    return False


def _the_app_takes(host: str | None) -> bool:
    try:
        address = ip_address(host or "")
    except ValueError:
        return bool(host) and host.casefold().endswith(".local")
    return isinstance(address, IPv4Address) and any(address in each for each in _THE_APP_KNOWS)


def from_home(hass: HomeAssistant, request: web.Request) -> bool:
    """From the home network or the family's private one, and straight here. The address is the
    connection's own, whatever any header says."""
    if is_cloud_connection(hass) or any(each in request.headers for each in _PASSED_ON):
        return False
    peer = request.transport.get_extra_info("peername") if request.transport else None
    try:
        address = ip_address(str(peer[0]).split("%")[0]) if peer else None
    except ValueError:
        return False
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if address is None or not (is_local(address) or address in _PRIVATE_NETWORK):
        return False
    # Asked for by the name home has on the internet
    try:
        outside, inside = (URL(each).host if each else None for each in (hass.config.external_url, hass.config.internal_url))
        return outside is None or outside == inside or request.url.host != outside
    except ValueError:  # a host that can't be one
        return False


def _json(said: dict[str, Any], status: int = 200) -> web.Response:
    reply = web.Response(text=json.dumps(said, separators=(",", ":")), status=status, content_type="application/json", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    # One message to a connection. A stranger who sends thousands down one would be answered
    # without a pause between them, and nobody else would be
    reply.force_close()
    return reply


def refusal(error: str, status: int | None = None, **more: Any) -> web.Response:
    """In the clear, and unsigned, so a phone never deletes anything because of one."""
    return _json({"error": error, **more}, status or message.STATUS.get(error, 403))


async def _body(request: web.Request, most: int) -> bytes | None:
    """None if there's too much of it, without reading the rest."""
    if (request.content_length or 0) > most:
        return None
    out = bytearray()
    async for some in request.content.iter_chunked(64 * 1024):
        out += some
        if len(out) > most:
            return None
    return bytes(out)


def _let_go(waiting: asyncio.Timeout) -> None:
    with suppress(RuntimeError):  # its time was up at that very moment
        waiting.reschedule(0)


async def _arrived(request: web.Request, most: int) -> bytes | None:
    """The whole of a message. A connection that says it has one and never sends it holds a
    place. So each address has only a few, and when they're full the oldest is let go for the
    newest. A phone's message takes a moment to arrive, and one that's stalled doesn't."""
    reading: dict[str, list[asyncio.Timeout]] = request.app["hass"].data[READING]
    peer = str(request.transport.get_extra_info("peername")[0]) if request.transport else ""
    if len(reading[peer]) >= MOST_FROM_ONE:
        _let_go(reading[peer].pop(0))
    elif sum(map(len, reading.values())) >= _MOST_READING:
        _let_go(max(reading.values(), key=len).pop(0))
    try:
        async with asyncio.timeout(_READ_WITHIN) as mine:
            reading[peer].append(mine)
            return await _body(request, most)
    finally:
        if mine in reading[peer]:
            reading[peer].remove(mine)
        if not reading[peer]:
            del reading[peer]


class PhoneView(HomeAssistantView):
    """One of the things there are. The keys are what let a message in."""

    requires_auth = False

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self.url, self.name = PATH + kind, f"api:inglenook:phone:{kind}"

    async def post(self, request: web.Request) -> web.Response:
        hass = request.app["hass"]
        if hass.data.get(LINK) is None:
            return refusal(message.BAD, 404)  # switched off. That's no reason for a phone to forget it
        if not from_home(hass, request):
            return refusal(message.OUTSIDE)
        if request.headers.get("Content-Encoding"):
            return refusal(message.BAD)  # a little that unpacks to a lot
        try:
            raw = await _arrived(request, message.MOST_TO_LINK if self._kind == "link" else message.MOST_BYTES)
        except TimeoutError:
            return refusal(message.BAD)
        if raw is None:
            return refusal(message.TOO_BIG)
        # Asked for again. The settings may have changed while it was on its way
        if (link := hass.data.get(LINK)) is None:
            return refusal(message.BAD, 404)
        return await link.async_handle(self._kind, raw)
