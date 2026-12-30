"""The things a linked adult's phone can do that aren't the fridge or working the home: the
children's sticker charts, what was asked aloud, keeping a room warm for a visitor, company
logos, pictures pinned to the screens, and what the family's own services can do (abilities.py).

Each is ticked for one phone at a time, and none is to begin with. home_link_door.py has already
checked whose message it is.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from . import link_charts, link_seal as seal
from .abilities import Abilities
from .home_link import ABILITIES, CHARTS, EXTRAS, LOGOS, PHOTOS, PIN, SERVICES, SPOKEN, VISITORS, Phone, Refused
from .link_shared import rooms_picked
from .link_spoken import Spoken, after_a_restart, async_forget_spoken
from .logos import Logos, async_forget_logos
from .phone_pins import PhonePins, async_forget_phone_pins
from .visitors import Visitors, async_put_back

_LOGGER = logging.getLogger(__name__)
_MOST_ONCE = 40
NOT_CLEAR, FAILED, DOING = "not_clear", "failed", "doing"


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.home_link_visitors", private=True)


class Extras:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, save_links: Callable[[], Awaitable[None]]) -> None:
        self._hass, self._entry, self._save_links = hass, entry, save_links
        self._store = _store(hass, entry.entry_id)
        self._stays: dict[str, Any] = {}
        self._visitors = Visitors(hass, entry.options, self._stays, self._save_stays)
        self._spoken = Spoken(hass, entry.entry_id)
        self._logos = Logos(hass, entry)
        self._abilities = Abilities(hass, entry, save_links)
        self.pins = PhonePins(hass, entry)
        self._listeners: dict[str, bytes] = {}  # the phones that may read what's asked aloud, and the key to seal to
        self._doing: set[tuple[str, str]] = set()
        self._closed = False

    async def async_load(self) -> None:
        self._stays.update(await self._store.async_load() or {})
        await self._spoken.async_load(rooms_picked(self._entry.options))
        after_a_restart(self._hass)
        self._visitors.async_start()
        await self._logos.async_load()
        await self.pins.async_load()

    async def _save_stays(self) -> None:
        if not self._closed:
            await self._store.async_save(self._stays)

    async def async_finish(self) -> None:
        """What a phone's changing is finished and noted while that can still be written down."""
        await self._abilities.async_close()

    async def async_close(self) -> None:
        self._visitors.async_stop()
        self._closed = True
        await self._logos.async_close()
        await self.pins.async_close()
        await self._spoken.close()

    async def phones_changed(self, phones: Collection[Phone], keys: dict[str, dict[str, Any]]) -> None:
        """Every phone there is, with what each may do now."""
        may = lambda what: {each.id for each in phones if what in each.may.kinds and each.id in keys}  # noqa: E731
        self._listeners = {each: seal.from_text(keys[each]["seal"]) for each in may(SPOKEN)}
        await self._spoken.only(self._listeners, {each.id for each in phones})
        await self._visitors.only(may(VISITORS))
        await self._logos.only(may(LOGOS))
        await self._abilities.only(may(SERVICES) | may(PHOTOS))
        await self.pins.only({each.id: each.name for each in phones})  # one that's only been unticked leaves up what it pinned

    async def forget_own_stickers(self) -> None:
        """The last adult's phone has gone. Until then they stay, so getting a new one loses nothing."""
        if frames := self._frames():
            await frames.own.forget_all()

    def _frames(self) -> Any:
        from .frames import FRAMES

        return self._hass.data.get(FRAMES)

    # --- what was asked aloud --------------------------------------------------

    async def keep_spoken(self, question: str, answer: str, room: str, room_name: str) -> None:
        await self._spoken.keep(question, answer, room, room_name, self._listeners)

    async def forget_last_spoken(self, room: str) -> bool:
        return await self._spoken.forget_last(room)

    # --- a message -------------------------------------------------------------

    async def answer(self, phone: Phone, its: dict[str, Any], kind: str, body: dict[str, Any]) -> dict[str, Any]:
        ticked = phone.may.kinds & ({SERVICES, PHOTOS} if kind in ABILITIES else {kind} & set(EXTRAS))
        if phone.child or not phone.linked or not ticked:
            raise Refused("not_allowed")
        if kind in ABILITIES:
            return await self._abilities.answer(phone, its, kind, body)
        if kind == SPOKEN:
            return await self._spoken.fetch(phone.id, body)
        if kind == LOGOS:
            return await self._logos.answer(phone.id, body)
        if kind == PIN:
            if body.get("do") == "picture":  # changes nothing, so it's safe to ask twice
                return await self.pins.picture(body.get("id"))
            done = {"result": await self._once(phone, its, kind, body, None)} if "do" in body else {}
            return {**done, **await self.pins.look()}
        frames, more, asks = self._frames(), {}, any(key in body for key in (("do",) if kind == CHARTS else ("add", "end")))
        if asks and body.get("do") == "picture" and kind == CHARTS and frames:  # changes nothing, so it's safe to ask twice
            why, more = await link_charts.async_change(self._hass, frames, body)
            return {"result": _so(why), **more}
        if asks:
            more["result"] = await self._once(phone, its, kind, body, frames)
        if kind == VISITORS:
            return {**more, **self._visitors.every()}
        return {**more, **(link_charts.charts(frames) if frames else {"children": [], "stickers": {}, "own": [], "themes": []})}

    async def _once(self, phone: Phone, its: dict[str, Any], kind: str, body: dict[str, Any], frames: Any) -> dict[str, Any]:
        """A phone that never got its answer asks again with the same word, and a child mustn't
        get two stickers for one chore. What's being done and what's been done are kept apart, so
        nobody is told that something's done while it may still fail."""
        word = body.get("once")
        if not isinstance(word, str) or not 0 < len(word) <= 64 or not word.isprintable():
            return _so(NOT_CLEAR)
        if word in its.get("once", ()):
            return {"ok": True, "again": True}
        if (this := (phone.id, word)) in self._doing:
            return _so(DOING)
        self._doing.add(this)
        try:
            why = await self._do(phone, kind, body, frames)
            if why is None:
                its["once"] = [*its.get("once", ()), word][-_MOST_ONCE:]
                await self._save_links()
            return _so(why)
        except Exception:  # noqa: BLE001  each kind of thing at home fails in its own way
            _LOGGER.exception("What a phone asked for went wrong")
            return _so(FAILED)
        finally:
            self._doing.discard(this)

    async def _do(self, phone: Phone, kind: str, body: dict[str, Any], frames: Any) -> str | None:
        if kind == CHARTS:
            return (await link_charts.async_change(self._hass, frames, body))[0] if frames else FAILED
        if kind == PIN:
            return await self.pins.change(body, phone.id)
        if "add" in body:
            return await self._visitors.add(body["add"], phone.id)
        if not isinstance(body["end"], str):
            return NOT_CLEAR
        await self._visitors.end(body["end"])
        return None


def _so(why: str | None) -> dict[str, Any]:
    return {"ok": True} if why is None else {"ok": False, "why": why}


async def async_forget_extras(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Linked phones have been switched off, or Inglenook is being removed. The heating goes back."""
    store = _store(hass, entry.entry_id)
    if stays := await store.async_load():
        await async_put_back(hass, entry.options, stays)
    await store.async_remove()
    await async_forget_spoken(hass, entry.entry_id)
    await async_forget_logos(hass, entry.entry_id)
    await async_forget_phone_pins(hass, entry.entry_id)
