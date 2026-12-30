"""Services a family already has in Home Assistant, that have to be spoken to in their own way.

This is the only place in Inglenook where a service is named. Each has one file here, uses the
sign-in that Home Assistant's own integration already holds, and keeps no key of its own. Nothing
outside this folder knows which there are, and Inglenook is whole without any of them.

A connector is a class with FOUND and the four things abilities.Source has:

    LABEL  is for the settings page, in translations: options, services
    found(hass)  the ones set up here, as {config entry id: title}. The owner picks from these
    __init__(hass, entry, picked)  picked is the config entry ids the owner chose
    tick, abilities(), people(), run(), and async_close() if it needs one
"""
from __future__ import annotations

from typing import Any

CONNECTORS: dict[str, Any] = {}
