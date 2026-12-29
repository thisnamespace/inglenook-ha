"""Each child's chores, the stickers they've picked, and the frame on their wall.

A grown-up says a chore is done, on their own phone, and the child picks a sticker for it.
The frame only shows that. So:

- Giving a sticker needs somebody signed in to Home Assistant. A wall screen's link can't, and
  neither can the frame.
- The frame has a key of its own, that works on the home network only. It gets the picture of
  one child, and turns the lamps the owner picked, in that child's own room, up, down, on or
  off. Nothing else in Home Assistant is behind it.
- Only a fingerprint of the key is kept, so it's shown once.
- A missed chore is never recorded or shown. Yesterday's chores are simply gone.
- It's all kept on this machine, never sent to an AI, and deleted with the child's settings.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import secrets
from collections import Counter
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import frame_picture
from .const import (
    CHILD,
    CONF_CHILD_CHORES,
    CONF_CHILD_GOAL,
    CONF_CHILD_LAMPS,
    CONF_CHILD_NAME,
    CONF_CHILD_REWARD,
    CONF_CHILD_ROOM,
    DOMAIN,
)
from .links import at_home, fingerprint

_LOGGER = logging.getLogger(__name__)

FRAMES = f"{DOMAIN}_frames"
_READY = f"{DOMAIN}_frames_ready"
LAMPS_DO = ("toggle", "dimmer", "brighter")
_STEP, _DIMMEST = 20, 5  # per cent
_MOST_KEPT = 200  # stickers past the reward, if nobody ever starts again
_WAIT_AFTER_A_WRONG_KEY = 1


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.stickers", private=True)


class Frames:
    """The children the owner has set up, and what each has earned."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass, self._entry = hass, entry
        self._store = _store(hass, entry.entry_id)
        self._kept: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        self._kept = await self._store.async_load() or {}
        await self.async_tidy()

    async def async_tidy(self) -> None:
        """A child taken out of the settings takes everything with them."""
        gone = self._kept.keys() - self._children().keys()
        if gone:
            for each in gone:
                self._kept.pop(each)
            await self._save()

    def _children(self) -> dict[str, ConfigSubentry]:
        return {key: each for key, each in self._entry.subentries.items() if each.subentry_type == CHILD}

    def _of(self, child: str) -> dict[str, Any]:
        return self._kept.setdefault(child, {})

    async def _save(self) -> None:
        await self._store.async_save(self._kept)

    def _today(self, child: str) -> dict[str, str]:
        """What's done today. Another day's isn't, and isn't mentioned."""
        done = self._of(child).get("today", {})
        return done.get("done", {}) if done.get("date") == dt_util.now().date().isoformat() else {}

    def every(self) -> list[str]:
        return list(self._children())

    def child(self, child: str) -> dict[str, Any] | None:
        """All there is to draw, or to show on a phone."""
        if (found := self._children().get(child)) is None:
            return None
        settings, kept, done = found.data, self._of(child), self._today(child)
        goal = int(settings.get(CONF_CHILD_GOAL, frame_picture.MOST_STICKERS))
        return {
            "id": child,
            "name": settings[CONF_CHILD_NAME],
            "chores": [{"text": chore, "sticker": done.get(chore)} for chore in settings.get(CONF_CHILD_CHORES, [])][: frame_picture.MOST_CHORES],
            "theme": kept.get("theme", frame_picture.THEMES[0]),
            "reward": settings.get(CONF_CHILD_REWARD, ""),
            "goal": goal,
            "path": kept.get("path", []),
            "lamps": bool(self._lamps(found)),
            # What they pick most comes first on the sheet
            "liked": [name for name, _ in Counter(kept.get("liked", {})).most_common(12)],
            "framed": "key" in kept,
        }

    async def give(self, child: str, chore: str, sticker: str) -> bool:
        """The sticker they picked for a chore. Picking again changes it."""
        known = self.child(child)
        if known is None or chore not in [each["text"] for each in known["chores"]] or sticker not in frame_picture.stickers():
            return False
        kept, done = self._of(child), dict(self._today(child))
        path = kept.setdefault("path", [])
        if (before := done.get(chore)) in path:
            path[len(path) - 1 - path[::-1].index(before)] = sticker
        else:
            path.append(sticker)
            del path[:-_MOST_KEPT]
        kept["today"] = {"date": dt_util.now().date().isoformat(), "done": {**done, chore: sticker}}
        liked = kept.setdefault("liked", {})
        liked[sticker] = liked.get(sticker, 0) + 1
        await self._save()
        return True

    async def take_back(self, child: str, chore: str) -> bool:
        """Ticked by mistake."""
        done = dict(self._today(child)) if self.child(child) else {}
        if (sticker := done.pop(chore, None)) is None:
            return False
        kept = self._of(child)
        if sticker in kept["path"]:
            kept["path"].pop(len(kept["path"]) - 1 - kept["path"][::-1].index(sticker))
        kept["today"]["done"] = done
        await self._save()
        return True

    async def theme(self, child: str, theme: str) -> bool:
        if self.child(child) is None or theme not in frame_picture.THEMES:
            return False
        self._of(child)["theme"] = theme
        await self._save()
        return True

    async def start_again(self, child: str) -> bool:
        """They've had their reward. Any stickers past it count towards the next."""
        if (known := self.child(child)) is None or len(known["path"]) < known["goal"]:
            return False
        self._of(child)["path"] = known["path"][known["goal"]:]
        await self._save()
        return True

    async def make_key(self, child: str) -> str | None:
        """A new key for this child's frame. The one before it stops working."""
        if self.child(child) is None:
            return None
        key = secrets.token_urlsafe(32)
        self._of(child)["key"] = fingerprint(key)
        await self._save()
        return key

    async def remove_key(self, child: str) -> None:
        if self._kept.get(child, {}).pop("key", None):
            await self._save()

    def find(self, key: str) -> str | None:
        """Whose frame this is."""
        given = fingerprint(key)
        for child in self._children():
            if secrets.compare_digest(self._of(child).get("key", ""), given):
                return child
        return None

    # --- lamps ----------------------------------------------------------------

    def _lamps(self, child: ConfigSubentry) -> list[State]:
        """The lamps picked, that are lights, and that are in this child's own room now. A
        plug or a lock can't be here, whatever was picked."""
        room = child.data.get(CONF_CHILD_ROOM)
        return [
            state
            for each in child.data.get(CONF_CHILD_LAMPS, [])
            if each.startswith("light.") and room and _room_of(self._hass, each) == room and (state := self._hass.states.get(each))
        ]

    async def press(self, child: str, do: str) -> bool:
        lamps = self._lamps(self._children()[child])
        if not lamps or do not in LAMPS_DO:
            return False
        lit = [each for each in lamps if each.state == "on"]
        if do == "toggle":
            service, wanted, data = "turn_off" if lit else "turn_on", lit or lamps, {}
        elif not lit:
            if do == "dimmer":
                return True  # they're off already
            service, wanted, data = "turn_on", lamps, {"brightness_pct": _STEP}
        else:
            now = max(round((each.attributes.get("brightness") or 255) / 2.55) for each in lit)
            then = max(_DIMMEST, min(100, now + (_STEP if do == "brighter" else -_STEP)))
            service, wanted, data = "turn_on", lit, {"brightness_pct": then}
        try:
            async with asyncio.timeout(10):
                await self._hass.services.async_call("light", service, {"entity_id": [each.entity_id for each in wanted], **data}, blocking=True)
        except Exception:  # noqa: BLE001  each kind of lamp fails in its own way
            _LOGGER.warning("A lamp didn't do what a child's frame asked")
            return False
        return True


