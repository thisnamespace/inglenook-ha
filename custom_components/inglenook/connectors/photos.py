"""The family's own shared photos, kept by Immich: found, put in albums, and asked about.

It speaks through the integration they've already set up, with the key that holds, and only sees
photos in albums shared with somebody the owner has picked (photos_rules.py). It can add a
description, make an album, and take back either. It never deletes, moves or hides a photo.

Which photo was seen last, what was looked for and what was answered are never kept. What is kept
is the ids of photos and people to leave alone. Every picture is drawn again before it's sent, so
where it was taken and what with don't go with it.
"""
from __future__ import annotations

import asyncio
import base64
import io
import random
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import date
from time import monotonic
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .. import ability_rules as rules
from ..ability_rules import Ability, Answer, Asker, Cannot, Need
from ..home_link import PHOTOS
from . import photos_rules
from .photos_rules import Group, Photo

_FRESH = 600  # seconds that an album is remembered for, if nothing says it's changed
_A_PAGE, _GROUPS, _QUESTIONS = 20, 10, 5
_THUMB, _WHOLE = (240, 9_000), (1600, 140_000)  # longest side, and bytes
_PHOTO, _PERSON = Need("photo", "thing", "Photo", must=True), Need("person", "thing", "Person")
_CHANGE = {"sort": rules.PHOTOS, "does": rules.CHANGE, "undo": True}

# Each with what the key has to be allowed. One that isn't there is left off the list
_ABILITIES: tuple[tuple[Ability, frozenset[str]], ...] = (
    (Ability("photos.search", "Find photos", "Finds photos in the albums you share, by who, what, where or when.", rules.PHOTOS, ("photos of {words}", "find a picture of {words}", "pictures from {place}"), (Need("words", "words", "What's in it"), Need("from", "day", "From"), Need("until", "day", "Until"), Need("place", "words", "Place"))), frozenset()),
    (Ability("photos.this_day", "On this day", "Shows photos you share that were taken on this day in other years.", rules.PHOTOS, ("photos from this day in other years", "on this day"), (Need("day", "day", "Day", must=True),)), frozenset()),
    (Ability("photos.albums", "Photos worth an album", "Shows days away that haven't got an album of their own yet.", rules.PHOTOS, ("which photos should be an album", "suggest an album")), frozenset({"album.create", "album.delete"})),
    (Ability("photos.make_album", "Make an album", "Makes an album of photos you share, and shares it with the same people. No photo is moved.", needs=(Need("group", "thing", "Photos", must=True), Need("name", "words", "Name", must=True)), **_CHANGE), frozenset({"album.create", "album.delete"})),
    (Ability("photos.ask", "Questions about photos", "Picks a few photos you share that have no description, to ask about.", rules.PHOTOS, ("ask me about our photos",)), frozenset({"asset.update"})),
    (Ability("photos.describe", "Describe a photo", "Saves your words as the photo's description, where everyone who shares it can read them.", needs=(_PHOTO, Need("words", "words", "Description", must=True)), **_CHANGE), frozenset({"asset.update"})),
    (Ability("photos.dont_ask", "Don't ask about a photo", "Never asks about that photo again. The photo isn't changed.", needs=(_PHOTO,), **_CHANGE), frozenset()),
    (Ability("photos.rest", "Leave a photo or person out", "Leaves a photo or a person out of everything but a search. No photo is hidden or deleted.", needs=(_PERSON, Need("photo", "thing", "Photo")), **_CHANGE), frozenset()),
    (Ability("photos.picture", "See a photo", "Shows one photo you share, larger.", rules.PHOTOS, needs=(_PHOTO,)), frozenset()),
)


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, dict[str, list[str]]]]:
    return Store(hass, 1, f"inglenook.photos_left_alone.{entry_id}", private=True)


