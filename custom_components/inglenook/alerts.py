"""Sends an alert to the phones the home chose, and finds out if it went."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

from homeassistant.core import HomeAssistant

from .safety import FAILED, SENT, TRYING

WAIT_SECONDS = 3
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
    try:
        await hass.services.async_call(
            "notify", phone, {"title": title, "message": message, "data": dict(how)}, blocking=True
        )
    except Exception:  # noqa: BLE001  any failure means this phone wasn't told
        return False
    return True


async def async_alert(hass: HomeAssistant, chosen: Sequence[str], title: str, message: str, *, quiet: bool = False) -> str:
    """Tell every phone at once. It waits a moment to hear whether that worked, so
    nobody is told help has been alerted when it hasn't."""
    how = QUIET if quiet else LOUD
    telling = [hass.async_create_task(async_tell(hass, phone, title, message, how)) for phone in chosen]
    done, still_trying = await asyncio.wait(telling, timeout=WAIT_SECONDS)
    if any(task.result() for task in done):
        return SENT
    return TRYING if still_trying else FAILED
