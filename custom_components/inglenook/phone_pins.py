"""Pictures an adult has pinned to the family's screens from their phone: a flyer, a letter, a
photo. Beside the ones somebody pins at the screen itself (pins.py), and kept apart from them.

- Each is for the screens it names, and no other can fetch it. What a screen is comes from its own
  checked connection (board.py), never from what it asks for.
- It's never on the picture for a TV, which is an entity, nor said aloud, nor given to an AI. So
  board.py adds these only to what it sends a screen, and nothing else reads this file.
- **The pictures and what they're called are kept in Home Assistant's .cache folder**, because
  backups leave that out. It's meant for things that can be fetched again, and these can't be. So
  if somebody clears it they come down early, and the phone's list says so. The other choices are
  worse: everything else a backup leaves out belongs to something else, and a folder outside Home
  Assistant's own is lost at every update on many machines.
- One comes down by home's clock, at the first midnight after its last day. The file goes, and
  not only its place on the board.
"""
from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Callable, Collection, Mapping
from contextlib import suppress
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from . import link_seal as seal, pin_rules as rules
from .const import DOMAIN
from .home_link import PIN
from .link_shared import still_ticked

PHONE_PINS = f"{DOMAIN}_phone_pins"
SCREENS_CHANGED = f"{DOMAIN}_wall_screens_changed"  # one was taken back
FAILED = "failed"
_MOST_TEXT = 240_000  # of a picture as text


def _folder(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.cache_path(f"inglenook_pins_{entry_id}"))


