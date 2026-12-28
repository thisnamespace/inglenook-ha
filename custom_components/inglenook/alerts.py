"""Sends an alert to the phones the home chose, and finds out if it went."""
from __future__ import annotations

import asyncio
from collections.abc import Sequence

from homeassistant.core import HomeAssistant

from .safety import FAILED, SENT, TRYING

WAIT_SECONDS = 3
_PREFIX = "mobile_app_"
# Heard through silent mode, on iPhone and Android, if the phone allows it
_LOUD = {
    "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}},
    "ttl": 0,
    "priority": "high",
    "channel": "alarm_stream",
}
# Shown at once, with no sound
_QUIET = {"push": {"sound": "none", "interruption-level": "time-sensitive"}, "ttl": 0, "priority": "high", "channel": "Inglenook silent", "importance": "low"}


def phones(hass: HomeAssistant) -> dict[str, str]:
    """The phones with Home Assistant's app, and a readable name for each."""
    services = hass.services.async_services().get("notify", {})
    return {
        name: name.removeprefix(_PREFIX).replace("_", " ").capitalize()
        for name in sorted(services)
        if name.startswith(_PREFIX)
    }


async def async_alert(hass: HomeAssistant, chosen: Sequence[str], title: str, message: str, *, quiet: bool = False) -> str:
    """Tell every phone at once. It waits a moment to hear whether that worked, so
    nobody is told help has been alerted when it hasn't."""

    async def tell(phone: str) -> bool:
        try:
            await hass.services.async_call(
                "notify", phone, {"title": title, "message": message, "data": _QUIET if quiet else _LOUD}, blocking=True
            )
        except Exception:  # noqa: BLE001  any failure means this phone wasn't told
            return False
        return True

    telling = [hass.async_create_task(tell(phone)) for phone in chosen]
    done, still_trying = await asyncio.wait(telling, timeout=WAIT_SECONDS)
    if any(task.result() for task in done):
        return SENT
    return TRYING if still_trying else FAILED
