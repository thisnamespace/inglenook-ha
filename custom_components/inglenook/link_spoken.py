"""What was asked aloud, kept for the adults' phones, and which home itself can't read.

spoken_rule.py decides whether something may be kept at all, and starts from no. Here each one
is sealed to each phone that's been ticked for it, the moment it's written, and only the sealed
copies are kept. Home has nothing that opens them. They're deleted as soon as each phone has
them, and after 30 days if one never comes for them.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Collection, Mapping
from typing import Any
from uuid import uuid4

from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import link_seal as seal
from .const import DOMAIN
from .link_message import written
from .spoken_rule import HUSH_SECONDS

_MOST, _AT_ONCE, _LONGEST_ANSWER = 300, 40, 2000
_KEEP, _CAN_FORGET = 30 * 24 * 60 * 60, 30 * 60
_HUSHED = f"{DOMAIN}_hushed"


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.home_link_spoken", private=True)


@callback
def hush(hass: HomeAssistant) -> None:
    """Somebody has said something worrying. Nothing is kept from any room for a while."""
    hass.data[_HUSHED] = hass.loop.time() + HUSH_SECONDS


def is_hushed(hass: HomeAssistant) -> bool:
    return hass.loop.time() < hass.data.get(_HUSHED, 0.0)


@callback
def after_a_restart(hass: HomeAssistant) -> None:
    """Somebody may have said something just before it. A time kept on disk to say so would be
    there for anybody who runs this machine to find, and it could only have one meaning. So
    every restart of Home Assistant begins with the quiet hour, whether or not it needs to."""
    if hass.state is not CoreState.running:
        hush(hass)


def about(phone: str, its: str, at: str) -> bytes:
    """What each is sealed with. Its third line isn't a kind of message, so it can't be one."""
    return seal.header(seal.TO_PHONE, "said", phone, its, at)


class Spoken:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = _store(hass, entry_id)
        self._kept: list[dict[str, Any]] = []
        self._forget: dict[str, list[str]] = {}
        self._writing, self._closed = asyncio.Lock(), False

    async def async_load(self, rooms: Collection[str]) -> None:
        """`rooms` are the ones kept now. What came from any other goes, whether it's been taken
        off the list since or has become a child's."""
        kept = await self._store.async_load() or {}
        found = kept.get("kept", [])
        self._kept, self._forget = [each for each in found if each["room"] in rooms], kept.get("forget", {})
        for each in self._kept:
            each["at"] = min(each["at"], _now())  # home's clock may have been wrong
        if self._kept != found:
            await self._save()

    async def _save(self) -> None:
        async with self._writing:
            if not self._closed:
                self._tidy()
                await self._store.async_save({"kept": self._kept, "forget": self._forget})

    async def close(self) -> None:
        self._closed = True
        async with self._writing:
            pass

    def _tidy(self) -> None:
        now = _now()
        self._kept = [each for each in self._kept if now - each["at"] < (_KEEP if each["for"] else _CAN_FORGET)][-_MOST:]  # the second has no words left in it
        self._forget = {phone: ids[-_MOST:] for phone, ids in self._forget.items() if ids}

    async def keep(self, question: str, answer: str, room: str, room_name: str, phones: Mapping[str, bytes]) -> None:
        """`phones` are the ones that may have it, each with the key to seal to."""
        if not phones:
            return
        its, now = uuid4().hex, _now()
        words = json.dumps({"room": room_name, "question": question, "answer": answer[:_LONGEST_ANSWER]}, ensure_ascii=False).encode()
        sealed = {phone: seal.to_text(seal.seal_to(key, words, about(phone, its, written(now)))) for phone, key in phones.items()}
        self._kept.append({"id": its, "at": now, "t": written(now), "room": room, "for": sealed, "to": list(sealed)})
        await self._save()

    async def forget_last(self, room: str) -> bool:
        """The last one from this room. A phone that has it already is told to drop it."""
        last = next((each for each in reversed(self._kept) if each["room"] == room and _now() - each["at"] < _CAN_FORGET), None)
        if last is None:
            return False
        self._kept.remove(last)
        for phone in last["to"]:
            self._forget.setdefault(phone, []).append(last["id"])
        await self._save()
        return True

    async def fetch(self, phone: str, body: Mapping[str, Any]) -> dict[str, Any]:
        """What this phone hasn't had. `got` is what it has written down since last time, and
        only then are those deleted, or an answer lost on the way would lose the words.
        `forgot` is what it was told to drop, and has. One it had just got when somebody said
        "forget that" is in the first and not in the second."""
        got, forgot = ({each for each in found[: _MOST * 2] if isinstance(each, str)} if isinstance(found := body.get(key), list) else set() for key in ("got", "forgot"))
        if got or forgot:
            for each in self._kept:
                if each["id"] in got:
                    each["for"].pop(phone, None)
            self._forget[phone] = [each for each in self._forget.get(phone, ()) if each not in forgot]
            await self._save()
        self._tidy()
        waiting = [{"id": each["id"], "at": each["t"], "box": each["for"][phone]} for each in self._kept if phone in each["for"]]
        return {"spoken": waiting[:_AT_ONCE], "more": len(waiting) > _AT_ONCE, "forget": list(self._forget.get(phone, ()))}

    async def only(self, phones: Collection[str], linked: Collection[str]) -> None:
        """A phone that isn't ticked for these any more has no more of them. While it's still
        linked it can be told to drop one it has had."""
        before = sum(len(each["for"]) for each in self._kept) + len(self._forget)
        for each in self._kept:
            each["for"] = {phone: box for phone, box in each["for"].items() if phone in phones}
            each["to"] = [phone for phone in each["to"] if phone in linked]
        self._forget = {phone: ids for phone, ids in self._forget.items() if phone in linked}
        if before != sum(len(each["for"]) for each in self._kept) + len(self._forget):
            await self._save()


def _now() -> int:
    return int(dt_util.utcnow().timestamp())


async def async_forget_spoken(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()