class PhonePins:
    """What's up. Each is known to phones by the phone's id for it, and to screens by the name of
    its file, which is new for each picture."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass, self._entry, self._at = hass, entry, _folder(hass, entry.entry_id)
        self._pins: dict[str, dict[str, Any]] = {}
        self._phones: dict[str, str] | None = None  # every linked one, and its name. None until that's known
        self._writing, self._closed = asyncio.Lock(), False
        self._stops: list[Callable[[], None]] = []
        self._waiting: Callable[[], None] | None = None

    async def async_load(self) -> None:
        self._pins = await self._hass.async_add_executor_job(_read, self._at)
        self._hass.data[PHONE_PINS] = self

        async def look_again(_event: Any = None) -> None:
            await self.tidy()

        self._stops = [
            async_dispatcher_connect(self._hass, SCREENS_CHANGED, look_again),
            self._hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, look_again),  # home may have been told it's somewhere else
        ]
        await self.tidy()

    async def async_close(self) -> None:
        """Once this returns, nothing more is written or deleted, whatever was half done."""
        self._closed = True
        for stop in (*self._stops, *([self._waiting] if self._waiting else [])):
            stop()
        self._stops, self._waiting = [], None
        async with self._writing:
            pass
        if self._hass.data.get(PHONE_PINS) is self:
            del self._hass.data[PHONE_PINS]

    async def only(self, phones: Mapping[str, str]) -> None:
        """Every phone that's linked, ticked for this or not. What another pinned comes down."""
        self._phones = dict(phones)
        await self.tidy()

    # --- coming down --------------------------------------------------------------

    async def tidy(self, _at: Any = None) -> None:
        """Take down what's past its day, what came from a phone that has gone, and what isn't on
        any screen now."""
        async with self._writing:
            if self._closed:
                return
            there, today, left = await self._screens(), _today(), {}
            for its, pin in self._pins.items():
                on = pin["screens"] if there is None else [each for each in pin["screens"] if each in there]
                if on and not rules.is_over(pin["until"], today) and (self._phones is None or pin["phone"] in self._phones):
                    left[its] = {**pin, "screens": on}
            await self._now_only(left)

    async def take_down(self, them: Collection[str]) -> bool:
        async with self._writing:
            if not self._closed:
                await self._now_only({its: pin for its, pin in self._pins.items() if its not in them})
            return not self._closed

    async def _now_only(self, left: dict[str, dict[str, Any]]) -> None:
        """The files go first, and whether or not the list can be written: a full disk is no reason
        to leave one up. A list that still has one whose file has gone is put right by _read."""
        if left != self._pins:
            gone = [pin["file"] for its, pin in self._pins.items() if its not in left]
            self._pins = left
            await self._hass.async_add_executor_job(_delete, self._at, gone)
            if left:
                with suppress(OSError):
                    await self._hass.async_add_executor_job(_write, self._at, json.dumps(left))
            else:
                await self._hass.async_add_executor_job(lambda: shutil.rmtree(self._at, ignore_errors=True))
            self._say_changed()
        self._wait()

    def _wait(self) -> None:
        """For the first midnight that anything has to be down by. It's the start of that day as
        the clocks have it, since on one night a year some places have no midnight."""
        if self._waiting:
            self._waiting()
            self._waiting = None
        if (day := rules.next_down(pin["until"] for pin in self._pins.values())) and not self._closed:

            async def midnight(_at: Any) -> None:
                self._waiting = None
                await self.tidy()

            self._waiting = async_track_point_in_utc_time(self._hass, midnight, dt_util.as_utc(dt_util.start_of_local_day(day)))

    def _say_changed(self) -> None:
        from .board import CHANGED

        async_dispatcher_send(self._hass, CHANGED)

    # --- a message ------------------------------------------------------------------

    async def _screens(self) -> dict[str, str] | None:
        from .board import async_screens

        return await async_screens(self._hass, self._entry)

    async def look(self) -> dict[str, Any]:
        """All that's up, for a phone that's ticked."""
        there, names = await self._screens() or {}, self._phones or {}
        return {
            "pins": [
                {
                    "id": its, **({"title": pin["title"]} if pin["title"] else {}), **({"until": pin["until"]} if pin["until"] else {}),
                    "screens": [each for each in pin["screens"] if each in there], **({"from": names[pin["phone"]]} if names.get(pin["phone"]) else {}), "can_take_down": True,
                }
                for its, pin in self._in_order()
            ],
            "screens": [{"id": each, "name": name} for each, name in there.items()],
            "most": rules.MOST,
        }

    async def picture(self, its: Any) -> dict[str, str]:
        pin = self._pins.get(its) if rules.is_an_id(its) else None
        raw = await self._hass.async_add_executor_job(_picture, self._at / pin["file"]) if pin else None
        return {"picture": seal.to_text(raw)} if raw else {}

    async def change(self, body: Mapping[str, Any], phone: str) -> str | None:
        """Do what a phone asks. None, or why not."""
        try:
            if body.get("do") == "put":
                return await self._put(body, phone)
            if body.get("do") != "take_down" or not rules.is_an_id(body.get("id")):
                return rules.NOT_CLEAR
            return None if await self.take_down([body["id"]]) else FAILED  # one that has gone already is down
        except rules.CannotPin as err:
            return err.why

    async def _put(self, body: Mapping[str, Any], phone: str) -> str | None:
        asked = rules.a_put(body, await self._screens() or {}, _today())
        if not isinstance(text := body.get("jpeg"), str):
            return rules.NOT_CLEAR
        if len(text) > _MOST_TEXT:
            return rules.TOO_BIG
        try:
            raw = seal.from_text(text)
        except seal.NotOpened:
            return rules.NOT_CLEAR
        if self._is_full(asked.id):
            return rules.FULL
        drawn = await self._drawn(raw)  # what's up stays up meanwhile
        async with self._writing:
            # Looked at again, since any of this may have changed while it was being drawn
            if self._closed or phone not in (self._phones or {}) or not still_ticked(self._entry, phone, PIN):
                return FAILED
            if self._is_full(asked.id):
                return rules.FULL
            before, file = self._pins.get(asked.id), f"{uuid4().hex}.jpg"
            now = {**self._pins, asked.id: {"file": file, "title": asked.title, "until": asked.until, "screens": list(asked.screens), "phone": phone}}
            try:
                await self._hass.async_add_executor_job(_write, self._at, json.dumps(now), file, drawn)
            except OSError:  # a full disk. The old list is still there, and so is what's up
                await self._hass.async_add_executor_job(_delete, self._at, [file])
                return FAILED
            self._pins = now
            if before:
                await self._hass.async_add_executor_job(_delete, self._at, [before["file"]])
            self._say_changed()
            self._wait()
        return None

    def _is_full(self, its: str) -> bool:
        return its not in self._pins and len(self._pins) >= rules.MOST

    async def _drawn(self, raw: bytes) -> bytes:
        return await self._hass.async_add_executor_job(rules.draw, raw)

    # --- for a screen, and for the settings ---------------------------------------------

    def _in_order(self) -> list[tuple[str, dict[str, Any]]]:
        """The soonest to come down first, then those with no day, as the board's others are."""
        return sorted(self._pins.items(), key=lambda each: (each[1]["until"] is None, each[1]["until"] or ""))

    def on(self, screen: str) -> list[dict[str, str]]:
        today = _today()
        return [
            {"id": pin["file"].removesuffix(".jpg"), **{key: pin[key] for key in ("title", "until") if pin[key]}}
            for _, pin in self._in_order()
            if screen in pin["screens"] and not rules.is_over(pin["until"], today)
        ]

    def path(self, name: str, screen: str) -> Path | None:
        """Where its picture is. Only the name of one that's on that screen leads anywhere."""
        return next((self._at / f"{each['id']}.jpg" for each in self.on(screen) if each["id"] == name), None)

    def labels(self) -> dict[str, str]:
        """Each one in words, for an administrator to choose from."""
        out = {}
        for its, pin in self._in_order():
            last = date.fromisoformat(pin["until"]) if pin["until"] else None
            until = f"until {last.day} {last:%B}" if last else "until it's taken down"
            out[its] = f"{pin['title'] or 'A picture with no title'}, {until}, from {(self._phones or {}).get(pin['phone']) or 'a phone'}"
        return out


