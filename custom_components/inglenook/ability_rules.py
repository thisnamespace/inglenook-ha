"""What the home can offer a phone, as data: "abilities". Plain rules, with nothing of Home
Assistant's or of any service in them.

An ability has a name, a line that says what it does, some words that ask for it, and what it
has to be told. A phone lists them and runs one by its id. The phone shows an adult each one
before it's used, and home checks everything again, because a phone's own checks aren't enough.

Nothing about a way into the house, an alarm or a camera is ever offered like this, whoever
made it and whatever it's called. Those have a way of their own, with a tap and Face ID.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

READ, CHANGE = "read", "change"
WATCHING, COMING, REQUESTS, DOWNLOADS, PHOTOS, OTHER = "watching", "coming", "requests", "downloads", "photos", "other"

# Why not, in the words both sides use
CHANGED, NO_SUCH, NOT_ALLOWED, NOT_REACHED, NEEDS, DOING, TOO_LATE, FAILED = "changed", "no_such_thing", "not_allowed", "not_reached", "needs", "doing", "too_late", "failed"

MOST_ABILITIES, _A_PAGE, _MOST_PEOPLE = 120, 40, 20
MOST_ONE_PICTURE, MOST_PICTURES = 150_000, 180_000  # bytes, for one and for all of them in an answer

_ID = re.compile(r"[a-z0-9._-]{1,64}")
_WHOLE = re.compile(r"0|[1-9][0-9]{0,8}", re.ASCII)
_DAY = re.compile(r"\d{4}-\d\d-\d\d", re.ASCII)
_KINDS = ("words", "day", "number", "minutes", "age", "choice", "thing")
_NUMBERS = ("number", "minutes", "age")
_GUARDED = re.compile(
    r"(?<![a-z])(?:un|dead|pad|re)?(?:lock(?:s|ed|ing)?|latch(?:es|ed)?)(?![a-z])|(?<![a-z])(?:door|garage|gate|alarm|camera|webcam|siren|intercom|doorbell|entry ?phone|burglar)s?(?![a-z])"
    r"|(?<![a-z])(?:security|cctv)(?![a-z])|(?<![a-z])baby ?(?:monitor|cam)|(?<![a-z])let (?:\w+ ){1,3}in(?![a-z])"
)
# A phrase needs a word of its own, or half of what anybody says would be asking for it
_PLAIN_WORDS = frozenset("a an and any are ask can could do does find for from get give go has have how i in is it its let look me my of on our please put show some tell that the them there this to up us want was we what what's when where which who will with would you your".split())


class Cannot(Exception):
    """Why it wasn't done, in one of the words above."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Need:
    id: str
    kind: str
    name: str
    must: bool = False
    least: int | None = None
    most: int | None = None
    choices: tuple[tuple[str, str], ...] = ()

    def shown(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "is": self.kind, "name": self.name, "must": self.must}
        if self.kind in _NUMBERS:
            out |= {"least": self.least, "most": self.most}
        if self.kind == "choice":
            out["choices"] = [{"id": its, "name": name} for its, name in self.choices]
        return out


@dataclass(frozen=True)
class Ability:
    id: str
    name: str
    about: str
    sort: str
    say: tuple[str, ...] = ()
    needs: tuple[Need, ...] = ()
    does: str = READ
    undo: bool = False
    v: int = 1  # raise it whenever what it does changes

    def shown(self) -> dict[str, Any]:
        return {
            "id": self.id, "v": self.v, "name": self.name, "about": self.about, "sort": self.sort, "say": list(self.say),
            "needs": [each.shown() for each in self.needs], "does": self.does, "undo": self.undo,
        }


@dataclass
class Answer:
    show: list[dict[str, Any]] = field(default_factory=list)
    next: int | None = None
    undo: Callable[[], Awaitable[None]] | None = None  # puts back what was changed