def _room_of(hass: HomeAssistant, entity_id: str) -> str | None:
    if (entry := er.async_get(hass).async_get(entity_id)) is None:
        return None
    if entry.area_id or not entry.device_id:
        return entry.area_id
    device = dr.async_get(hass).async_get(entry.device_id)
    return device.area_id if device else None


async def async_forget_stickers(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()


async def async_open_frames(hass: HomeAssistant, entry: ConfigEntry) -> None:
    frames = hass.data[FRAMES] = Frames(hass, entry)
    await frames.async_load()
    if hass.data.get(_READY):
        return
    hass.data[_READY] = True
    for command in (_read, _give, _take_back, _theme, _start_again, _picture, _key):
        websocket_api.async_register_command(hass, command)
    for view in (MarkView, PictureView, LampsView):
        hass.http.register_view(view)


@callback
def async_close_frames(hass: HomeAssistant) -> None:
    hass.data.pop(FRAMES, None)


# --- for a grown-up, signed in ------------------------------------------------

def _command(name: str, **more: Any) -> Any:
    return websocket_api.websocket_command({vol.Required("type"): f"inglenook/stickers{name}", **{vol.Required(key): kind for key, kind in more.items()}})


def _frames(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> Frames | None:
    if (frames := hass.data.get(FRAMES)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Inglenook isn't running")
    return frames


def _said(frames: Frames, connection: websocket_api.ActiveConnection, msg: dict[str, Any], did: bool) -> None:
    if did:
        connection.send_result(msg["id"], frames.child(msg["child"]))
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "That didn't work")


@_command("")
@websocket_api.async_response
async def _read(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        pack = await hass.async_add_executor_job(frame_picture.pack)
        connection.send_result(
            msg["id"],
            {
                "children": [frames.child(each) for each in frames.every()],
                "groups": pack["groups"], "across": pack["across"], "themes": frame_picture.THEMES,
            },
        )


@_command("/give", child=str, chore=str, sticker=str)
@websocket_api.async_response
async def _give(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        await hass.async_add_executor_job(frame_picture.pack)
        _said(frames, connection, msg, await frames.give(msg["child"], msg["chore"], msg["sticker"]))


@_command("/take_back", child=str, chore=str)
@websocket_api.async_response
async def _take_back(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.take_back(msg["child"], msg["chore"]))


@_command("/theme", child=str, theme=str)
@websocket_api.async_response
async def _theme(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.theme(msg["child"], msg["theme"]))


@_command("/start_again", child=str)
@websocket_api.async_response
async def _start_again(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.start_again(msg["child"]))


@_command("/picture", child=str)
@websocket_api.async_response
async def _picture(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the frame shows now, in the colours it really has."""
    if frames := _frames(hass, connection, msg):
        child = frames.child(msg["child"])
        raw = child and await hass.async_add_executor_job(lambda: frame_picture.draw(child, inks=frame_picture.SEEN))
        connection.send_result(msg["id"], raw and base64.b64encode(raw).decode())


@_command("/key", child=str, do=vol.In(["make", "remove"]))
@websocket_api.require_admin
@websocket_api.async_response
async def _key(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The frame's own address, shown once. Only an administrator may."""
    if frames := _frames(hass, connection, msg):
        key = None
        if msg["do"] == "make":
            if (key := await frames.make_key(msg["child"])) is None:
                connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There's no such child")
                return
        else:
            await frames.remove_key(msg["child"])
        connection.send_result(msg["id"], {"path": key and f"/api/inglenook/frame/{key}"})


# --- for the frame ------------------------------------------------------------

class _FrameView(HomeAssistantView):
    requires_auth = False  # the key is what lets it in, and only to what's here

    async def _whose(self, request: web.Request, key: str) -> tuple[Frames, dict[str, Any]] | None:
        hass = request.app["hass"]
        frames: Frames | None = hass.data.get(FRAMES)
        if frames is None or not at_home(hass, request):
            return None
        child = frames.find(key)
        if child is None or (known := frames.child(child)) is None:
            await asyncio.sleep(_WAIT_AFTER_A_WRONG_KEY)
            return None
        return frames, known


class MarkView(_FrameView):
    """A few letters that change when the picture does, so the frame needn't redraw. Such a
    screen flashes for 20 seconds when it changes."""

    url = "/api/inglenook/frame/{key}/mark"
    name = "api:inglenook:frame:mark"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        return web.Response(text=_mark(found[1]), headers={"Cache-Control": "no-store"})


class PictureView(_FrameView):
    url = "/api/inglenook/frame/{key}/picture.png"
    name = "api:inglenook:frame:picture"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        raw = await request.app["hass"].async_add_executor_job(frame_picture.draw, found[1])
        return web.Response(body=raw, content_type="image/png", headers={"Cache-Control": "no-store"})


class LampsView(_FrameView):
    url = "/api/inglenook/frame/{key}/lamps/{do}"
    name = "api:inglenook:frame:lamps"

    async def post(self, request: web.Request, key: str, do: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        frames, child = found
        return web.Response(status=204 if await frames.press(child["id"], do) else 409)


def _mark(child: dict[str, Any]) -> str:
    drawn = {key: value for key, value in child.items() if key not in ("liked", "framed", "id")}
    return hashlib.sha256(repr(sorted(drawn.items())).encode()).hexdigest()[:12]
