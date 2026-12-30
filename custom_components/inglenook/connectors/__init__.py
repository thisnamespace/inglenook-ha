"""Services a family already has in Home Assistant, that have to be spoken to in their own way.

This is the only place in Inglenook where a service is named. Each has one file here, uses the
sign-in that Home Assistant's own integration already holds, and keeps no key of its own. Nothing
outside this folder knows which there are, and Inglenook is whole without any of them.

A connector is a class with these, and a label in translations under services:

    async found(hass)  what there is here to pick from, as {id: title}
    __init__(hass, entry, picked)  picked is the ids the owner chose
    tick, abilities(), people() and run(), as abilities.Source has them, and async_close() if it needs one
    async forget(hass, entry_id)  only if it keeps anything: when nothing's picked any more, or Inglenook is removed
"""
from __future__ import annotations

from typing import Any

from .films import Films
from .photos import Photos

# Services that don't say what sort they are, and have been looked at. A script may ask these as well (script_check.py)
SCRIPTS_MAY_ASK = frozenset({"ombi"})

CONNECTORS: dict[str, Any] = {"photos": Photos, "films": Films}


async def async_forget_services(hass: Any, entry_id: str) -> None:
    for each in CONNECTORS.values():
        if forget := getattr(each, "forget", None):
            await forget(hass, entry_id)
