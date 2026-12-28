"""Photos pinned to the family's screen: a flyer, a letter from school, a drawing.

Someone chooses each one. It's kept on this machine only, shrunk, and with everything a
camera hides in a photo (where it was taken, and when) stripped out. One with a date
comes down the day after. No model ever sees one.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .planner import shown

_LOGGER = logging.getLogger(__name__)

MOST_PINS = 30
MOST_BYTES = 12 * 1024 * 1024
_MOST_PIXELS = 25_000_000  # held in memory at once, at four bytes each
_MOST_OPENED = 110_000_000  # a JPEG can be opened at an eighth of its size
_LONGEST_SIDE = 1800


class CannotPin(Exception):
    """Why not, in words for the person pinning."""


def folder(hass: HomeAssistant) -> Path:
    return Path(hass.config.path("inglenook_pins"))


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.pins", private=True)


class Pins:
    """What is pinned."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass = hass
        self._store = _store(hass, entry_id)
        self._pins: dict[str, dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    async def showing(self, today: date) -> list[dict[str, Any]]:
        """The soonest first, then those with no date. Any whose day has gone come
        down, and their photos are deleted."""
        async with self._lock:
            pins = await self._load()
            gone = [key for key, pin in pins.items() if pin["day"] and pin["day"] < today.isoformat()]
            for key in gone:
                await self._drop(key)
            if gone:
                await self._store.async_save(pins)
            return sorted(
                ({"id": key, **pin} for key, pin in pins.items()),
                key=lambda pin: (pin["day"] is None, pin["day"] or ""),
            )

    async def add(self, raw: bytes, title: str, day: date | None, today: date) -> str:
        title = shown(title)
        if not title:
            raise CannotPin("Give it a few words, so everyone knows what it is.")
        if day and day < today:
            raise CannotPin("That date has already gone.")
        async with self._lock:
            pins = await self._load()
            if len(pins) >= MOST_PINS:
                raise CannotPin("The board is full. Take something down first.")
            key = uuid4().hex
            await self._hass.async_add_executor_job(self._write, key, raw)
            pins[key] = {"title": title, "day": day.isoformat() if day else None}
            await self._store.async_save(pins)
            return key

    async def remove(self, key: str) -> None:
        async with self._lock:
            pins = await self._load()
            if key in pins:
                await self._drop(key)
                await self._store.async_save(pins)

    async def photo(self, key: str) -> Path | None:
        """Where it is. Only an id that is pinned leads anywhere."""
        async with self._lock:
            return self._path(key) if key in await self._load() else None

    async def _load(self) -> dict[str, dict[str, Any]]:
        if self._pins is None:
            self._pins = await self._store.async_load() or {}
        return self._pins

    async def _drop(self, key: str) -> None:
        self._pins.pop(key)
        await self._hass.async_add_executor_job(lambda: self._path(key).unlink(missing_ok=True))

    def _path(self, key: str) -> Path:
        return folder(self._hass) / f"{key}.jpg"

    def _write(self, key: str, raw: bytes) -> None:
        tidy = tidied(raw)
        folder(self._hass).mkdir(mode=0o700, exist_ok=True)
        self._path(key).write_bytes(tidy)


def tidied(raw: bytes) -> bytes:
    """The picture itself and nothing else. It's drawn again from its pixels, so a file
    that only claims to be a photo is refused and whatever was hidden in one is lost."""
    from PIL import Image, ImageOps

    if len(raw) > MOST_BYTES:
        raise CannotPin("That photo is too big.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as photo:
            if photo.width * photo.height > _MOST_OPENED:
                raise CannotPin("That photo is too big.")
            photo.draft("RGB", (_LONGEST_SIDE, _LONGEST_SIDE))  # only a JPEG can do this
            if photo.width * photo.height > _MOST_PIXELS:
                raise CannotPin("That photo is too big.")
            photo.thumbnail((_LONGEST_SIDE, _LONGEST_SIDE))
            photo = ImageOps.exif_transpose(photo).convert("RGBA")
            plain = Image.new("RGB", photo.size, "white")
            plain.paste(photo, mask=photo.getchannel("A"))
            out = BytesIO()
            plain.save(out, "JPEG", quality=84)
            return out.getvalue()
    except CannotPin:
        raise
    except Exception as err:  # noqa: BLE001  a broken file can fail in any way
        raise CannotPin("That doesn't look like a photo.") from err


async def async_forget(hass: HomeAssistant, entry_id: str) -> None:
    """Inglenook is being removed, so every photo goes too."""
    await _store(hass, entry_id).async_remove()
    await hass.async_add_executor_job(lambda: shutil.rmtree(folder(hass), ignore_errors=True))