def _today() -> date:
    return dt_util.now().date()


@callback
def every_label(hass: HomeAssistant) -> dict[str, str]:
    pins: PhonePins | None = hass.data.get(PHONE_PINS)
    return pins.labels() if pins else {}


async def async_take_down(hass: HomeAssistant, them: Collection[str]) -> None:
    if them and (pins := hass.data.get(PHONE_PINS)):
        await pins.take_down(them)


@callback
def shown_on(hass: HomeAssistant, screen: str) -> list[dict[str, str]]:
    pins: PhonePins | None = hass.data.get(PHONE_PINS)
    return pins.on(screen) if pins else []


@callback
def file_on(hass: HomeAssistant, name: str, screen: str) -> Path | None:
    pins: PhonePins | None = hass.data.get(PHONE_PINS)
    return pins.path(name, screen) if pins else None


def _picture(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _read(at: Path) -> dict[str, dict[str, Any]]:
    """What was up. Anything the list doesn't have is deleted, and with no list that can be read
    everything is, since there'd be no knowing when to take any of it down."""
    if not at.exists():
        return {}
    kept: dict[str, dict[str, Any]] = {}
    try:
        for its, pin in json.loads((at / "list.json").read_text("utf-8")).items():
            until = None if pin["until"] is None else date.fromisoformat(pin["until"]).isoformat()
            if rules.is_an_id(its) and (at / str(pin["file"])).is_file():
                kept[its] = {"file": str(pin["file"]), "title": str(pin["title"]), "until": until, "screens": [str(each) for each in pin["screens"]], "phone": str(pin["phone"])}
    except Exception:  # noqa: BLE001  whatever's wrong with it, it mustn't stop Inglenook starting
        kept = {}
    if not kept:
        shutil.rmtree(at, ignore_errors=True)
        return {}
    keep = {"list.json", *(pin["file"] for pin in kept.values())}
    _delete(at, [each.name for each in at.iterdir() if each.name not in keep])
    return kept


def _write(at: Path, kept: str, file: str | None = None, drawn: bytes | None = None) -> None:
    """The picture first and the list last, so a power cut leaves one or the other whole."""
    at.mkdir(mode=0o700, parents=True, exist_ok=True)
    if file and drawn:
        (at / file).write_bytes(drawn)
    (at / "list.new").write_text(kept, "utf-8")
    (at / "list.new").replace(at / "list.json")


def _delete(at: Path, files: list[str]) -> None:
    for each in files:
        with suppress(OSError):
            (at / each).unlink(missing_ok=True)


async def async_forget_phone_pins(hass: HomeAssistant, entry_id: str) -> None:
    """Linked phones have been switched off, or Inglenook is being removed."""
    await hass.async_add_executor_job(lambda: shutil.rmtree(_folder(hass, entry_id), ignore_errors=True))
