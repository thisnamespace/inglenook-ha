"""What a film or a programme is, in plain words: who it suits, how long it is, whether it's been
started, and whose viewing is whose. Plain rules, with nothing of Home Assistant's in them.

An age only comes from a rating that's known. One that isn't known counts as for adults, and is
said to have no age, so nothing is ever guessed to be fine for a child.
"""
from __future__ import annotations

import math
import random
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from difflib import SequenceMatcher
from io import BytesIO
from typing import Any

ADULT = 18
MOST_FETCHED = 3 * 1024 * 1024  # for one poster
MOST_DRAWN, _SIDE, _MOST_SIDE = 8_500, 240, 6000

# The British board goes by whether a film would upset a child of four for a U, and of about eight
# for a PG, so those are the ages here. The American ones are read the same way
# where they give no number: G and TV-G as U, PG as PG, and TV-PG a little older, since it's for
# programmes that may need a grown-up there. R and TV-MA are both for 17 and over.
_UK = {"U": 4, "PG": 8, "12": 12, "12A": 12, "15": 15, "18": 18, "R18": 18}
_US = {"G": 4, "PG": 8, "PG-13": 13, "R": 17, "NC-17": 18, "TV-Y": 0, "TV-Y7": 7, "TV-Y7-FV": 7, "TV-G": 4, "TV-PG": 10, "TV-14": 14, "TV-MA": 17}
_BY_COUNTRY = {"GB": _UK, "US": _US, "": {**_US, **_UK}}
_AN_AGE = re.compile(r"(\d{1,2})[A+]?", re.ASCII)
_COUNTRY = re.compile(r"(?:([A-Z]{2})/)?([A-Z0-9+-]+)", re.ASCII)

# Fixed, so what an adult said yes to on a phone doesn't change when a film is added
MOODS = (
    ("funny", "Something funny"), ("cartoon", "A cartoon"), ("adventure", "An adventure"), ("magic", "Space and magic"), ("mystery", "A mystery"), ("true", "Something true"),
    ("songs", "Songs and music"), ("love", "A love story"), ("scary", "Something scary"),
)
MOOD_KINDS = {
    "funny": {"comedy"}, "cartoon": {"animation", "anime", "cartoon"}, "adventure": {"action", "adventure", "western"}, "magic": {"fantasy", "science fiction", "sci-fi"}, "mystery": {"mystery", "crime", "thriller", "suspense"},
    "true": {"documentary", "biography", "history"}, "songs": {"music", "musical"}, "love": {"romance"}, "scary": {"horror"},
}
_IN_PLAIN_WORDS = {"animation": "Cartoon", "anime": "Cartoon", "science fiction": "Sci-fi", "sci-fi": "Sci-fi", "biography": "True story"}

_WATCHED = {"movie": "Film", "show": "Programme", "episode": "Programme"}
_POSTER = re.compile(r"/library/metadata/\d{1,12}/thumb/\d{1,12}", re.ASCII)
_KEY = re.compile(r"\d{1,12}", re.ASCII)
_SMALL_WORDS = {"the", "a", "an", "and"}


# --- who it suits -------------------------------------------------------------------

def age_of(rating: Any) -> int | None:
    """"gb/15" as 15. None for one that isn't known. Another country's letters aren't read as
    ours, since they can mean something else there, but a number is a number."""
    if not isinstance(rating, str) or not (found := _COUNTRY.fullmatch(rating.strip().upper())):
        return None
    country, said = found[1] or "", found[2]
    if said in (table := _BY_COUNTRY.get(country, {})):
        return table[said]
    if (number := _AN_AGE.fullmatch(said)) and country not in ("GB", "US") and int(number[1]) <= ADULT:
        return int(number[1])
    return None


def _whole(said: Any) -> int:
    return int(said) if isinstance(said, str) and _KEY.fullmatch(said) else 0


def minutes_of(its: Mapping[str, Any]) -> int | None:
    return math.ceil(_whole(its.get("duration")) / 60_000) or None


def suits(its: Mapping[str, Any], age: int, minutes: int | None) -> bool:
    """New to whoever's signed in, right for that age, and over in time. A programme's time is
    one episode's."""
    kind = its.get("type")
    if kind not in ("movie", "show") or _whole(its.get("viewCount")) or _whole(its.get("viewOffset")) or kind == "show" and its.get("viewedLeafCount") != "0":
        return False
    if minutes is not None and ((long := minutes_of(its)) is None or long > minutes):
        return False
    known = age_of(its.get("contentRating"))
    return age >= (ADULT if known is None else known)


def is_for_watching(library: Mapping[str, Any]) -> bool:
    """Not home videos, which look up nothing about themselves, nor one that's been hidden."""
    agent = library.get("agent") or "none"
    return library.get("type") in ("movie", "show") and agent.rsplit(".", 1)[-1] != "none" and library.get("hidden", "0") == "0" and bool(_KEY.fullmatch(library.get("key") or ""))


# --- as a phone gets it -------------------------------------------------------------

def _parts(kind: Any) -> list[str]:
    return [each.strip() for each in re.split(r"[/&,]", str(kind or "")) if each.strip()]


def kinds(said: Iterable[Any]) -> list[str]:
    found: dict[str, str] = {}
    for each in (part for kind in said for part in _parts(kind)):
        plain = _IN_PLAIN_WORDS.get(each.casefold(), each)
        found.setdefault(plain.casefold(), plain)
    return list(found.values())


