"""Understanding requests for the TV: open an app, what's there, find a film.

No app, service or make of TV is named here. What can be opened is whatever the home's
own TVs say they have, so it works the same in every home and with next year's apps.
Pure code: finding.py talks to Home Assistant.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

# Never opened by voice in a room, whatever the TV calls it. The place rule covers
# cameras and buying, and a TV can show both. The last few are private.
_NOT_FROM_A_ROOM = re.compile(
    r"\b(?:cameras?|cctv|doorbell|security|alarms?|locks?|shop\w*|stores?|wallet|pay|bank\w*|photos?|gallery|messages?|mail"
    r"|face ?time|calls?|settings|browser|safari|chrome)\b",
    re.IGNORECASE,
)
_ANY_TV = frozenset({"tv", "telly", "television", "screen", "big screen", "tele"})

_POLITE = r"^(?:(?:please|hey|ok|okay|now|can you|could you|will you|can we|can i|let's|lets|(?:i|we) (?:want|would like)(?: to)?|(?:i|we)'d like(?: to)?) )*"
_OPEN = re.compile(_POLITE + r"(?:(?:open|launch|load|start)(?: up)?|put on|put|go to|switch to|switch on|turn on|watch|play) (?P<what>.+)$")
_WHAT_IS_THERE = re.compile(
    _POLITE + r"(?:what(?:'s| is| can (?:i|we)| could (?:i|we)| do we have| have we got)?(?: there)?(?: to)? ?(?:watch|on)(?: on)?"
    r"|(?:what|which) (?:tv )?apps (?:are there|do we have|have we got|does it have|can (?:i|we) (?:use|open|watch))(?: on)?"
    r"|what's on(?: there)?)(?: tonight| now)?$"
)
_FILM_WORDS = r"(?:films?|movies?)"
_SUGGEST = re.compile(
    _POLITE
    + rf"(?:(?:suggest|pick|choose|find|recommend|watch|see|have)(?: me| us)? (?:a|an|some|something) ?(?:good |nice |new |family |funny )*{_FILM_WORDS}?"
    rf"|(?:what|which) {_FILM_WORDS} (?:have we got|do we have|are there|can (?:i|we) watch|shall we watch|should (?:i|we) watch)"
    rf"|(?:a|some) {_FILM_WORDS}|(?:any )?film ideas)(?: for (?:me|us|tonight|the (?:kids|children|family)))?(?: tonight)?$"
)
_TITLE = re.compile(rf"^(?:the )?{_FILM_WORDS} (?:called )?")


@dataclass(frozen=True)
class Asked:
    """What was asked for, and where, both as said."""

    kind: str  # "there", "suggest" or "open"
    what: str = ""
    where: str | None = None
    a_film: bool = False  # said to be a film, or to be watched
    maybe: bool = False  # to be played on something, so worth looking for


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w'+ ]+", " ", text.casefold().replace("\u2019", "'")).split())


def asked_for(text: str, places: Collection[str]) -> Asked | None:
    """Is this about the TV? `places` are the names of the TVs here and their rooms."""
    said, where = _where(plain(text), places)
    if _SUGGEST.match(said):
        return Asked("suggest", where=where)
    if _WHAT_IS_THERE.match(said) and (where or "watch" in said or "app" in said):
        return Asked("there", where=where)
    if match := _OPEN.match(said):
        what = re.sub(r" (?:up|on|please|app)$", "", match["what"]).strip()
        what = re.sub(r" app$", "", what)
        film = bool(_TITLE.match(what))
        what = _TITLE.sub("", what)
        if what and what.removeprefix("the ") not in {*_ANY_TV, *map(plain, places)}:
            verb = said[: match.start("what")]
            a_film = film or verb.endswith("watch ")
            to_play = verb.endswith(("play ", "put on ", "put "))
            return Asked("open", what, where, a_film, bool(where) and to_play and not a_film)
    return None


def _where(said: str, places: Collection[str]) -> tuple[str, str | None]:
    """Take "on the lounge TV" off the end."""
    said = re.sub(r" (?:please|tonight|now)$", "", said)
    names = sorted({*map(plain, places), *_ANY_TV}, key=len, reverse=True)
    pattern = "|".join(map(re.escape, filter(None, names)))
    match = re.search(rf"\b(?:on|in|to)? ?(?:the |my |our )?(?P<where>(?:{pattern})(?: (?:tv|telly|television))?)$", said)
    if match and match.start() > 0 and re.search(r"\b(?:on|in|to) (?:the |my |our )?$", said[: match.start("where")]):
        before = re.sub(r" ?\b(?:on|in|to) (?:the |my |our )?$", "", said[: match.start("where")])
        # "What's on the TV" needs its "on"
        return (f"{before} on" if before in ("what's", "what is") else before), match["where"]
    return said, None


def allowed_from_a_room(app: str) -> bool:
    return not _NOT_FROM_A_ROOM.search(app)


def matching(said: str, names: Iterable[str]) -> list[str]:
    """The names this could mean, best first. "Play" finds "Zed iPlay". More than one
    means asking which."""
    tidy = plain(said).removeprefix("the ")
    wanted = _squash(tidy)
    if len(wanted) < 2:
        return []
    names = list(dict.fromkeys(names))
    exact = [name for name in names if _squash(name) == wanted]
    if exact:
        return exact[:1]
    words = set(tidy.split())
    whole = [name for name in names if words <= set(plain(name).split())]
    if whole or len(wanted) < 3:
        return whole
    return [name for name in names if wanted in _squash(name)]


def _squash(text: str) -> str:
    return re.sub(r"[^\w+]", "", text.casefold())


def films_like(said: str, titles: Iterable[str]) -> list[str]:
    """Films with this title, or starting with it, or holding all its words."""
    wanted, words = plain(said), set(plain(said).split()) - {"the", "a", "an"}
    if not words:
        return []
    titles = list(dict.fromkeys(titles))
    for test in (
        lambda title: plain(title) == wanted or _no_article(title) == _no_article(said),
        lambda title: _no_article(title).startswith(f"{_no_article(said)} "),
        lambda title: words <= set(plain(title).split()),
    ):
        if found := [title for title in titles if test(title)]:
            return found
    return []


def _no_article(text: str) -> str:
    # "Paddington (2014)" is asked for as "Paddington"
    text = re.sub(r"\(\d{4}\)", "", text)
    return re.sub(r"^(?:the|a|an) ", "", plain(text))


_ORDER = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": -1, "latter": -1}
_PICKS_ONE = re.compile(r"^(?:the )?(?P<which>\w+)(?: (?:one|film|movie|app))?$")


def picked(text: str, offered: Sequence[str]) -> str | None:
    """Which of these was chosen? "The second one", or its name. None if it isn't
    clearly one of them, and then nothing is opened."""
    said = plain(text)
    said = re.sub(_POLITE + r"(?:(?:open|play|watch|put on|put|try|have) )?", "", said)
    said = re.sub(r"(?: (?:please|then|on|thanks))+$", "", said)
    if (one := _PICKS_ONE.match(said)) and one["which"] in _ORDER:
        place = _ORDER[one["which"]]
        return offered[place] if place < len(offered) else None
    found = matching(said, offered) or films_like(said, offered)
    return found[0] if len(found) == 1 else None


def music_to_play(text: str, places: Collection[str]) -> tuple[str, str | None] | None:
    """"Play some jazz in the kitchen": what, and where."""
    said, where = _where(plain(text), places)
    match = re.match(_POLITE + r"(?:play|put on)(?: me| us)?(?: some| the song| the album| songs by| music by)? (?P<what>.+)$", said)
    return (match["what"], where) if match else None


def spoken_list(names: Sequence[str], most: int = 6, joiner: str = "and") -> str:
    names = list(names) if len(names) <= most else [*names[:most], f"{len(names) - most} more"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {joiner} {names[-1]}"


def opening(app: str, tv: str, *, child: bool = False) -> str:
    return f"Here comes {app}!" if child else f"Opening {app} on {_the(tv)}."


def playing_music(what: str) -> str:
    return f"Here's {what}!"


def playing(film: str, tv: str) -> str:
    return f"Playing {film} on {_the(tv)}."


def there(apps: Sequence[str], tv: str, *, child: bool = False) -> str:
    if child:
        return f"You can watch {spoken_list(apps, joiner='or')}. Which one would you like?"
    return f"On {_the(tv)} you can open {spoken_list(apps)}."


def suggestion(films: Sequence[str]) -> str:
    return f"How about {spoken_list(films, joiner='or')}?"


def which(names: Sequence[str]) -> str:
    return f"Did you mean {spoken_list(names, joiner='or')}?"


def which_tv(tvs: Sequence[str]) -> str:
    return f"Which one, {spoken_list([_the(tv) for tv in tvs], joiner='or')}?"


def cannot_find(title: str, apps: Sequence[str]) -> str:
    """Honest about what it can't see: most apps don't say what's in them."""
    if not apps:
        return f"I can't find a film called {title} here."
    return f"I can't find a film called {title} here. It might be on {spoken_list(apps, 4, 'or')}, but I can't see inside {'those' if len(apps) > 1 else 'that'}."


def opened_only(app: str, tv: str) -> str:
    return f"I've opened {app} on {_the(tv)}, but I can't start a film in it from here. You'll need to pick it."


def could_not(tv: str) -> str:
    return f"That didn't work on {_the(tv)}."


def _the(tv: str) -> str:
    return tv if plain(tv).startswith(("the ", "my ", "our ")) or "'" in tv else f"the {tv}"
