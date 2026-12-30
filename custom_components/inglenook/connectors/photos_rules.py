"""Which photos a phone may see, and how they're found and grouped. Plain rules, with nothing of
Home Assistant's in them.

A photo is one of these only if it's in an album that's shared with somebody the owner picked.
Anything archived, locked, in the bin or not a photograph is left out. A screenshot is told by
its kind of file and its name. A photograph of a letter can't be told from any other photograph.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

_PHOTOGRAPHS = frozenset({"image/jpeg", "image/heic", "image/heif", "image/x-adobe-dng", "image/avif"})
_PHOTO_ENDS = (".jpg", ".jpeg", ".heic", ".heif", ".dng", ".avif")
_NOT_PHOTOS = re.compile(r"screen[ _-]?(?:shot|cap|grab|record)|(?<![a-z])scan(?:ned|s)?(?![a-z])|receipt|document", re.I)
_FEWEST, _LONGEST, _GAP = 8, 21, timedelta(hours=40)  # photos and days in a group, and a gap that ends one
_ORDINARY = frozenset("a an and any all at by find for from her his in is it last me my near of on or our photo photograph photographs photos picture pictures show the their them us was we were when where with you your".split())


@dataclass(frozen=True)
class Photo:
    id: str
    owner: str
    taken: datetime  # as the clock said where it was taken
    place: str = ""
    places: tuple[str, ...] = ()
    words: str = ""  # its description
    people: tuple[tuple[str, str], ...] = ()  # id and name, with no name for somebody nobody has named
    albums: tuple[str, ...] = ()
    seen_by: frozenset[str] = frozenset()  # everyone who has it already, by an album
    editors: frozenset[str] = frozenset()  # and those of them who can add to one

    @property
    def day(self) -> date:
        return self.taken.date()


def shared_with(album: Mapping[str, Any]) -> set[str]:
    """Everybody who has it, its owner too. Older versions don't put the owner on the list."""
    return {each["user"]["id"] for each in album.get("albumUsers") or () if each.get("user")} | ({album["ownerId"]} if album.get("ownerId") else set())


def may_add(album: Mapping[str, Any]) -> set[str]:
    """Who can put photos in it. Somebody who could only look isn't given more by a new album."""
    return {each["user"]["id"] for each in album.get("albumUsers") or () if each.get("user") and each.get("role") in ("owner", "editor")} | ({album["ownerId"]} if album.get("ownerId") else set())


def photo(asset: Mapping[str, Any], album: str = "", seen_by: frozenset[str] = frozenset(), editors: frozenset[str] = frozenset()) -> Photo | None:
    """None if it isn't one a phone may see, or it can't be told."""
    name, kind = str(asset.get("originalFileName") or ""), asset.get("originalMimeType")
    if asset.get("type") != "IMAGE" or asset.get("isTrashed") is not False or asset.get("isArchived") is not False or asset.get("isOffline"):
        return None
    if asset.get("visibility", "timeline") != "timeline" or not (kind in _PHOTOGRAPHS or name.lower().endswith(_PHOTO_ENDS)) or _NOT_PHOTOS.search(name):
        return None
    try:
        taken = datetime.fromisoformat(str(asset["localDateTime"])).replace(tzinfo=None)
        its, owner = str(asset["id"]), str(asset["ownerId"])
    except (KeyError, ValueError):
        return None
    more = asset.get("exifInfo") or {}
    places = tuple(str(more[each]) for each in ("city", "state", "country") if more.get(each))
    people = tuple((str(each["id"]), str(each.get("name") or "")) for each in asset.get("people") or () if each.get("id") and not each.get("isHidden"))
    return Photo(its, owner, taken, places[0] if places else "", places, str(more.get("description") or "").strip(), people, (album,) if album else (), seen_by, editors)


def join(found: Iterable[Photo]) -> dict[str, Photo]:
    """One of each. The same photo can be in two albums, and can come once with its people and once without."""
    out: dict[str, Photo] = {}
    for each in found:
        if had := out.get(each.id):
            each = replace(each, albums=tuple(dict.fromkeys((*had.albums, *each.albums))), people=each.people or had.people, seen_by=had.seen_by | each.seen_by, editors=had.editors | each.editors)
        out[each.id] = each
    return out


