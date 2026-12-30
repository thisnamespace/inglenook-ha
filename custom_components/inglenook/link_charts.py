"""The children's sticker charts, for a linked adult's phone that has been ticked for them.

It can do what the Stars and stickers page does and no more, through the same code (frames.py). Each child
is on their own: nothing here adds children up or puts them in order, and a day with no sticker
is an empty space that says nothing.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant

from . import frame_picture
from .frames import _PRESENT, Frames
from .link_seal import NotOpened, from_text, to_text
from .own_stickers import NotASticker, is_own

NOT_CLEAR, NO_SUCH_CHILD, NOT_APPROVED, FAILED, TOO_BIG = "not_clear", "no_such_child", "not_approved", "failed", "too_big"
MOST_BYTES = 180_000  # of a picture, so it fits in a message
_LONGEST = 300  # letters looked at, before anything goes over them
_PRESENTS = vol.Schema([_PRESENT.extend({}, extra=vol.REMOVE_EXTRA)])
_SHOWN = ("id", "name", "days", "chores", "before", "known", "theme", "goal", "path", "liked")


def charts(frames: Frames) -> dict[str, Any]:
    """How they all are now."""
    return {
        "children": [_chart(child) for each in frames.every() if (child := frames.child(each))],
        "stickers": frame_picture.pack()["groups"], "own": frames.own.every(), "themes": list(frame_picture.THEMES),
    }


def _chart(child: dict[str, Any]) -> dict[str, Any]:
    presents = [{"id": each["id"], "name": each["name"], "goal": each["goal"], "photo": bool(each["photo"])} for each in child["presents"]]
    return {**{key: child[key] for key in _SHOWN}, "today": child["days"][child["today"]], "presents": presents}


async def async_change(hass: HomeAssistant, frames: Frames, asked: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """Why it wasn't done, or None, and anything that goes with the answer."""
    do = asked.get("do")
    if do in ("sticker", "forget_sticker", "picture"):
        return await _sticker(hass, frames, do, asked)
    return await _change(frames, do, asked), {}


async def _change(frames: Frames, do: object, asked: dict[str, Any]) -> str | None:
    child = asked.get("child")
    if not isinstance(child, str) or frames.child(child) is None:
        return NO_SUCH_CHILD
    words = {key: asked[key][:_LONGEST] if isinstance(asked.get(key), str) else "" for key in ("chore", "sticker", "day", "theme")}
    if do == "give":
        done = await frames.give(child, words["chore"], words["sticker"], words["day"] or None)
    elif do == "take_back":
        done = await frames.take_back(child, words["chore"], words["day"] or None)
    elif do == "chores":
        chores = asked.get("chores")
        if not isinstance(chores, list) or len(chores) > 20 or not all(isinstance(each, str) for each in chores):
            return NOT_CLEAR
        done = await frames.chores(child, [each[:_LONGEST] for each in chores])
    elif do == "often":
        if type(asked.get("often")) is not bool:
            return NOT_CLEAR
        done = await frames.often(child, words["chore"], asked["often"])
    elif do == "presents":
        try:
            done = await frames.presents(child, [{**each, "name": each["name"][:_LONGEST]} for each in _PRESENTS(asked.get("presents"))])
        except vol.Invalid:
            return NOT_CLEAR
    elif do == "given":
        done = await frames.given(child)
    elif do == "theme":
        done = await frames.theme(child, words["theme"])
    else:
        return NOT_CLEAR
    return None if done else FAILED


async def _sticker(hass: HomeAssistant, frames: Frames, do: str, asked: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    name = asked.get("id")
    if not is_own(name):
        return NOT_CLEAR, {}
    if do == "picture":
        path = frames.own.path(name)
        raw = await hass.async_add_executor_job(lambda: path.read_bytes() if path and path.is_file() else None)
        return (None, {"picture": to_text(raw)}) if raw else (NOT_CLEAR, {})
    if do == "forget_sticker":
        return None if await frames.own.forget(name) else NOT_CLEAR, {}
    if asked.get("approved") is not True:
        return NOT_APPROVED, {}  # a grown-up has to have looked at it
    try:
        raw = from_text(asked.get("png"))
        if len(raw) > MOST_BYTES:
            return TOO_BIG, {}
        await frames.own.add(name, asked["name"] if isinstance(asked.get("name"), str) else "", raw)
    except NotOpened:
        return NOT_CLEAR, {}
    except NotASticker as err:
        return FAILED if str(err) == "did_not_work" else str(err), {}
    return None, {}
