"""Every timer running at home, for the family's screen.

Home Assistant keeps spoken timers in two places, going by the kind of speaker, and this
reads both. One started by touch goes in a list of Inglenook's own (timer_list.py), which
the same words work on: "how long is left on the pasta".
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic as _clock
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .planner import shown

LONGEST = 24 * 60 * 60
MOST = 20
_SPOKEN = "spoken"
_LISTS = "timer_list"
OURS = f"{DOMAIN}_timer_list"


@dataclass(frozen=True)
class Timer:
    key: str
    owner: str  # "spoken", or the list it's in
    name: str
    left: int
    paused: bool
    area_id: str | None

    def as_dict(self, hass: HomeAssistant) -> dict[str, Any]:
        area = self.area_id and ar.async_get(hass).async_get_area(self.area_id)
        return {
            "id": self.key, "owner": self.owner, "name": self.name, "left": self.left,
            "paused": self.paused, "area": self.area_id, "room": area.name if area else "",
        }


def running(hass: HomeAssistant) -> list[Timer]:
    """Every timer that is running or paused, the soonest first."""
    found = [
        Timer(t.id, _SPOKEN, shown(t.name or "", 40), t.seconds_left, not t.is_active, t.area_id)
        for t in _spoken(hass)
        if not t.conversation_command  # "turn the lamp off in 5 minutes" isn't one to show
    ]
    now, ours = dt_util.utcnow(), hass.data.get(OURS)
    for entry in er.async_get(hass).entities.values():
        if entry.domain != _LISTS or entry.disabled or not (each := _list(hass, entry.entity_id)):
            continue
        area_id = entry.area_id or _area_of(hass, entry.device_id)
        for t in each.timers:
            if t.status in ("active", "paused"):
                room = ours.rooms.get(t.timer_id) if each is ours else area_id
                left = round(t.remaining_at(now).total_seconds())
                found.append(
                    Timer(t.timer_id, entry.entity_id, shown(t.name or "", 40), left, t.status == "paused", room)
                )
    return sorted(found, key=lambda t: (t.left, t.key))


def _spoken(hass: HomeAssistant) -> list[Any]:
    manager = _manager(hass)
    return list(manager.timers.values()) if manager else []


def _manager(hass: HomeAssistant) -> Any | None:
    from homeassistant.components.intent.const import TIMER_DATA

    return hass.data.get(TIMER_DATA)


def _list(hass: HomeAssistant, entity_id: str) -> Any | None:
    component = hass.data.get(_LISTS)
    return component.get_entity(entity_id) if component else None


def _area_of(hass: HomeAssistant, device_id: str | None) -> str | None:
    device = device_id and dr.async_get(hass).async_get(device_id)
    return device.area_id if device else None


async def async_start(hass: HomeAssistant, seconds: int, name: str, room: str | None) -> str | None:
    """Its id, or None if it can't."""
    ours = hass.data.get(OURS)
    if ours is None or not 0 < seconds <= LONGEST or len(running(hass)) >= MOST:
        return None
    key = await ours.async_create_timer(name=shown(name, 40) or None, duration=timedelta(seconds=seconds))
    still = {t.key for t in running(hass)}
    ours.rooms = {**{k: where for k, where in ours.rooms.items() if k in still}, key: room}
    return key


async def async_change(hass: HomeAssistant, owner: str, key: str, do: str) -> bool:
    """Pause, carry on, add a minute or cancel. Only a timer that is showing."""
    if not any(t.key == key and t.owner == owner for t in running(hass)):
        return False
    who = _manager(hass) if owner == _SPOKEN else _list(hass, owner)
    if do == "add":
        await who.async_add_time(key, timedelta(minutes=1))
    else:
        await {"pause": who.async_pause_timer, "go": who.async_unpause_timer, "cancel": who.async_cancel_timer}[do](key)
    return True


class Watch:
    """Tells the open screens when a timer starts, changes or ends. Home Assistant has no
    one place to hear that from, so this looks once a second while a screen is open."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._listeners: list[Callable[[list[Timer], list[Timer]], None]] = []
        self._stop: Callable[[], None] | None = None
        self._seen: dict[str, tuple[Timer, float]] = {}

    @callback
    def listen(self, listener: Callable[[list[Timer], list[Timer]], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        if self._stop is None:
            self._seen = self._look()
            self._stop = async_track_time_interval(self._hass, self._check, timedelta(seconds=1))

        @callback
        def stop() -> None:
            self._listeners.remove(listener)
            if not self._listeners and self._stop:
                self._stop()
                self._stop = None

        return stop

    def _look(self) -> dict[str, tuple[Timer, float]]:
        """Each timer, and when it's due if it's running."""
        now = _clock()
        return {t.key: (t, 0.0 if t.paused else now + t.left) for t in running(self._hass)}

    @callback
    def _check(self, _now: object = None) -> None:
        before, self._seen, now = self._seen, self._look(), _clock()
        # Gone when it was due, so it finished. Gone sooner, so somebody cancelled it
        done = [t for key, (t, due) in before.items() if key not in self._seen and due and due - now < 1.5]
        same = before.keys() == self._seen.keys() and all(
            before[key][0].paused == t.paused and abs(before[key][1] - due) < 2
            for key, (t, due) in self._seen.items()
        )
        if not same or done:
            timers = [t for t, _ in self._seen.values()]
            for listener in list(self._listeners):
                listener(timers, done)