class Photos:
    tick = PHOTOS

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, picked: Sequence[str]) -> None:
        self._hass, self._libraries = hass, [_Library(hass, *each.split("/", 1)) for each in _joined(picked)]
        self._store, self._alone = _store(hass, entry.entry_id), None
        self._lock = asyncio.Lock()

    @staticmethod
    async def found(hass: HomeAssistant) -> dict[str, str]:
        """Each person that somebody's photos are shared with, for the owner to pick."""
        out: dict[str, str] = {}
        for entry in hass.config_entries.async_loaded_entries("immich"):
            its = _Library(hass, entry.entry_id, "")
            try:
                async with asyncio.timeout(5):
                    me = await its.me()
                    albums = await its.albums()
            except (Cannot, TimeoutError, KeyError, aiohttp.ClientError):
                continue
            people = {each["user"]["id"]: each["user"].get("name") or "Somebody" for album in albums for each in album.get("albumUsers") or () if each.get("user")}
            people |= {album["owner"]["id"]: album["owner"].get("name") or "Somebody" for album in albums if album.get("owner")}
            out |= {f"{entry.entry_id}/{user}": f"{entry.title}: albums shared with {name}" for user, name in sorted(people.items(), key=lambda each: each[1]) if user != me["id"]}
        return out

    @staticmethod
    async def forget(hass: HomeAssistant, entry_id: str) -> None:
        await _store(hass, entry_id).async_remove()

    async def async_close(self) -> None:
        for each in self._libraries:
            each.close()

    async def people(self) -> list[dict[str, str]]:
        return []

    async def abilities(self) -> list[Ability]:
        if not self._libraries:
            return []
        may = await self._libraries[0].may()
        return [its for its, needs in _ABILITIES if may is None or needs <= may]

    async def run(self, its: Ability, told: Mapping[str, Any], start: int, asker: Asker) -> Answer:
        if self._alone is None:
            self._alone = await self._store.async_load() or {}
        try:
            return await getattr(self, "_" + its.id.partition(".")[2])(told, asker if its.does == rules.CHANGE else start)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise Cannot(rules.NOT_REACHED) from err

    # --- looking ------------------------------------------------------------------------

    async def _every(self) -> dict[str, Photo]:
        """All of them. One library that's away doesn't hide another's."""
        found = await asyncio.gather(*(each.photos() for each in self._libraries), return_exceptions=True)
        if bad := next((each for each in found if isinstance(each, BaseException)), None):
            if all(isinstance(each, BaseException) for each in found):
                raise bad
        return {key: each for some in found if isinstance(some, dict) for key, each in some.items()}

    async def _rested(self) -> list[Photo]:
        """All but what's to be left alone."""
        photos, people = set(self._alone.get("photos", ())), set(self._alone.get("people", ()))
        return [each for each in (await self._every()).values() if each.id not in photos and not people & {its for its, _ in each.people}]

    async def _search(self, told: Mapping[str, Any], start: int) -> Answer:
        if not told or told.get("from") and told.get("until") and told["from"] > told["until"]:
            raise Cannot(rules.NEEDS)
        found = photos_rules.narrow((await self._every()).values(), told.get("from"), told.get("until"), told.get("place"))
        if words := told.get("words"):
            found, left = photos_rules.look(found, words)
            if left and found:
                near = await asyncio.gather(*(each.like(left, told.get("from"), told.get("until")) for each in self._libraries))
                order = [its for some in near for its in some]
                there = {each.id: each for each in found}
                found = [there[its] for its in order if its in there][:40]
        return await self._listed(found, start)

    async def _this_day(self, told: Mapping[str, Any], start: int) -> Answer:
        return await self._listed(photos_rules.this_day(await self._rested(), told["day"]), start)

    async def _listed(self, found: Iterable[Photo], start: int) -> Answer:
        found = sorted(found, key=lambda each: (each.taken, each.id))
        return Answer([{"is": "list", "items": [_item(*each) for each in await self._drawn(found[start : start + _A_PAGE])]}], next=start + _A_PAGE if start + _A_PAGE < len(found) else None)

    async def _picture(self, told: Mapping[str, Any], _start: int) -> Answer:
        its = await self._one(told["photo"])
        if not (drawn := await self._drawn([its], _WHOLE)):
            raise Cannot(rules.NO_SUCH)
        if drawn[0][1] is None:
            raise Cannot(rules.NOT_REACHED)
        return Answer([{"is": "thing", "item": _item(*drawn[0])}])

    async def _one(self, name: str) -> Photo:
        if its := (await self._every()).get(name):
            return its
        raise Cannot(rules.NO_SUCH)

    def _library(self, its: Photo) -> _Library:
        return next(each for each in self._libraries if each.has(its.id))

    async def _drawn(self, photos: Sequence[Photo], size: tuple[int, int] = _THUMB) -> list[tuple[Photo, str | None]]:
        """Each with its picture, if there is one. Each is looked at again first, since an album is
        remembered for a while. One that's been archived, locked or binned since isn't sent."""
        few = asyncio.Semaphore(6)

        async def one(its: Photo) -> tuple[Photo, str | None] | None:
            async with few:
                library = self._library(its)
                if not await library.is_still_seen(its.id):
                    return None
                try:
                    return its, await self._hass.async_add_executor_job(redrawn, await library.picture(its.id, size is _WHOLE), *size)
                except (OSError, aiohttp.ClientError):  # the list is still worth having without it
                    return its, None

        return [each for each in await asyncio.gather(*map(one, photos)) if each]

    # --- albums -----------------------------------------------------------------------------

    async def _groups(self) -> list[Group]:
        """Of one library, and only photos its key may put in an album."""
        out: list[Group] = []
        rested = await self._rested()
        for library in self._libraries:
            me = (await library.me())["id"]
            mine = [each for each in rested if library.has(each.id) and each.owner == me]
            out += [each for each in photos_rules.groups(mine, photos_rules.most_usual_place(mine)) if library.those_picked(each)]
        return out

    async def _albums(self, _told: Mapping[str, Any], start: int) -> Answer:
        found = await self._groups()
        some = found[start : start + _GROUPS]
        drawn = await self._drawn([each.photos[len(each.photos) // 2] for each in some])
        pictures = {its.id: picture for its, picture in drawn if picture}
        items = [
            {"id": each.id, "title": each.place, "day": str(each.photos[0].day), "until": str(each.photos[-1].day), "place": each.place, "count": len(each.photos), "type": "album", "shared": True, **({"picture": pictures[middle]} if (middle := each.photos[len(each.photos) // 2].id) in pictures else {})}
            for each in some
        ]
        return Answer([{"is": "list", "items": items}], next=start + _GROUPS if start + _GROUPS < len(found) else None)

    async def _make_album(self, told: Mapping[str, Any], asker: Asker) -> Answer:
        group = next((each for each in await self._groups() if each.id == told["group"]), None)
        if group is None:
            raise Cannot(rules.NO_SUCH)
        return Answer(undo=await self._library(group.photos[0]).make(told["name"], group, asker.sure))

    # --- questions ----------------------------------------------------------------------------

    async def _ask(self, _told: Mapping[str, Any], _start: int) -> Answer:
        not_again, askable, rested = set(self._alone.get("not_asked", ())), [], await self._rested()
        for library in self._libraries:
            me = (await library.me())["id"]  # only a photo's owner can describe it
            askable += [each for each in rested if library.has(each.id) and each.owner == me and each.id not in not_again and photos_rules.question(each)]
        some = random.sample(askable, min(_QUESTIONS, len(askable)))
        return Answer([
            {"is": "question", "about": photos_rules.question(each), "photo": _item(each, picture), "unknown": sum(not name for _, name in each.people)}
            for each, picture in await self._drawn(some, (480, 30_000)) if picture
        ])

    async def _describe(self, told: Mapping[str, Any], asker: Asker) -> Answer:
        its = await self._one(told["photo"])
        library = self._library(its)
        if not await library.is_still_seen(its.id):
            raise Cannot(rules.NO_SUCH)
        if its.owner != (await library.me())["id"]:
            raise Cannot(rules.NOT_ALLOWED)
        return Answer(undo=await library.describe(its.id, told["words"], asker.sure))

    async def _dont_ask(self, told: Mapping[str, Any], asker: Asker) -> Answer:
        return Answer(undo=await self._leave("not_asked", (await self._one(told["photo"])).id, asker))

    async def _rest(self, told: Mapping[str, Any], asker: Asker) -> Answer:
        if len(told) != 1:
            raise Cannot(rules.NEEDS)
        if its := told.get("photo"):
            return Answer(undo=await self._leave("photos", (await self._one(its)).id, asker))
        if not any(told["person"] == who for each in (await self._every()).values() for who, _ in each.people):
            raise Cannot(rules.NO_SUCH)
        return Answer(undo=await self._leave("people", told["person"], asker))

    async def _leave(self, which: str, its: str, asker: Asker) -> Callable[[], Awaitable[None]]:
        """With which phones asked, so that one changing its mind doesn't change it for another."""
        asker.sure()
        had = asker.phone in self._alone.get(which, {}).get(its, ())

        async def keep(inside: bool) -> None:
            async with self._lock:
                by = [each for each in self._alone.get(which, {}).get(its, ()) if each != asker.phone] + [asker.phone] * inside
                left = {key: each for key, each in self._alone.get(which, {}).items() if key != its}
                self._alone = {**self._alone, which: {**left, its: by} if by else left}
                await self._store.async_save(self._alone)

        async def back() -> None:
            if not had:
                await keep(False)

        await keep(True)
        return back


def _joined(picked: Sequence[str]) -> list[str]:
    """One library for each that's set up, with everybody who was picked for it."""
    by: dict[str, list[str]] = {}
    for each in picked:
        entry, _, user = each.partition("/")
        if entry and user:
            by.setdefault(entry, []).append(user)
    return [f"{entry}/{','.join(users)}" for entry, users in by.items()]


def _item(its: Photo, picture: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": its.id, "title": "", "note": its.words, "day": str(its.day), "place": its.place, "type": "photo", "shared": True, "people": [{"id": who, "name": name} for who, name in its.people]}
    return out | ({"picture": picture} if picture else {})


def redrawn(data: bytes, longest: int, most: int) -> str | None:
    """The same picture as a JPEG with nothing else in it, or None if it can't be read."""
    from PIL import Image

    try:
        if len(data) > 12_000_000:
            return None
        with Image.open(io.BytesIO(data)) as raw:
            if raw.width * raw.height > 40_000_000:
                return None
            clean = raw.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    clean.info.clear()
    clean.thumbnail((longest, longest))
    for quality in (82, 72, 62, 50, 38, 26):
        out = io.BytesIO()
        clean.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= most:
            return base64.urlsafe_b64encode(out.getvalue()).decode().rstrip("=")
    return redrawn(data, longest * 3 // 4, most) if longest > 60 else None


class _Library:
    """One of them, and what's been read from it. Nothing here is written down."""

    def __init__(self, hass: HomeAssistant, entry_id: str, users: str) -> None:
        self._hass, self._entry_id, self._users = hass, entry_id, set(filter(None, users.split(",")))
        self._read: dict[str, tuple[Any, float, list[Photo]]] = {}  # an album's photos, when it had last changed, and when it was read
        self._photos: dict[str, Photo] = {}
        self._reading: asyncio.Task[dict[str, Photo]] | None = None
        self._me: dict[str, Any] | None = None
        self._may: tuple[frozenset[str] | None, float] | None = None

    def close(self) -> None:
        if self._reading:
            self._reading.cancel()

    async def _ask(self, where: str, how: str = "GET", params: dict[str, str] | None = None, **more: Any) -> Any:
        entry = self._hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            raise Cannot(rules.NOT_REACHED)
        return await entry.runtime_data.api.api.async_do_request(where, params, method=how, **more)

    async def me(self) -> dict[str, Any]:
        if self._me is None:
            self._me = await self._ask("users/me")
        return self._me

    async def may(self) -> frozenset[str] | None:
        """What its key is allowed. None if that can't be told, and then everything's offered and may be refused."""
        if self._may is None or monotonic() - self._may[1] > 3600:
            try:
                its = await self._ask("api-keys/me")
                can = frozenset(its["permissions"])
                self._may = None if "all" in can else can, monotonic()
            except Exception:  # noqa: BLE001  an older version, or one that's away
                return self._may[0] if self._may else None
        return self._may[0]

    async def albums(self) -> list[dict[str, Any]]:
        """The ones that are shared. How to ask for only those has changed between versions, so it's gone through here."""
        found = await self._ask("albums", params={"shared": "true"})
        return [each for each in found if len(photos_rules.shared_with(each)) > 1]

    async def photos(self) -> dict[str, Photo]:
        """Read by a task of its own, so a library that's slow to read the first time is ready the next."""
        if self._reading is None or self._reading.done():
            self._reading = self._hass.async_create_background_task(self._read_all(), "Reading shared photos")
        return await asyncio.shield(self._reading)

    async def _read_all(self) -> dict[str, Photo]:
        me = (await self.me())["id"]
        albums = {each["id"]: each for each in await self.albums() if me in (who := photos_rules.shared_with(each)) and who & self._users}
        self._read = {key: each for key, each in self._read.items() if key in albums}
        for key, each in albums.items():
            stamp = (each.get("updatedAt"), each.get("assetCount"), each.get("lastModifiedAssetTimestamp"), each.get("albumName"), sorted(photos_rules.shared_with(each)))
            had = self._read.get(key)
            if had is None or had[0] != stamp or monotonic() - had[1] > _FRESH:
                self._read[key] = stamp, monotonic(), await self._album(each)
        self._photos = photos_rules.join(photo for _, _, some in self._read.values() for photo in some)
        return self._photos

    async def _album(self, album: Mapping[str, Any]) -> list[Photo]:
        """What's in it. A search that didn't go by the album would answer with everything, so what
        it says is held against the album's own list, or its own count."""
        found = await self._inside(album["id"])
        whole = await self._ask(f"albums/{album['id']}")
        if (there := whole.get("assets")) is not None:  # before version 3, a search leaves out what the others put in, too
            ids = {each["id"] for each in there}
            found = [*there, *(each for each in found if each["id"] in ids)]
        elif len(found) > whole["assetCount"]:
            raise Cannot(rules.FAILED)
        about = str(album.get("albumName") or ""), frozenset(photos_rules.shared_with(album)), frozenset(photos_rules.may_add(album))
        return list(photos_rules.join(each for asset in found if (each := photos_rules.photo(asset, *about))).values())

    async def _inside(self, key: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        page: int | None = 1
        while page and page <= 60:
            said = (await self._ask("search/metadata", "POST", data={"albumIds": [key], "withExif": True, "withPeople": True, "size": 500, "page": page}))["assets"]
            found += said["items"]
            page = int(said["nextPage"]) if said.get("nextPage") else None
        return found

    def has(self, its: str) -> bool:
        return its in self._photos

    async def like(self, words: str, first: date | None, last: date | None) -> list[str]:
        """What the service thinks they look like. Nothing, if it's been set not to look."""
        when = {**({"takenAfter": f"{first}T00:00:00.000Z"} if first else {}), **({"takenBefore": f"{last}T23:59:59.999Z"} if last else {})}
        try:
            said = await self._ask("search/smart", "POST", data={"query": words, "type": "IMAGE", "size": 200, **when})
        except (aiohttp.ClientError, TimeoutError, Cannot):
            raise
        except Exception:  # noqa: BLE001  it says no with an error of its own
            return []
        return [each["id"] for each in said["assets"]["items"]]

    async def is_still_seen(self, its: str) -> bool:
        try:
            return photos_rules.photo(await self._ask(f"assets/{its}")) is not None
        except (aiohttp.ClientError, TimeoutError, Cannot):
            raise
        except Exception:  # noqa: BLE001  it says no to one that's locked or gone, with an error of its own
            return False

    async def picture(self, its: str, whole: bool) -> bytes:
        return await self._ask(f"assets/{its}/thumbnail", params={"size": "preview" if whole else "thumbnail"}, application="octet-stream")

    async def describe(self, its: str, words: str, sure: Callable[[], None]) -> Callable[[], Awaitable[None]]:
        async def now() -> str:
            return ((await self._ask(f"assets/{its}")).get("exifInfo") or {}).get("description") or ""

        async def write(new: str) -> None:
            await self._ask(f"assets/{its}", "PUT", data={"description": new})
            self._read.clear()

        before = await now()
        sure()
        await write(words)

        async def back() -> None:
            if await now() != words:  # somebody's changed it since, and theirs stays
                raise Cannot(rules.TOO_LATE)
            await write(before)

        return back

    def those_picked(self, group: Group) -> list[str]:
        return sorted(group.everyone & self._users)

    async def make(self, name: str, group: Group, sure: Callable[[], None]) -> Callable[[], Awaitable[None]]:
        with_them = [{"userId": each, "role": "editor" if each in group.editors else "viewer"} for each in self.those_picked(group)]
        sure()
        made = await self._ask("albums", "POST", data={"albumName": name, "assetIds": [each.id for each in group.photos], "albumUsers": with_them})
        self._read.clear()

        async def inside() -> set[str]:
            return {each["id"] for each in (await self._ask(f"albums/{made['id']}")).get("assets") or await self._inside(made["id"])}

        put = await inside()

        async def back() -> None:
            """Only the album goes, and only if nobody has put anything of theirs in it."""
            its = await self._ask(f"albums/{made['id']}")
            if its.get("albumName") != name or its.get("assetCount") != len(put) or await inside() != put:
                raise Cannot(rules.TOO_LATE)
            await self._ask(f"albums/{made['id']}", "DELETE", application="octet-stream")
            self._read.clear()

        return back
