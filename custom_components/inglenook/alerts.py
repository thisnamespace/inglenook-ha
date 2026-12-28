"""Sends an alert to the phones the home chose, and finds out if it went."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from typing import Any

from homeassistant.core import HomeAssistant

from .safety import FAILED, SENT, TRYING

WAIT_SECONDS = 3
TRIES, TRY_AGAIN = 6, 20
_PREFIX = "mobile_app_"
# Heard through silent mode, on iPhone and Android, if the phone allows it
LOUD = {
    "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}},
    "ttl": 0,
    "priority": "high",
    "channel": "alarm_stream",
}
# An ordinary notification, that a phone may keep quiet about at night
PLAIN: dict[str, Any] = {"channel": "Inglenook"}
# Shown at once, with no sound
QUIET = {"push": {"sound": "none", "interruption-level": "time-sensitive"}, "ttl": 0, "priority": "high", "channel": "Inglenook silent", "importance": "low"}


# When Apple's or Google's service turns a message away, Home Assistant writes that in its
# log and calls the message sent. So its log is listened to while one of ours is going out.
# The variable belongs to the task sending it, so nobody else's failure is counted.
_REFUSED: ContextVar[list[str] | None] = ContextVar("inglenook_refused", default=None)
_PUSH_LOG = "homeassistant.components.mobile_app.notify"


class _Refusals(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if (heard := _REFUSED.get()) is not None and record.levelno >= logging.WARNING:
            heard.append(record.levelname)


_HEARING = _Refusals()


def phones(hass: HomeAssistant) -> dict[str, str]:
    """The phones with Home Assistant's app, and a readable name for each."""
    services = hass.services.async_services().get("notify", {})
    return {
        name: name.removeprefix(_PREFIX).replace("_", " ").capitalize()
        for name in sorted(services)
        if name.startswith(_PREFIX)
    }


async def async_tell(hass: HomeAssistant, phone: str, title: str, message: str, how: Mapping[str, Any]) -> bool:
    """Tell one phone. Whether it was handed over, which isn't the same as seen."""
    logging.getLogger(_PUSH_LOG).addHandler(_HEARING)  # adding it twice does nothing
    refused: list[str] = []
    before = _REFUSED.set(refused)
    try:
        await hass.services.async_call(
            "notify", phone, {"title": title, "message": message, "data": dict(how)}, blocking=True
        )
    except Exception:  # noqa: BLE001  any failure means this phone wasn't told
        return False
    finally:
        _REFUSED.reset(before)
    return not refused


async def async_keep_telling(hass: HomeAssistant, phone: str, title: str, message: str, how: Mapping[str, Any], *, tries: int = TRIES) -> bool:
    """The same, until it goes. The internet may be back in a minute."""
    for attempt in range(tries):
        if attempt:
            await asyncio.sleep(TRY_AGAIN)
        if await async_tell(hass, phone, title, message, how):
            return True
    return False


async def async_alert(hass: HomeAssistant, chosen: Sequence[str], title: str, message: str, *, quiet: bool = False) -> str:
    """Tell every phone at once. It waits a moment to hear whether that worked, so
    nobody is told help has been alerted when it hasn't."""
    how = QUIET if quiet else LOUD
    first = [asyncio.Event() for _ in chosen]
    worked: list[bool] = []

    async def tell(phone: str, tried: asyncio.Event) -> None:
        worked.append(await async_tell(hass, phone, title, message, how))
        tried.set()
        if not worked[-1]:
            # It says now that it didn't work, and carries on behind the scenes
            await asyncio.sleep(TRY_AGAIN)
            await async_keep_telling(hass, phone, title, message, how, tries=TRIES - 1)

    for phone, tried in zip(chosen, first, strict=True):
        hass.async_create_background_task(tell(phone, tried), "inglenook alert")
    try:
        async with asyncio.timeout(WAIT_SECONDS):
            for tried in first:
                await tried.wait()
    except TimeoutError:
        return SENT if any(worked) else TRYING
    return SENT if any(worked) else FAILED
