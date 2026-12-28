"""Hands the picture of the week to a TV, by whatever action the home has for that.

TVs and digital frames each take a picture in their own way, and Home Assistant has no one
action for it. So the owner picks the action, as in an automation, and this decides when to
run it: once something on the picture has changed, and never while somebody is watching or
the TV is asleep.

The action is given:

- `picture`, where the picture is on this machine
- `before`, whatever it kept in a variable called `sent` last time, so it can delete the
  old picture
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

_EVERY = timedelta(minutes=5)  # how often it looks for a good moment
_APART = timedelta(minutes=10)  # and no more often than this, so the wall isn't always changing
_SAY_SO_AFTER = timedelta(days=1)
NOT_SENT = "picture_not_sent"
_ASLEEP = ("off", "standby", "unavailable", "unknown")
_WATCHING = ("playing", "paused", "buffering")


async def async_valid(hass: HomeAssistant, actions: Any) -> list[dict[str, Any]] | None:
    """Ready to run, or None if Home Assistant doesn't understand it."""
    try:
        return await async_validate_actions_config(hass, cv.SCRIPT_SCHEMA(actions))
    except (vol.Invalid, ValueError, TypeError):
        return None


def good_moment(tv: State | None) -> bool:
    """Is it showing a picture already? One that's asleep might be woken by a new one."""
    if tv is None or tv.state in (*_ASLEEP, *_WATCHING):
        return False
    showing_art = tv.attributes.get("art_mode_status")
    return showing_art in (None, "on")


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.sent", private=True)


def _path(hass: HomeAssistant) -> Path:
    """Among Home Assistant's media, which needs a sign-in. Its www folder doesn't."""
    return Path(hass.config.media_dirs.get("local") or hass.config.path("media")) / "inglenook" / "week.jpg"


async def async_forget_sent(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()
    await hass.async_add_executor_job(lambda: _path(hass).unlink(missing_ok=True))


class Sender:
    def __init__(
        self, hass: HomeAssistant, entry_id: str, actions: list[dict[str, Any]], tv: str | None,
        draw: Callable[[], Awaitable[bytes | None]],
    ) -> None:
        self._hass, self._actions, self._tv, self._draw = hass, actions, tv, draw
        self._store = _store(hass, entry_id)
        self._script: Script | None = None
        self._kept: dict[str, Any] = {}
        self._waiting_since: datetime | None = None
        self._last_try: datetime | None = None
        self._busy = False
        self._stops: list[Callable[[], None]] = []

    async def async_start(self) -> None:
        if (ready := await async_valid(self._hass, self._actions)) is None:
            _LOGGER.error("The action that sends the picture isn't one Home Assistant knows")
            self._say(True)
            return
        self._script = Script(self._hass, ready, "Send the picture of the week", DOMAIN, log_exceptions=False)
        self._kept = await self._store.async_load() or {}

        async def look(*_: Any) -> None:
            await self._try()

        self._stops.append(async_track_time_interval(self._hass, look, _EVERY))
        if self._tv:
            self._stops.append(async_track_state_change_event(self._hass, self._tv, look))

    async def async_stop(self) -> None:
        for stop in self._stops:
            stop()
        self._stops = []
        if self._script:
            await self._script.async_stop()

    @callback
    def changed(self) -> None:
        """There's a new picture. It's drawn only when it's about to be sent."""
        self._waiting_since = self._waiting_since or dt_util.utcnow()
        self._hass.async_create_task(self._try())

    async def _try(self) -> None:
        now = dt_util.utcnow()
        if self._script is None or self._busy or self._waiting_since is None:
            return
        if self._last_try and now - self._last_try < _APART:
            return
        if self._tv and not good_moment(self._hass.states.get(self._tv)):
            return  # nothing is wrong, however long it takes
        self._busy, self._last_try, since = True, now, self._waiting_since
        self._waiting_since = None  # so one that changes meanwhile is sent next
        try:
            sent = await self._send()
        finally:
            self._busy = False
        if sent:
            self._say(False)
        else:
            self._waiting_since = since
            self._say(now - since > _SAY_SO_AFTER)

    async def _send(self) -> bool:
        if (drawn := await self._draw()) is None:
            return False
        path = _path(self._hass)

        def save() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(drawn)

        try:
            await self._hass.async_add_executor_job(save)
            done = await self._script.async_run({"picture": str(path), "before": self._kept.get("sent")}, Context())
        except Exception as err:  # noqa: BLE001  it's the owner's own action, and could be anything
            _LOGGER.warning("The picture of the week couldn't be sent: %s", type(err).__name__)
            return False
        sent = done.variables.get("sent") if done else None
        if done is None or _went_wrong(sent):
            _LOGGER.warning("The picture of the week wasn't taken by the TV")
            return False
        if sent is not None:
            self._kept = {"sent": sent}
            try:
                await self._store.async_save(self._kept)
            except Exception:  # noqa: BLE001  something that can't be written down
                _LOGGER.warning("What the TV answered couldn't be kept, so the old picture may stay on it")
        return True

    def _say(self, wrong: bool) -> None:
        if wrong:
            ir.async_create_issue(
                self._hass, DOMAIN, NOT_SENT, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=NOT_SENT
            )
        else:
            ir.async_delete_issue(self._hass, DOMAIN, NOT_SENT)


def _went_wrong(answer: Any) -> bool:
    """Some actions report an error in their answer instead of raising one."""
    if isinstance(answer, Mapping):
        return bool(answer.get("error")) or any(_went_wrong(value) for value in answer.values())
    return False
