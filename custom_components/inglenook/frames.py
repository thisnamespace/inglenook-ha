"""Each child's chores, the stickers they've picked, and the frame on their wall.

A grown-up says a chore is done, on their own phone, and the child picks a sticker for it.
Enough of them earn a present the grown-up chose beforehand. The frame only shows that. So:

- Giving a sticker, or changing a chore or a present, needs somebody signed in to Home Assistant. A wall screen's link can't, and
  neither can the frame.
- The frame has a key of its own, that works on the home network only. It gets the picture of
  one child, and turns the lamps the owner picked, in that child's own room, up, down, on or
  off. Nothing else in Home Assistant is behind it.
- Only a fingerprint of the key is kept, so it's shown once.
- A present's photo is kept as pinned ones are: drawn again from its pixels, on this machine.
- A missed chore is never recorded or shown. A day that's gone without a sticker is just a
  plain space, and on Monday the chart is clean again.
- It's all kept on this machine, never sent to an AI, and deleted with the child's settings.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import secrets
import shutil
from collections import Counter
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import frame_picture
from .const import (
    CHILD,
    CONF_CHILD_DARK_FROM,
    CONF_CHILD_DARK_UNTIL,
    CONF_CHILD_LAMPS,
    CONF_CHILD_NAME,
    CONF_CHILD_ROOM,
    DOMAIN,
)
from .groups import all_here, room_of
from .links import at_home, fingerprint
from .own_stickers import OwnStickers, async_forget_own_stickers, is_own
from .pins import CannotPin, tidied
from .planner import shown

_LOGGER = logging.getLogger(__name__)

FRAMES = f"{DOMAIN}_frames"
_READY = f"{DOMAIN}_frames_ready"
LAMPS_DO = ("toggle", "dimmer", "brighter")
_STEP, _DIMMEST = 20, 5  # per cent
_MOST_KEPT = 200  # stickers past the reward, if nobody ever starts again
_WAIT_AFTER_A_WRONG_KEY = 1
_LONGEST = 40  # letters in a chore or a present
_MOST_KNOWN = 24  # chores they've had before, to swap back in
_MOST_PRESENTS = 6
_USUAL_GOAL = 10
_MOST_A_DAY = 8  # for a chore that earns one every time
_PHOTO = 600  # dots each way


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.stickers", private=True)


def folder(hass: HomeAssistant) -> Path:
    return Path(hass.config.path("inglenook_presents"))


class Frames:
    """The children the owner has set up, and what each has earned."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass, self._entry = hass, entry
        self._store = _store(hass, entry.entry_id)
        self._kept: dict[str, dict[str, Any]] = {}
        self._drawn: dict[tuple[str, str], tuple[str, bytes]] = {}
        self._drawing = asyncio.Lock()
        self.own = OwnStickers(hass, entry.entry_id)  # sent from a grown-up's phone

    async def async_load(self) -> None:
        await self._hass.async_add_executor_job(frame_picture.pack)  # it's a file, and asked for often
        self._kept = await self._store.async_load() or {}
        await self.own.async_load()
        await self.async_tidy()

    async def async_tidy(self) -> None:
        """A child taken out of the settings takes everything with them."""
        gone = self._kept.keys() - self._children().keys()
        if gone:
            for each in gone:
                for present in self._kept.pop(each).get("presents", []):
                    await self._drop(present.get("photo"))
            await self._save()

    def _children(self) -> dict[str, ConfigSubentry]:
        return {key: each for key, each in self._entry.subentries.items() if each.subentry_type == CHILD}

    def _of(self, child: str) -> dict[str, Any]:
        return self._kept.setdefault(child, {})

    async def _save(self) -> None:
        await self._store.async_save(self._kept)

    def _week(self, child: str) -> dict[str, dict[str, str]]:
        """This week's stickers, by day and then by chore. Last week's are gone, and what
        wasn't done on a day is never written down."""
        return {day: done for day, done in self._of(child).get("week", {}).items() if day in _days()}

    def every(self) -> list[str]:
        return list(self._children())

    def child(self, child: str) -> dict[str, Any] | None:
        """All there is to draw, or to show on a phone."""
        if (found := self._children().get(child)) is None:
            return None
        kept, week, days = self._of(child), self._week(child), _days()
        chores = kept.get("chores", [])
        stuck = lambda chore: [_all(week.get(day, {}).get(chore)) for day in days]  # noqa: E731
        across = lambda chore: [each[-1] if each else None for each in stuck(chore)]  # noqa: E731
        often = kept.get("often", [])
        presents = kept.get("presents", [])
        return {
            "id": child,
            "name": found.data[CONF_CHILD_NAME],
            "days": days,
            "today": dt_util.now().weekday(),
            "chores": [
                {"text": chore, "picture": _chore(chore), "week": across(chore), "often": chore in often, "many": [len(each) for each in stuck(chore)]}
                for chore in chores
            ],
            # Swapped out since, but there are stickers on them
            "before": [
                {"text": chore, "picture": _chore(chore), "week": across(chore), "many": [len(each) for each in stuck(chore)], "gone": True}
                for chore in dict.fromkeys(chore for day in days for chore in week.get(day, {}))
                if chore not in chores
            ],
            "known": [{"text": chore, "picture": _chore(chore)} for chore in kept.get("known", [])],
            "theme": kept.get("theme", frame_picture.THEMES[0]),
            "presents": presents,  # the first is the one they're saving for
            "goal": presents[0]["goal"] if presents else _USUAL_GOAL,
            "path": kept.get("path", []),
            "lamps": bool(self._lamps(found)),
            # What they pick most comes first on the sheet
            "liked": [name for name, _ in Counter({name: many for name, many in kept.get("liked", {}).items() if frame_picture.is_sticker(name)}).most_common(12)],
            "framed": "key" in kept,
        }

    async def picture(self, child: str, kind: str) -> bytes:
        """What the frame shows. Drawn again only when something on it has changed."""
        known = self.child(child)
        present = known["presents"][0] if known["presents"] else {}
        drawn = {**known, "present": present.get("name"), "photo": present.get("photo") and self._path(present["photo"])}
        mark = mark_of(known)
        async with self._drawing:
            if (kept := self._drawn.get((child, kind))) is None or kept[0] != mark:
                how = {"paper": {"inks": True}, "screen": {}, "phone": {"wide": 800}}[kind]
                raw = await self._hass.async_add_executor_job(lambda: frame_picture.draw(drawn, **how))
                self._drawn[(child, kind)] = kept = (mark, raw)
            return kept[1]

    # --- what a grown-up chooses ----------------------------------------------

    async def chores(self, child: str, chores: list[str]) -> bool:
        """Today's, in place of what was there. The old ones are kept to swap back in."""
        wanted = {tidy.casefold(): tidy for each in chores if (tidy := _tidy(each))}
        if self.child(child) is None or not 1 <= len(wanted) <= frame_picture.MOST_CHORES:
            return False
        kept = self._of(child)
        was, now = kept.get("chores", []), list(wanted.values())
        known = [*(each for each in was if each.casefold() not in wanted), *kept.get("known", [])]
        kept["known"] = list({each.casefold(): each for each in reversed(known) if each.casefold() not in wanted}.values())[::-1][:_MOST_KNOWN]
        kept["chores"] = now
        # One to encourage every time, unless they've had it before and it was changed
        fresh = {each for each in now if each not in was and each not in known}
        kept["often"] = [each for each in kept.get("often", []) if each in now or each in kept["known"]] + [each for each in now if each in fresh and each in frame_picture.pack()["often"]]
        await self._save()
        return True

    async def often(self, child: str, chore: str, often: bool) -> bool:
        """Whether it earns one sticker a day, or one each time."""
        if self.child(child) is None or chore not in self._of(child).get("chores", []):
            return False
        kept = self._of(child)
        kept["often"] = [each for each in kept.get("often", []) if each != chore] + ([chore] if often else [])
        await self._save()
        return True

    async def forget_chore(self, child: str, chore: str) -> bool:
        known = self._of(child).get("known", []) if self.child(child) else []
        if chore not in known:
            return False
        known.remove(chore)
        await self._save()
        return True

    async def presents(self, child: str, presents: list[dict[str, Any]]) -> bool:
        """The whole list, soonest first. One that's already there keeps its photo."""
        if self.child(child) is None or len(presents) > _MOST_PRESENTS:
            return False
        kept = self._of(child)
        before, now = {each["id"]: each for each in kept.get("presents", [])}, []
        for each in presents:
            if not (name := _tidy(each["name"])):
                return False
            old = before.pop(each.get("id"), None)
            now.append({"id": old["id"] if old else uuid4().hex, "name": name, "goal": each["goal"], "photo": old and old.get("photo")})
        kept["presents"] = now
        await self._save()
        for each in before.values():
            await self._drop(each.get("photo"))
        return True

    async def photo(self, child: str, present: str, raw: bytes | None) -> bool:
        """A photo of the real one, or none."""
        found = next((each for each in self._of(child).get("presents", []) if each["id"] == present), None) if self.child(child) else None
        if found is None:
            return False
        name = None
        if raw is not None:
            name = uuid4().hex
            await self._hass.async_add_executor_job(self._write, name, raw)
        old, found["photo"] = found.get("photo"), name
        await self._save()
        await self._drop(old)
        return True

    def photo_of(self, child: str, present: str) -> Path | None:
        """Where it is. Only a present that's on the list leads anywhere."""
        known = self.child(child) or {"presents": []}
        return next((self._path(each["photo"]) for each in known["presents"] if each["id"] == present and each["photo"]), None)

    def _path(self, photo: str) -> Path:
        return folder(self._hass) / f"{photo}.jpg"

    def _write(self, name: str, raw: bytes) -> None:
        square = _square(tidied(raw))
        folder(self._hass).mkdir(mode=0o700, exist_ok=True)
        self._path(name).write_bytes(square)

    async def _drop(self, photo: str | None) -> None:
        if photo:
            await self._hass.async_add_executor_job(lambda: self._path(photo).unlink(missing_ok=True))

    # --- stickers -------------------------------------------------------------

    async def give(self, child: str, chore: str, sticker: str, day: str | None = None) -> bool:
        """The sticker they picked for a chore. Picking again changes it. It can be for a day
        earlier this week, if nobody had a phone to hand, and never for one still to come."""
        known, day = self.child(child), day or _now()
        if known is None or chore not in [each["text"] for each in known["chores"]] or not frame_picture.is_sticker(sticker) or day not in _so_far():
            return False
        kept, week = self._of(child), self._week(child)
        path, stuck = kept.setdefault("path", []), _all(week.get(day, {}).get(chore))
        if chore in kept.get("often", []):
            if len(stuck) >= _MOST_A_DAY:
                return False
            path.append(sticker)
            stuck.append(sticker)
        elif stuck and stuck[-1] in path:
            path[len(path) - 1 - path[::-1].index(stuck[-1])] = sticker
            stuck[-1] = sticker
        else:
            path.append(sticker)
            stuck = [sticker]
        del path[:-_MOST_KEPT]
        kept["week"] = {**week, day: {**week.get(day, {}), chore: stuck}}
        liked = kept.setdefault("liked", {})
        liked[sticker] = liked.get(sticker, 0) + 1
        await self._save()
        return True

    async def take_back(self, child: str, chore: str, day: str | None = None) -> bool:
        """Ticked by mistake."""
        week, day = self._week(child) if self.child(child) else {}, day or _now()
        done = dict(week.get(day, {}))
        if not (stuck := _all(done.pop(chore, None))):
            return False
        sticker = stuck.pop()
        if stuck:
            done[chore] = stuck
        kept = self._of(child)
        if sticker in kept["path"]:
            kept["path"].pop(len(kept["path"]) - 1 - kept["path"][::-1].index(sticker))
        kept["week"] = {**week, day: done}
        await self._save()
        return True

    async def theme(self, child: str, theme: str) -> bool:
        if self.child(child) is None or theme not in frame_picture.THEMES:
            return False
        self._of(child)["theme"] = theme
        await self._save()
        return True

    async def given(self, child: str) -> bool:
        """They've had their present, so it's on to the next. Any stickers past it count."""
        if (known := self.child(child)) is None or len(known["path"]) < known["goal"]:
            return False
        kept = self._of(child)
        kept["path"] = known["path"][known["goal"]:]
        had = kept["presents"].pop(0) if kept.get("presents") else {}
        await self._save()
        await self._drop(had.get("photo"))
        return True

    def dark(self, child: str) -> bool:
        """Whether a screen that glows should be dark in their room now."""
        settings = self._children()[child].data
        start, end = (time.fromisoformat(settings[each]) if settings.get(each) else None for each in (CONF_CHILD_DARK_FROM, CONF_CHILD_DARK_UNTIL))
        if start is None or end is None or start == end:
            return False
        now = dt_util.now().time()
        return start <= now < end if start < end else now >= start or now < end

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
        """The lamps picked, that are lights, and that are in this child's own room now, with
        everything in them if they're a group. A plug or a lock can't be here, whatever was
        picked."""
        room = child.data.get(CONF_CHILD_ROOM)
        return [
            state
            for each in child.data.get(CONF_CHILD_LAMPS, [])
            if each.startswith("light.") and room and room_of(self._hass, each) == room and (state := self._hass.states.get(each))
            and all_here(self._hass, "light", state, (room,))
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


def _all(stuck: Any) -> list[str]:
    """What's on one chore on one day, the newest last."""
    return [stuck] if isinstance(stuck, str) else list(stuck or [])


def _now() -> str:
    return dt_util.now().date().isoformat()


def _days() -> list[str]:
    """This week, Monday first."""
    today: date = dt_util.now().date()
    return [(today + timedelta(days=number - today.weekday())).isoformat() for number in range(7)]


def _so_far() -> list[str]:
    return [day for day in _days() if day <= _now()]


def _chore(words: str) -> str:
    return frame_picture.picture_for(words, "chores")


def _tidy(words: str) -> str:
    """One short line. It's drawn, never run or sent anywhere."""
    return shown(words)[:_LONGEST].strip()


def _square(raw: bytes) -> bytes:
    """The middle of a photo, for a round hole."""
    from io import BytesIO

    from PIL import Image, ImageOps

    out = BytesIO()
    with Image.open(BytesIO(raw)) as photo:
        ImageOps.fit(photo.convert("RGB"), (_PHOTO, _PHOTO)).save(out, "JPEG", quality=88)
    return out.getvalue()


async def async_forget_stickers(hass: HomeAssistant, entry_id: str) -> None:
    await _store(hass, entry_id).async_remove()
    await async_forget_own_stickers(hass, entry_id)
    await hass.async_add_executor_job(lambda: shutil.rmtree(folder(hass), ignore_errors=True))


async def async_open_frames(hass: HomeAssistant, entry: ConfigEntry) -> None:
    frames = hass.data[FRAMES] = Frames(hass, entry)
    await frames.async_load()
    if hass.data.get(_READY):
        return
    hass.data[_READY] = True
    for command in (_read, _give, _take_back, _theme, _chores, _often, _forget_chore, _presents, _given, _photo, _picture, _key):
        websocket_api.async_register_command(hass, command)
    for view in (PresentView, FramePage, MarkView, StateView, PaperView, ScreenView, LampsView):
        hass.http.register_view(view)


async def async_close_frames(hass: HomeAssistant) -> None:
    if frames := hass.data.pop(FRAMES, None):
        await frames.own.close()


# --- for a grown-up, signed in ------------------------------------------------

def _command(name: str, **more: Any) -> Any:
    return websocket_api.websocket_command({vol.Required("type"): f"inglenook/stickers{name}", **{(vol.Optional if key == "day" else vol.Required)(key): kind for key, kind in more.items()}})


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
        pack = frame_picture.pack()
        connection.send_result(
            msg["id"],
            {
                "children": [frames.child(each) for each in frames.every()],
                "groups": pack["groups"], "across": pack["across"], "own": frames.own.every(), "things": pack["things"], "themes": frame_picture.THEMES,
                "ideas": {kind: [{"text": text, "picture": picture} for text, picture in ideas.items()] for kind, ideas in pack["ideas"].items()},
            },
        )


@_command("/give", child=str, chore=str, sticker=str, day=vol.Any(str, None))
@websocket_api.async_response
async def _give(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.give(msg["child"], msg["chore"], msg["sticker"], msg.get("day")))


@_command("/take_back", child=str, chore=str, day=vol.Any(str, None))
@websocket_api.async_response
async def _take_back(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.take_back(msg["child"], msg["chore"], msg.get("day")))


@_command("/theme", child=str, theme=str)
@websocket_api.async_response
async def _theme(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.theme(msg["child"], msg["theme"]))


@_command("/chores", chores=vol.All([str], vol.Length(max=20)), child=str)
@websocket_api.async_response
async def _chores(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.chores(msg["child"], msg["chores"]))


@_command("/often", child=str, chore=str, often=bool)
@websocket_api.async_response
async def _often(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.often(msg["child"], msg["chore"], msg["often"]))


@_command("/forget_chore", child=str, chore=str)
@websocket_api.async_response
async def _forget_chore(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.forget_chore(msg["child"], msg["chore"]))


_PRESENT = vol.Schema(
    {
        vol.Optional("id"): str,
        vol.Required("name"): str,
        vol.Required("goal"): vol.All(int, vol.Range(min=frame_picture.FEWEST_STICKERS, max=frame_picture.MOST_STICKERS)),
    }
)


@_command("/presents", child=str, presents=[_PRESENT])
@websocket_api.async_response
async def _presents(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.presents(msg["child"], msg["presents"]))


@_command("/given", child=str)
@websocket_api.async_response
async def _given(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.given(msg["child"]))


@_command("/no_photo", child=str, present=str)
@websocket_api.async_response
async def _photo(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if frames := _frames(hass, connection, msg):
        _said(frames, connection, msg, await frames.photo(msg["child"], msg["present"], None))


@_command("/picture", child=str)
@websocket_api.async_response
async def _picture(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the frame shows now, small enough for a phone."""
    if frames := _frames(hass, connection, msg):
        raw = await frames.picture(msg["child"], "phone") if frames.child(msg["child"]) else None
        connection.send_result(msg["id"], raw and base64.b64encode(raw).decode())


class PresentView(HomeAssistantView):
    """A photo of a present. Home Assistant checks who is asking first."""

    url = "/api/inglenook/stickers/{child}/{present}"
    name = "api:inglenook:stickers:present"

    async def get(self, request: web.Request, child: str, present: str) -> web.StreamResponse:
        hass = request.app["hass"]
        path = (frames.own.path(present) if child == "own" else frames.photo_of(child, present)) if (frames := hass.data.get(FRAMES)) else None
        if path is None or not await hass.async_add_executor_job(path.is_file):
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "private, no-store"})

    async def post(self, request: web.Request, child: str, present: str) -> web.Response:
        hass = request.app["hass"]
        if (frames := hass.data.get(FRAMES)) is None:
            return self.json_message("Inglenook isn't running", 404)
        try:
            photo = (await request.post()).get("photo")
            if not isinstance(photo, web.FileField):
                raise CannotPin("Choose a photo first.")
            raw = await hass.async_add_executor_job(photo.file.read)
            if not await frames.photo(child, present, raw):
                return self.json_message("There's no such present", 404)
        except (CannotPin, web.HTTPRequestEntityTooLarge) as err:
            return self.json_message(str(err) if isinstance(err, CannotPin) else "That photo is too big.", 400)
        return self.json(frames.child(child))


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

_FRESH = {"Cache-Control": "no-store"}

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
    """A few letters that change when the picture does, so an e-paper frame needn't redraw.
    Such a screen flashes for 20 seconds when it changes."""

    url = "/api/inglenook/frame/{key}/mark"
    name = "api:inglenook:frame:mark"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        return web.Response(text=mark_of(found[1]), headers=_FRESH)


class PaperView(_FrameView):
    """For colour e-paper: 800 by 480, in its six inks."""

    url = "/api/inglenook/frame/{key}/picture.png"
    name = "api:inglenook:frame:paper"
    _kind, _type = "paper", "image/png"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        return web.Response(body=await found[0].picture(found[1]["id"], self._kind), content_type=self._type, headers=_FRESH)


class ScreenView(PaperView):
    """For an ordinary screen: 1600 by 1000, in full colour."""

    url = "/api/inglenook/frame/{key}/picture.jpg"
    name = "api:inglenook:frame:screen"
    _kind, _type = "screen", "image/jpeg"


class FramePage(_FrameView):
    """A page with the picture and the lamps' buttons, for a tablet or a photo frame that has
    a browser. It's plain enough for one from 2015."""

    url = "/api/inglenook/frame/{key}"
    name = "api:inglenook:frame"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if await self._whose(request, key) is None:
            return web.Response(status=404)
        nonce = secrets.token_urlsafe(16)
        page = await request.app["hass"].async_add_executor_job(_page)
        rules = f"default-src 'none'; img-src 'self'; connect-src 'self'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        return web.Response(text=page.replace("NONCE", nonce), content_type="text/html", headers={**_FRESH, "Content-Security-Policy": rules, "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})


class StateView(_FrameView):
    """What that page asks every few seconds."""

    url = "/api/inglenook/frame/{key}/state"
    name = "api:inglenook:frame:state"

    async def get(self, request: web.Request, key: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        frames, child = found
        return web.json_response({"mark": mark_of(child), "lamps": child["lamps"], "dark": frames.dark(child["id"])}, headers=_FRESH)


class LampsView(_FrameView):
    url = "/api/inglenook/frame/{key}/lamps/{do}"
    name = "api:inglenook:frame:lamps"

    async def post(self, request: web.Request, key: str, do: str) -> web.Response:
        if (found := await self._whose(request, key)) is None:
            return web.Response(status=404)
        frames, child = found
        return web.Response(status=204 if await frames.press(child["id"], do) else 409)


def _page() -> str:
    return (Path(__file__).parent / "frame/page.html").read_text("utf-8")


def mark_of(child: dict[str, Any]) -> str:
    """Changes only when something on the picture does."""
    drawn = [child[key] for key in ("name", "today", "chores", "before", "theme", "goal", "path", "lamps")]
    stuck = {*child["path"], *(each for chore in (*child["chores"], *child["before"]) for each in chore["week"] if each)}
    own = sorted((name, name in frame_picture._OWN) for name in stuck if is_own(name))  # one may have been taken away
    return hashlib.sha256(repr([*drawn, child["presents"][:1], *own]).encode()).hexdigest()[:12]
