"""The family's own stickers: Grandad's boat, the cat, a drawing one of them did.

A grown-up makes each one in the app, looks at it there and sends it. Here it's drawn again
from its pixels, so a file that only claims to be a picture is refused and whatever was hidden
in one is lost. Then it's cut out with a white edge and a little shadow, like the rest.

Kept on this machine only, and never sent to an AI.
"""
from __future__ import annotations

import asyncio
import re
import shutil
from io import BytesIO
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from . import frame_picture
from .planner import shown

MOST, MOST_BYTES, MOST_SIDE, _LEAST_SIDE = 60, 400 * 1024, 512, 16
_ID = re.compile(r"own-[a-z0-9-]{8,40}")
_DRAWN = 236  # dots each way, the same as the rest


class NotASticker(Exception):
    """Why not, in one word for the app."""


def is_own(name: object) -> bool:
    return isinstance(name, str) and bool(_ID.fullmatch(name))


def folder(hass: HomeAssistant) -> Path:
    return Path(hass.config.path("inglenook_stickers"))


def _store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, 1, f"inglenook.{entry_id}.own_stickers", private=True)


class OwnStickers:
    """What the family has sent. They're the family's and not one phone's, so they stay while any
    grown-up's device is linked (phones.py)."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass, self._store = hass, _store(hass, entry_id)
        self._kept: dict[str, dict[str, str]] = {}
        self._writing, self._closed = asyncio.Lock(), False

    async def async_load(self) -> None:
        self._kept = await self._store.async_load() or {}
        self._tell()

    def every(self) -> list[dict[str, str]]:
        return [{"id": each, "name": found["name"]} for each, found in self._kept.items()]

    def path(self, name: str) -> Path | None:
        """Where it is. Only one that's been sent leads anywhere."""
        return folder(self._hass) / f"{name}.webp" if name in self._kept else None

    async def add(self, name: str, called: str, raw: bytes) -> None:
        """One more, or a new picture for one that's there."""
        if not is_own(name):
            raise NotASticker("not_clear")
        if name not in self._kept and len(self._kept) >= MOST:
            raise NotASticker("full")
        drawn = await self._hass.async_add_executor_job(vinyl, raw)
        # Looked at again, since another may have come while this was being drawn
        if name not in self._kept and len(self._kept) >= MOST:
            raise NotASticker("full")
        async with self._writing:
            if self._closed:
                raise NotASticker("did_not_work")  # Inglenook has stopped, or been removed
            self._kept[name] = {"name": shown(called[:300], 30) or "Our own"}
            await self._hass.async_add_executor_job(self._write, name, drawn)
            await self._store.async_save(self._kept)
            self._tell()

    async def forget(self, *names: str) -> bool:
        async with self._writing:
            gone = [] if self._closed else [name for name in names if self._kept.pop(name, None)]
            if gone:
                await self._store.async_save(self._kept)
                await self._hass.async_add_executor_job(lambda: [(folder(self._hass) / f"{name}.webp").unlink(missing_ok=True) for name in gone])
                self._tell()
        return bool(gone)

    async def forget_all(self) -> None:
        await self.forget(*self._kept)

    async def close(self) -> None:
        """Once this returns, nothing more is written, whatever was half done."""
        self._closed = True
        async with self._writing:
            pass

    def _write(self, name: str, drawn: bytes) -> None:
        folder(self._hass).mkdir(mode=0o700, exist_ok=True)
        (folder(self._hass) / f"{name}.webp").write_bytes(drawn)

    def _tell(self) -> None:
        frame_picture.know_own({name: folder(self._hass) / f"{name}.webp" for name in self._kept})


def vinyl(raw: bytes) -> bytes:
    """Run where it can take its time. The size a file says it is gets looked at before anything
    is unpacked, so one that would unpack to fill the machine's memory never is."""
    from PIL import Image, ImageChops, ImageFilter

    if len(raw) > MOST_BYTES:
        raise NotASticker("too_big")
    try:
        with Image.open(BytesIO(raw), formats=("PNG",)) as sent:
            if max(sent.size) > MOST_SIDE or min(sent.size) < _LEAST_SIDE:
                raise NotASticker("too_big" if max(sent.size) > MOST_SIDE else "too_small")
            face = Image.new("RGBA", sent.size)
            face.paste(sent.convert("RGBA"))
        if (box := face.getchannel("A").point(lambda v: 255 if v > 60 else 0).getbbox()) is None:
            raise NotASticker("empty")
        # From here it's as tools/childs_frame/make.py does the others
        big, face = 512, face.crop(box)
        grow = min(384 / face.width, 384 / face.height)
        face = face.resize((max(1, round(face.width * grow)), max(1, round(face.height * grow))), Image.Resampling.LANCZOS)
        print_ = Image.new("RGBA", (big, big))
        print_.paste(face, ((big - face.width) // 2, (big - face.height) // 2))
        between = lambda low, high: lambda v: max(0, min(255, round((v - low) * 255 / (high - low))))  # noqa: E731
        cut = print_.getchannel("A").point(lambda v: 255 if v > 60 else 0).filter(ImageFilter.GaussianBlur(15)).point(lambda v: 255 if v > 14 else 0)
        cut = cut.filter(ImageFilter.GaussianBlur(5)).point(between(108, 145))
        edge = ImageChops.subtract(cut, cut.filter(ImageFilter.GaussianBlur(5)).point(between(215, 252)))
        whole = Image.new("RGBA", (big, big), (20, 24, 40, 255))
        whole.putalpha(ImageChops.offset(cut, 5, 9).filter(ImageFilter.GaussianBlur(8)).point(lambda v: v * 95 // 255))
        body = Image.new("RGBA", (big, big), (253, 253, 251, 255))
        body.paste((214, 216, 220, 255), mask=edge.point(lambda v: v * 130 // 255))
        body.alpha_composite(print_)
        body.putalpha(cut)
        whole.alpha_composite(body)
        out = BytesIO()
        whole.resize((_DRAWN, _DRAWN), Image.Resampling.LANCZOS).save(out, "WEBP", quality=90)
        return out.getvalue()
    except NotASticker:
        raise
    except Exception as err:  # noqa: BLE001  a broken file can fail in any way
        raise NotASticker("not_a_picture") from err


async def async_forget_own_stickers(hass: HomeAssistant, entry_id: str) -> None:
    frame_picture.know_own({})
    await _store(hass, entry_id).async_remove()
    await hass.async_add_executor_job(lambda: shutil.rmtree(folder(hass), ignore_errors=True))