def has_mood(kind: Any, mood: str) -> bool:
    return any(each.casefold() in MOOD_KINDS[mood] for each in _parts(kind))


def shown(its: Mapping[str, Any], said: Iterable[Any]) -> dict[str, Any]:
    note = ". ".join(filter(None, (str(its.get("year") or ""), str(its.get("summary") or "").strip())))
    return _filled(title=its.get("title"), type=_WATCHED.get(str(its.get("type"))), note=note, age=age_of(its.get("contentRating")), minutes=minutes_of(its), kinds=kinds(said))


def half(its: Mapping[str, Any], said: Iterable[Any]) -> dict[str, Any] | None:
    """One that's been started and not finished. None for the next one of a series, which hasn't."""
    at = _whole(its.get("viewOffset"))
    if its.get("type") not in ("movie", "episode") or not at:
        return None
    long = _whole(its.get("duration"))
    left = max(1, math.ceil((long - at) / 60_000))
    about = f"{left} minute{'' if left == 1 else 's'} left." if long else "Started."
    title = its.get("title")
    if its["type"] == "episode" and its.get("grandparentTitle"):
        where = f"Series {its['parentIndex']}, episode {its['index']}, " if _whole(its.get("parentIndex")) and _whole(its.get("index")) else ""
        title, about = its["grandparentTitle"], f"{where}{title}. {about}"
    return _filled(title=title, type=_WATCHED[its["type"]], note=about, age=age_of(its.get("contentRating")), minutes=minutes_of(its), kinds=kinds(said))


def _filled(**fields: Any) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value not in (None, "", [])}


def handful(found: Sequence[Mapping[str, Any]], many: int, chance: random.Random) -> list[Mapping[str, Any]]:
    """Some of them, never the same some, and one that people liked is likelier. The same film in
    two places is there once."""
    once = {each["same"]: each for each in found}.values()
    return sorted(once, key=lambda each: chance.random() ** (1 / max(1.0, each["liked"]) ** 2), reverse=True)[:many]


# --- have we got it -----------------------------------------------------------------

def _words(title: str) -> list[str]:
    plain = "".join(each for each in unicodedata.normalize("NFKD", title).casefold() if not unicodedata.combining(each))
    words = re.findall(r"\w+", re.sub(r"['\u2019]", "", plain.replace("&", " and ")))
    return [each for each in words if each not in _SMALL_WORDS] or words


def is_it(asked: str, title: Any) -> bool:
    """The service finds things by actor and by near enough, so this says which it really was:
    every word that was asked for is there, or it's only a letter or two out."""
    if not isinstance(title, str) or not (wanted := _words(asked)):
        return False
    there = _words(title)
    if set(wanted) <= _SMALL_WORDS:  # "the" would be half of what there is
        return wanted == re.findall(r"\w+", title.casefold())
    if all(any(each == word or len(each) > 2 and word.startswith(each) for word in there) for each in wanted):
        return True
    numbers = {each for each in wanted if each.isdigit()} == {each for each in there if each.isdigit()}
    return numbers and SequenceMatcher(None, "".join(wanted), "".join(there)).ratio() >= 0.85


# --- whose viewing it is ------------------------------------------------------------

def who(number: Any, name: str, called: Collection[str], listed: Iterable[tuple[str, str]] | None, owner: str | None) -> tuple[str | None, list[dict[str, str]]]:
    """Whose viewing the sign-in shows, and everybody the server will name. `listed` is its own
    list, which it shows only to its owner, or None.

    Its owner is always number 1 on that list, whoever they are, so two servers' ones needn't be the
    same person. They go by the number their account has everywhere, and if the sign-in can't be
    matched to the owner's name, nobody can say whose viewing it is and it's left out."""
    me = f"p-{number}" if type(number) is int and number > 1 else None
    people: dict[str, str] = {}
    if listed is None:
        if me:
            people[me] = name
    else:
        listed = list(listed)
        names = {each.casefold() for each in (owner or "", *(its for their, its in listed if their == "1")) if each.strip()}
        if me and names & {each.casefold() for each in called}:
            people[me] = name
        else:
            me = None
        people |= {f"p-{their}": its for their, its in listed if _whole(their) > 1 and f"p-{their}" not in people}
    return me, [{"id": its, "name": said.strip()} for its, said in people.items() if said.strip()]


# --- a poster -----------------------------------------------------------------------

def is_a_poster(path: Any) -> bool:
    """The server's own, and nowhere else. The sign-in goes with every request."""
    return isinstance(path, str) and bool(_POSTER.fullmatch(path))


def draw(raw: bytes) -> bytes | None:
    """A small JPEG made from its pixels, and None if it isn't a picture. Whatever else was in the
    file is lost. Run where it can take its time."""
    from PIL import Image

    if len(raw) > MOST_FETCHED:
        return None
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as sent:
            if max(sent.size) > _MOST_SIDE or min(sent.size) < 16:  # a few bytes can claim to be enormous
                return None
            sent.draft("RGB", (_SIDE * 2, _SIDE * 2))
            small = sent.convert("RGB")
        small.thumbnail((_SIDE, _SIDE), Image.Resampling.LANCZOS)
        poster = Image.new("RGB", small.size)
        poster.paste(small)
        for quality in (72, 58, 44, 30, 18, 8):
            out = BytesIO()
            poster.save(out, "JPEG", quality=quality, optimize=True)
            if out.tell() <= MOST_DRAWN:
                return out.getvalue()
    except Exception:  # noqa: BLE001  a broken file can fail in any way
        return None
    return None