@dataclass(frozen=True)
class Asker:
    """Which phone it is. `sure` raises Cannot if it isn't linked and ticked any more. Something
    that changes anything asks it last thing, since what came before can take seconds."""
    phone: str
    sure: Callable[[], None]


# --- what may be offered ------------------------------------------------------------

def is_guarded(words: str) -> bool:
    """Does it speak of a way in, an alarm or a camera? A word in two alphabets counts, since
    that's only ever done to hide one."""
    plain = unicodedata.normalize("NFKC", words).casefold()
    if any(len({_alphabet(letter) for letter in word if letter.isalpha()}) > 1 for word in re.findall(r"\w+", plain)):
        return True
    return bool(_GUARDED.search(re.sub(r"[\W_]+", " ", plain)) or _GUARDED.search(re.sub(r"[\W_]+", "", plain)) and _GUARDED.search(re.sub(r"[-_.]", "", plain)))


def _alphabet(letter: str) -> str:
    return unicodedata.name(letter, "?").partition(" ")[0]


def _is_line(words: Any, most: int) -> bool:
    return isinstance(words, str) and 0 < len(words.strip()) and len(words) <= most and words.isprintable()


def may_be_offered(its: Ability) -> bool:
    ids = {need.id for need in its.needs}
    if not (
        _ID.fullmatch(its.id) and _is_line(its.name, 40) and _is_line(its.about, 140) and _is_line(its.sort, 30) and its.does in (READ, CHANGE)
        and type(its.v) is int and its.v > 0 and len(its.say) <= 12 and len(its.needs) <= 6 and len(ids) == len(its.needs) and not (its.undo and its.does == READ)
    ):
        return False
    if not all(_is_line(each, 80) and set(gaps := re.findall(r"\{([^{}]*)\}", each)) <= ids and len(gaps) <= 2 and _has_its_own(each) for each in its.say):
        return False
    if not all(map(_is_right, its.needs)):
        return False
    said = [its.id, its.name, its.about, its.sort, *its.say, *(word for need in its.needs for word in (need.id, need.name, *(part for choice in need.choices for part in choice)))]
    return not any(map(is_guarded, said))


def _has_its_own(phrase: str) -> bool:
    return bool(set(re.sub(r"\{[^{}]*\}", " ", phrase).casefold().split()) - _PLAIN_WORDS)


def _is_right(need: Need) -> bool:
    if not _ID.fullmatch(need.id) or not _is_line(need.name, 40) or need.kind not in _KINDS:
        return False
    if need.kind in _NUMBERS:
        return need.least is not None and need.most is not None and 0 <= need.least <= need.most
    return need.kind != "choice" or 0 < len(need.choices) <= 20 and all(_ID.fullmatch(its) and _is_line(name, 40) for its, name in need.choices)