# --- finding ---------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    plain = "".join(each for each in unicodedata.normalize("NFKD", text).casefold() if not unicodedata.combining(each))
    return re.findall(r"\w+", re.sub(r"['\u2019]s?\b", "", plain))


def said(photo: Photo) -> set[str]:
    """Everything that's known of it, as words."""
    return set(_words(" ".join((photo.words, *photo.places, *photo.albums, *(name for _, name in photo.people), photo.taken.strftime("%B %Y")))))


def narrow(photos: Iterable[Photo], first: date | None = None, last: date | None = None, place: str | None = None) -> list[Photo]:
    wanted = set(_words(place or ""))
    return [each for each in photos if (not first or each.day >= first) and (not last or each.day <= last) and (not place or wanted and wanted <= set(_words(" ".join(each.places))))]


def look(photos: Collection[Photo], words: str) -> tuple[list[Photo], str]:
    """The ones whose own words answer it, and what's still to be looked for in the pictures.
    With "Ella on a swing", hers are found by her name and the swing is left."""
    wanted = [each for each in _words(words) if each not in _ORDINARY]
    known = {each.id: said(each) for each in photos}
    everything = set().union(*known.values()) if known else set()
    here, left = [each for each in wanted if each in everything], [each for each in wanted if each not in everything]
    found = [each for each in photos if set(here) <= known[each.id]]
    if here and not found:  # each word is known, and never together, so the picture itself has to answer
        return list(photos), " ".join(wanted)
    return found, " ".join(left)


def this_day(photos: Iterable[Photo], day: date) -> list[Photo]:
    return [each for each in photos if (each.day.month, each.day.day) == (day.month, day.day) and each.day.year != day.year]


# --- groups worth an album ---------------------------------------------------------------

@dataclass(frozen=True)
class Group:
    photos: tuple[Photo, ...]
    place: str

    @property
    def everyone(self) -> frozenset[str]:
        """Who has every one of them already. An album of them is shared with nobody else."""
        return frozenset.intersection(*(each.seen_by for each in self.photos))

    @property
    def editors(self) -> frozenset[str]:
        return frozenset.intersection(*(each.editors for each in self.photos))

    @property
    def id(self) -> str:
        """For exactly these. One more photo and it's another group, so nobody makes an album they weren't shown."""
        return "g-" + hashlib.sha256(" ".join(sorted(each.id for each in self.photos)).encode()).hexdigest()[:24]


def groups(photos: Iterable[Photo], home: str = "") -> list[Group]:
    """Days away, or a few full ones, that haven't an album of their own already. Newest first."""
    runs: list[list[Photo]] = []
    for each in sorted(photos, key=lambda its: (its.taken, its.id)):
        if runs and each.taken - runs[-1][-1].taken <= _GAP and (not each.place or not (was := _place(runs[-1])) or each.place == was):
            runs[-1].append(each)
        else:
            runs.append([each])
    sizes = Counter(album for run in runs for each in run for album in each.albums)
    out = []
    for run in runs:
        place = _place(run)
        if len(run) < _FEWEST or (run[-1].day - run[0].day).days > _LONGEST or not place or place == home:
            continue
        mine = Counter(album for each in run for album in each.albums)
        if any(count >= 0.8 * len(run) and sizes[album] <= 1.5 * len(run) for album, count in mine.items()):
            continue  # that's what the album is
        out.append(Group(tuple(run), place))
    return out[::-1]


def _place(run: Sequence[Photo]) -> str:
    known = Counter(each.place for each in run if each.place)
    return known.most_common(1)[0][0] if known else ""


def most_usual_place(photos: Iterable[Photo]) -> str:
    """Where they live, near enough: where photos were taken on the most different days."""
    days = Counter(place for place, _ in {(each.place, each.day) for each in photos if each.place})
    return days.most_common(1)[0][0] if days else ""


# --- questions -----------------------------------------------------------------------------

def question(photo: Photo) -> str | None:
    """What isn't known. Never who: whether a stranger is a child can't be told here."""
    if photo.words:
        return None
    return "what" if photo.place else "where"
