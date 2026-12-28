"""Keeps the alarms and reminders, and rings them in the room they were set in.

They're kept on this machine, so a restart doesn't lose one, and each is deleted once it
has rung. One that was due while Home Assistant was off rings when it's back, if that's
soon enough to be any use.

An alarm rings until somebody in the room stops it, for 10 minutes at most. A reminder is
said, and said once more a minute later if nobody has answered.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import aloud
from .clock_words import next_time
from .const import DOMAIN
from .reminder_words import ALARM, Shown, say_ringing

_LOGGER = logging.getLogger(__name__)

REMINDERS = f"{DOMAIN}_reminders"
RINGING = f"{DOMAIN}_ringing"  # sent when one starts or stops in a room
MOST = 50
RING_FOR = timedelta(minutes=10)
STILL_USEFUL = timedelta(minutes=30)
_BETWEEN = 4  # seconds of quiet, so "stop" can be heard
_SAY_AGAIN = 60
_WORDS_EVERY = 4  # rings, so it isn't talking the whole time
_TRY_FOR = 90


@dataclass(frozen=True)
class Kept:
    id: str
    kind: str
    at: datetime
    area_id: str
    days: tuple[int, ...] = ()
    what: str = ""
    who: str = ""
    child: bool = False
    snoozed: bool = False  # a one-off, standing in for one that has rung

    def shown(self) -> Shown:
        return Shown(self.kind, self.at, self.days, self.what, self.who)


@dataclass
class Ringing:
    item: Kept
    stopped: bool = False
    another_due: bool = False
    owner_told: bool = False
    stir: asyncio.Event = field(default_factory=asyncio.Event)

    def stop(self) -> None:
        self.stopped = True
        self.stir.set()


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.reminders", private=True)


async def async_forget_reminders(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()


class Reminders:
    def __init__(self, hass: HomeAssistant, entry_id: str, nearby: Callable[[str], Sequence[str]]) -> None:
        self._hass = hass
        self._store = _store(hass, entry_id)
        self._nearby = nearby  # the room, then any that share its space
        self._kept: dict[str, Kept] = {}
        self._ringing: dict[str, Ringing] = {}
        self._cancel_next: Callable[[], None] | None = None
        self._tasks: set[asyncio.Task] = set()

    async def async_load(self) -> None:
        """Before anything can be added, or saving that would lose the rest."""
        for key, raw in (await self._store.async_load() or {}).items():
            try:
                self._kept[key] = Kept(**{**raw, "at": dt_util.as_local(datetime.fromisoformat(raw["at"])), "days": tuple(raw["days"])})
            except (KeyError, TypeError, ValueError):
                _LOGGER.warning("Left out an alarm or reminder that couldn't be read")

    async def async_start(self) -> None:
        """Called once Home Assistant is up, so there are speakers to ring on."""
        now = dt_util.now()
        for item in list(self._kept.values()):
            if now.timestamp() - item.at.timestamp() > STILL_USEFUL.total_seconds():
                _LOGGER.warning("An alarm or reminder was missed while Home Assistant was off")
                self._tell_the_owner(item)
                self._move_on(item, now)
        await self._save()
        self._plan()

    async def async_stop(self) -> None:
        """For a restart or a change of settings. Whatever is ringing is still kept, so
        it rings again afterwards."""
        if self._cancel_next:
            self._cancel_next()
            self._cancel_next = None
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def in_rooms(self, rooms: Sequence[str]) -> list[Kept]:
        """What's set here, the soonest first. Only this room's, since a reminder set in
        a bedroom isn't for the kitchen to read out."""
        return sorted((k for k in self._kept.values() if k.area_id in rooms), key=lambda k: k.at.timestamp())

    def is_full(self) -> bool:
        return len(self._kept) >= MOST

    async def add(self, item: Kept) -> None:
        self._kept[item.id] = item
        await self._save()
        self._plan()

    async def remove(self, items: Sequence[Kept]) -> None:
        for item in items:
            self._kept.pop(item.id, None)
            if (now := self._ringing.get(item.area_id)) and now.item.id == item.id:
                now.stop()
        await self._save()
        self._plan()

    def ringing_near(self, rooms: Sequence[str]) -> Ringing | None:
        return next((self._ringing[room] for room in rooms if room in self._ringing), None)

    async def stop(self, ringing: Ringing) -> None:
        ringing.stop()

    async def snooze(self, ringing: Ringing, minutes: int) -> None:
        if ringing.stopped:
            return  # a second tap, or one from another screen
        ringing.stop()
        # Real minutes, even across a change of the clocks
        later = dt_util.as_local(dt_util.utcnow() + timedelta(minutes=minutes))
        await self.add(replace(ringing.item, id=uuid4().hex, at=later, days=(), snoozed=True))

    # --- keeping time -------------------------------------------------------

    async def _save(self) -> None:
        await self._store.async_save(
            {key: {**asdict(item), "at": item.at.isoformat(), "days": list(item.days)} for key, item in self._kept.items()}
        )

    @callback
    def _plan(self) -> None:
        """Wake up for the next one. One that's due in a room where another is ringing
        waits for it, and this is called again when that ends."""
        if self._cancel_next:
            self._cancel_next()
            self._cancel_next = None
        now = dt_util.utcnow()
        if waiting := [item.at for item in self._kept.values() if item.at > now or item.area_id not in self._ringing]:
            soonest = min(waiting, key=datetime.timestamp)
            self._cancel_next = async_track_point_in_utc_time(self._hass, self._due, dt_util.as_utc(soonest))

    @callback
    def _due(self, _now: datetime) -> None:
        self._cancel_next = None
        now = dt_util.utcnow()
        for item in sorted(self._kept.values(), key=lambda k: (k.at.timestamp(), k.kind != ALARM)):
            if item.at > now:
                continue
            if there := self._ringing.get(item.area_id):
                if there.item.id != item.id:
                    there.another_due = True
                    there.stir.set()
                continue
            ringing = self._ringing[item.area_id] = Ringing(item)
            task = self._hass.async_create_background_task(self._ring(ringing), "inglenook alarm")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        self._plan()

    @callback
    def _move_on(self, item: Kept, now: datetime) -> None:
        """It has had its turn: on to the next day it's for, or gone."""
        if self._kept.pop(item.id, None) and item.days:
            self._kept[item.id] = replace(item, at=next_time(item.at.time(), item.days, now))

    async def _ring(self, ringing: Ringing) -> None:
        item = ringing.item
        async_dispatcher_send(self._hass, RINGING, item.area_id)
        try:
            heard = await self._sound(ringing)
        finally:
            if self._ringing.get(item.area_id) is ringing:
                del self._ringing[item.area_id]
            async_dispatcher_send(self._hass, RINGING, item.area_id)
        # Not reached if this was cut short by a restart, so it's still kept
        if not heard and not ringing.stopped and not ringing.owner_told:
            self._tell_the_owner(item)
        self._move_on(item, dt_util.now())
        await self._save()
        self._plan()

    async def _sound(self, ringing: Ringing) -> bool:
        """Whether any speaker played it."""
        item, clock = ringing.item, self._hass.loop.time
        started, times, heard = clock(), 0, False
        while not ringing.stopped and clock() - started < RING_FOR.total_seconds():
            if not heard and not ringing.owner_told and clock() - started > _TRY_FOR:
                # Said early, and it carries on trying in case the speaker comes back
                ringing.owner_told = True
                self._tell_the_owner(item)
            speaker = self._speaker(item.area_id)
            if speaker is None:
                await self._wait(ringing, 1)
                continue
            words = say_ringing(item.kind, item.what, item.who, item.at, dt_util.now(), child=item.child)
            if item.kind == ALARM:
                played = await aloud.async_say(
                    self._hass, speaker, words if times % _WORDS_EVERY == 0 else "", sound=aloud.ALARM_SOUND, at_least=aloud.WAKING
                )
            else:
                played = await aloud.async_say(self._hass, speaker, words) or (
                    # With no voice to say it in, a chime is better than silence
                    await aloud.async_say(self._hass, speaker, "", sound=aloud.ALARM_SOUND)
                )
            heard = heard or played
            times += played
            if item.kind != ALARM and (times >= 2 or times and ringing.another_due):
                break
            await self._wait(ringing, _BETWEEN if item.kind == ALARM or not played else _SAY_AGAIN)
            if item.kind != ALARM and times and ringing.another_due:
                break
        return heard

    async def _wait(self, ringing: Ringing, seconds: float) -> None:
        try:
            await asyncio.wait_for(ringing.stir.wait(), seconds)
        except TimeoutError:
            pass
        ringing.stir.clear()

    def _speaker(self, area_id: str) -> aloud.Speaker | None:
        """The room's own, or one that shares its space. Not while somebody is talking to
        any of them, since that may be to say "stop"."""
        near = [s for s in aloud.speakers(self._hass, self._nearby(area_id)) if aloud.is_there(self._hass, s)]
        if near and all(aloud.is_free(self._hass, speaker) for speaker in near):
            return near[0]
        return None

    def _tell_the_owner(self, item: Kept) -> None:
        """An alarm nobody heard shouldn't fail quietly."""
        from homeassistant.components import persistent_notification

        area = ar.async_get(self._hass).async_get_area(item.area_id)
        where = f" in the {area.name}" if area else ""
        persistent_notification.async_create(
            self._hass,
            f"The {item.kind} for {item.at:%H:%M}{where} couldn't be heard. Check the speaker there is on and connected.",
            title="An alarm didn't ring" if item.kind == ALARM else "A reminder wasn't said",
            notification_id=f"{DOMAIN}_missed_{item.id}",
        )


def new(kind: str, at: datetime, area_id: str, **more: Any) -> Kept:
    return Kept(uuid4().hex, kind, at, area_id, **more)
