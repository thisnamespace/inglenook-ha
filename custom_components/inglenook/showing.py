"""Puts a camera on a screen in the same room, for a while.

The home picks the cameras and the screens. Nothing here works until it has. A screen
is either a player that can take a video stream, or a Home Assistant dashboard, which
watches a sensor that says which camera to show.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_CAMERA_DASHBOARDS,
    CONF_CAMERA_MINUTES,
    CONF_CAMERA_PLAYERS,
    CONF_CAMERAS,
    DEFAULT_CAMERA_MINUTES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Sent with the room and its camera, or None, for the family's screen (board.py)
CAMERA_CHANGED = f"{DOMAIN}_camera_changed"
SCREENS: HassKey[dict[str, Screens]] = HassKey(f"{DOMAIN}_screens")


@dataclass
class _Showing:
    camera: str
    players: list[str]
    cancel: Callable[[], None]


class Screens:
    """What each room's screens are showing."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        kept = entry.options.get(CONF_CAMERAS, {})
        self._hass = hass
        self._cameras: list[str] = kept.get(CONF_CAMERAS, [])
        self._players: list[str] = kept.get(CONF_CAMERA_PLAYERS, [])
        self.dashboards: list[str] = kept.get(CONF_CAMERA_DASHBOARDS, [])
        self.minutes = int(kept.get(CONF_CAMERA_MINUTES, DEFAULT_CAMERA_MINUTES))
        self._showing: dict[str, _Showing] = {}
        self._listeners: list[Callable[[], None]] = []

    def names(self) -> dict[str, str]:
        """What each picked camera may be called. A name two share is left out."""
        found: dict[str, str] = {}
        shared: set[str] = set()
        registry = er.async_get(self._hass)
        for camera in self._cameras:
            state, entry = self._hass.states.get(camera), registry.async_get(camera)
            names = {state.name} if state else set()
            names |= {alias for alias in (entry.aliases if entry else ()) if isinstance(alias, str)}
            for name in names:
                if found.setdefault(name, camera) != camera:
                    shared.add(name)
        return {name: camera for name, camera in found.items() if name not in shared}

    def has_screen(self, area_id: str | None) -> bool:
        return bool(area_id) and (area_id in self.dashboards or bool(self._players_in(area_id)))

    def _players_in(self, area_id: str) -> list[str]:
        entities, devices = er.async_get(self._hass), dr.async_get(self._hass)
        found = []
        for player in self._players:
            entry = entities.async_get(player)
            device = devices.async_get(entry.device_id) if entry and entry.device_id else None
            if entry and (entry.area_id or (device.area_id if device else None)) == area_id:
                found.append(player)
        return found

    def on_screen(self, area_id: str | None) -> str | None:
        shown = self._showing.get(area_id or "")
        return shown.camera if shown else None

    async def show(self, camera: str, area_id: str) -> bool:
        """Put it up. False if there's no picture to show, or no screen took it."""
        state = self._hass.states.get(camera)
        if state is None or state.state in ("unavailable", "unknown", "off"):
            return False
        await self.hide(area_id)
        took = [player for player in self._players_in(area_id) if await self._play(camera, player)]
        if not took and area_id not in self.dashboards:
            return False

        async def time_is_up(_now: object) -> None:
            await self.hide(area_id)

        self._showing[area_id] = _Showing(
            camera, took, async_call_later(self._hass, self.minutes * 60, time_is_up)
        )
        self._tell(area_id)
        return True

    async def _play(self, camera: str, player: str) -> bool:
        try:
            await self._hass.services.async_call(
                "camera", "play_stream", {"entity_id": camera, "media_player": player}, blocking=True
            )
        except Exception:  # noqa: BLE001  each camera and player fails in its own way
            _LOGGER.debug("A screen would not take the picture")
            return False
        return True

    async def hide(self, area_id: str) -> None:
        shown = self._showing.pop(area_id, None)
        if shown is None:
            return
        shown.cancel()
        self._tell(area_id)
        for player in shown.players:
            try:
                await self._hass.services.async_call(
                    "media_player", "media_stop", {"entity_id": player}, blocking=True
                )
            except Exception:  # noqa: BLE001
                _LOGGER.debug("A screen would not stop showing the picture")

    async def hide_all(self) -> None:
        for area_id in list(self._showing):
            await self.hide(area_id)

    @callback
    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _tell(self, area_id: str) -> None:
        async_dispatcher_send(self._hass, CAMERA_CHANGED, area_id)
        for listener in list(self._listeners):
            listener()