def page(every: Sequence[Ability], start: int, people: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    every = every[:MOST_ABILITIES]
    out: dict[str, Any] = {"list": [each.shown() for each in every[start : start + _A_PAGE]], "of": len(every)}
    if start == 0:
        out["people"] = [{"id": each["id"], "name": each["name"][:40]} for each in people[:_MOST_PEOPLE]]
    if start + _A_PAGE < len(every):
        out["next"] = start + _A_PAGE
    return out


# --- what a phone sends -------------------------------------------------------------

def told(its: Ability, sent: Any) -> dict[str, Any]:
    """What it's been told, each as what it is. Anything missing, odd or extra, and nothing's done."""
    if sent is None:
        sent = {}
    needs = {need.id: need for need in its.needs}
    if not isinstance(sent, dict) or sent.keys() - needs.keys() or any(need.must and need.id not in sent for need in its.needs):
        raise Cannot(NEEDS)
    return {name: _one(needs[name], value) for name, value in sent.items()}


def _one(need: Need, value: Any) -> Any:
    if not isinstance(value, str) or not value.strip() or len(value) > 200 or not value.isprintable():
        raise Cannot(NEEDS)
    if need.kind == "words":
        return value.strip()
    if need.kind in _NUMBERS and _WHOLE.fullmatch(value) and need.least <= int(value) <= need.most:
        return int(value)
    if need.kind == "choice" and value in dict(need.choices) or need.kind == "thing" and len(value.encode()) <= 64:
        return value
    if need.kind == "day" and _DAY.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise Cannot(NEEDS)


# --- what goes back -----------------------------------------------------------------

def fit(shapes: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Only the shapes and fields a phone can draw, each no longer than it takes. A service can
    send anything, and one bad line mustn't lose the rest."""
    left, out = [MOST_PICTURES], []
    for each in shapes:
        if (drawn := _shape(each, left)) is not None and len(out) < 6:
            out.append(drawn)
    return out


def _cut(words: Any, most: int) -> str:
    said = " ".join("".join(letter if letter.isprintable() else " " for letter in str(words or "")).split())
    return said if len(said) <= most else said[: most - 1].rstrip() + "\u2026"


def _number(value: Any, least: float = -1e15, most: float = 1e15) -> float | int | None:
    return value if type(value) in (int, float) and math.isfinite(value) and least <= value <= most else None


def _shape(each: Mapping[str, Any], left: list[int]) -> dict[str, Any] | None:
    kind = each.get("is")
    titled = {"title": _cut(each["title"], 60)} if each.get("title") else {}
    if kind == "line" and each.get("text"):
        return {"is": kind, "text": _cut(each["text"], 400)}
    if kind == "list":
        return {"is": kind, **titled, "items": [_item(item, left) for item in list(each.get("items", ()))[:40]]}
    if kind == "thing" and each.get("item"):
        return {"is": kind, "item": _item(each["item"], left)}
    if kind == "question" and each.get("about") in ("who", "where", "what"):
        known = {"child": False} if each.get("child") is False else {}  # left out unless it's certain that none is
        return {"is": kind, "about": each["about"], "photo": _item(each["photo"], left), "unknown": int(each.get("unknown") or 0), **known}
    if kind == "figure" and (value := _number(each.get("value"))) is not None:
        return {"is": kind, "name": _cut(each.get("name"), 60), "value": value, **{key: _cut(each[key], most) for key, most in (("unit", 12), ("note", 200)) if each.get(key)}}
    if kind == "progress" and (done := _number(each.get("done"))) is not None:
        return {"is": kind, "name": _cut(each.get("name"), 100), "done": min(100, max(0, round(done))), **({"note": _cut(each["note"], 200)} if each.get("note") else {})}
    if kind == "week":
        return {"is": kind, **titled, "days": [{"day": day["day"], "items": [_item(item, left) for item in day["items"][:10]]} for day in list(each.get("days", ()))[:7]]}
    return None


def _item(its: Mapping[str, Any], left: list[int]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": str(its.get("id", "")).encode()[:64].decode(errors="ignore"), "title": _cut(its.get("title"), 100)}
    out |= {key: _cut(its[key], most) for key, most in (("note", 200), ("place", 60), ("whose", 64), ("type", 20)) if its.get(key)}
    out |= {key: its[key] for key in ("day", "until") if isinstance(its.get(key), str) and _DAY.fullmatch(its[key])}
    for key, most in (("age", 21), ("minutes", 100_000), ("count", 10_000_000)):
        if type(its.get(key)) is int and 0 <= its[key] <= most:
            out[key] = its[key]
    if kinds := [_cut(each, 40) for each in its.get("kinds", ()) if isinstance(each, str) and 0 < len(each.split()) <= 3][:5]:
        out["kinds"] = kinds
    if "people" in its:
        out["people"] = [{"id": _cut(each["id"], 64), "name": _cut(each.get("name"), 40)} for each in its["people"][:12]]
    if type(its.get("shared")) is bool:
        out["shared"] = its["shared"]
    picture = its.get("picture")
    if isinstance(picture, str) and picture and (size := len(picture) * 3 // 4) <= min(left[0], MOST_ONE_PICTURE):
        out["picture"], left[0] = picture, left[0] - size
    return out
