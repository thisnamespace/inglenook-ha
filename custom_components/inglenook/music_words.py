"""What music was asked for, which of the things a player found is meant, and "next episode".
Pure code: music.py talks to Home Assistant.

No service is named here. Everything goes by what the home's own players say they have.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from .watch import _where, plain

MUSIC, PLAYLIST, RADIO, SOMETHING = "music", "playlist", "radio", "something"
EPISODE, ONE = "episode", "one"

_POLITE = r"^(?:(?:please|hey|ok|okay|now|just|can you|could you|will you|can we|can i|let's|lets|(?:i|we) (?:want|would like)(?: to)?|(?:i|we)'d like(?: to)?) )*"
_PLAY = r"(?:play|listen to|hear)(?: me| us)?"
_RADIO = re.compile(
    rf"{_POLITE}(?:(?:{_PLAY}|put on|turn on|switch on|start)(?: the| some| my)? radio|(?:put|turn|switch) (?:the )?radio on|(?:the )?radio on)$"
)
_STATION = re.compile(rf"{_POLITE}(?:{_PLAY}|put on|turn on|switch on|tune (?:in )?to) (?:the )?(?:radio )?station (?P<what>.+)$")
_PLAYLIST = re.compile(
    rf"{_POLITE}(?:{_PLAY}|put on|start|shuffle) (?:(?:the |my |our |a )?playlist(?: (?:called |named )?(?P<after>.+))?|(?:(?:the|my|our|a|an) )?(?P<before>.+?) playlist)$"
)
_SOMETHING = re.compile(
    rf"{_POLITE}(?:(?:{_PLAY}|put on)(?: some| the| my| any)? (?:music|songs?|tunes?|something)|(?:put|turn) (?:some |the )?music on|(?:some )?music(?: on)?)$"
)
_BY_NAME = re.compile(
    rf"{_POLITE}(?:{_PLAY}(?: some| any| a bit of| the song| the album| the artist| the track| (?:the )?(?:music|songs?|something) (?:by|from))?"
    r"|put on (?:some|a bit of|the song|the album|the track|(?:some )?(?:music|songs?|something) (?:by|from))) (?P<what>.+)$"
)
# "Play it", "play with me", "play a game", "play the next one" aren't the name of anything
_NOT_A_NAME = re.compile(
    r"^(?:it|that|this|them|one|with (?:me|us)|along|(?:a|the|another|some) games?|(?:hide and seek|i spy)|(?:the )?(?:next|previous|last)(?: (?:one|song|track|episode))?|up|on)$"
)


_OFF = re.compile(rf"{_POLITE}(?:(?:turn|switch|put) (?:the )?(?:radio|music) off|(?:turn|switch) off (?:the )?(?:radio|music)|stop (?:the )?radio|(?:radio|music) off)$")
_GO_ON = re.compile(rf"{_POLITE}(?:press )?play(?: again)?$")


def reworded(text: str) -> str | None:
    """"Turn off the radio" and a bare "play", as Home Assistant knows them."""
    said = re.sub(r" please$", "", plain(text))
    if _NEXT.match(said):  # and it wasn't an episode
        return "next"
    return "pause" if _OFF.match(said) else "resume" if _GO_ON.match(said) else None


@dataclass(frozen=True)
class Wanted:
    kind: str
    what: str = ""
    by: str = ""  # "Paper Boats by The Larks"
    where: str | None = None

    def ways_to_ask(self) -> list[str]:
        """Some players search everything at once, and some only titles."""
        return list(dict.fromkeys([f"{self.what} {self.by}".strip(), self.what] if self.by else [self.what]))

    def names(self) -> list[str]:
        """What the right one might be called. "Stand by Me" is all title."""
        return [f"{self.what} by {self.by}", self.what] if self.by else [self.what]


def asked_for(text: str, places: Collection[str]) -> Wanted | None:
    """Is this music to play? `places` are the rooms, and the players in them."""
    said, where = _where(plain(text), places)
    if _RADIO.match(said):
        return Wanted(RADIO, where=where)
    if match := _STATION.match(said):
        return Wanted(MUSIC, match["what"], where=where)
    if _SOMETHING.match(said):
        return Wanted(SOMETHING, where=where)
    if match := _PLAYLIST.match(said):
        return Wanted(PLAYLIST, match["after"] or match["before"] or "", where=where)
    match = _BY_NAME.match(said)
    if match is None or _NOT_A_NAME.match(match["what"]):
        return None
    what, _, by = match["what"].rpartition(" by ")
    if what in ("songs", "music", "something", "a song", "anything"):
        what = ""
    return Wanted(MUSIC, what, by, where) if what else Wanted(MUSIC, by, where=where)


def best(wanted: Wanted, titles: Sequence[str]) -> tuple[int, bool] | None:
    """Which of these is the one, and whether that's certain. The whole title first, then
    the start of one, then one with all the words in it. None if nothing is near."""
    tidy = [_tidy(title) for title in titles]
    for name in map(_tidy, wanted.names()):
        if name and name in tidy:
            return tidy.index(name), True
    for name in map(_tidy, wanted.names()):
        words = set(name.split())
        for near in (lambda title: title.startswith(f"{name} "), lambda title: words <= set(title.split())):
            if words and (found := next((n for n, title in enumerate(tidy) if near(title)), None)) is not None:
                return found, False
    return None


def _tidy(title: str) -> str:
    title = re.sub(r"\((?!explicit)[^)]*\)|\[(?!explicit)[^]]*\]", " ", title.casefold())
    return re.sub(r"^(?:the|a|my|our) |\b(?:playlist|radio)$", "", plain(title)).strip()


_EXPLICIT = re.compile(r"[\[(]\s*(?:explicit(?: \w+)?|e|uncensored|dirty(?: version)?)\s*[\])]|\bexplicit(?: version| lyrics)?\s*$|\U0001F174", re.IGNORECASE)


def marked_explicit(title: str) -> bool:
    """Does its title say so? Home Assistant has nowhere else for a player to say it, so one
    that isn't marked could still be."""
    return bool(_EXPLICIT.search(title))


# --- where to look ----------------------------------------------------------

_LIKELY = {
    PLAYLIST: (r"playlists?", r"favou?rites?|librar(?:y|ies)|music", r"$^"),
    RADIO: (r"favou?rites?|presets?", r"radio|stations?|tuner", r"$^"),
    SOMETHING: (r"favou?rites?|presets?", r"playlists?", r"librar(?:y|ies)|music"),
    MUSIC: (r"favou?rites?|presets?|playlists?", r"radio|stations?|music|songs?|tracks?|albums?|artists?", r"librar(?:y|ies)|local"),
}
_RADIO_FOLDER = re.compile(r"\b(?:radio|stations?|tuner)\b", re.IGNORECASE)


def how_likely(kind: str, folder: str) -> int:
    """Which folder to open first. Nought is the likeliest."""
    said = plain(folder)
    return next((n for n, words in enumerate(_LIKELY[kind]) if re.search(rf"\b(?:{words})\b", said)), 3)


def is_for_radio(folder: str) -> bool:
    return bool(_RADIO_FOLDER.search(folder))


# --- the next episode -------------------------------------------------------

_NEXT = re.compile(
    rf"{_POLITE}(?:(?:play|put on|watch|skip to|go to|start|on to)(?: us| me)? )?(?:the |my )?next (?P<which>episode|one)(?: of (?:it|this|that|the \w+))?$"
)


def next_wanted(text: str, places: Collection[str]) -> tuple[str, str | None] | None:
    """"Next episode", or "play the next one", and on which TV if it was said."""
    said, where = _where(plain(text), places)
    match = _NEXT.match(said)
    return (EPISODE if match["which"] == "episode" else ONE, where) if match else None


# --- what to say ------------------------------------------------------------

NO_SPEAKER = "I can't find a speaker or TV here that can play that. You could name a room."
WHERE = "Where should I play it? You could say, in the kitchen."
NOTHING_TO_PLAY = "I can't find anything to play on that. You could ask for it by name."
NO_RADIO = "I can't find a radio station on that."
NOT_IN_A_CHILDS_ROOM = "I don't put the radio on in a child's room. You could ask for some music."
NO_SPEAKER_FOR_IT = "That music account can't see a speaker in this room just now. It may be asleep, or have a different name there."
NO_EPISODE = "I can't see an episode on just now."
NEXT_EPISODE = "Here's the next episode."


def playing(title: str, room: str | None, *, child: bool = False) -> str:
    if child:
        return f"Here's {title}!"
    return f"Playing {title}{f' in {_the(room)}' if room else ''}."


def carrying_on(title: str, *, child: bool = False) -> str:
    return f"Here's {title}!" if child else f"Carrying on with {title}."


def cannot_find(wanted: Wanted) -> str:
    what = f"{wanted.what} by {wanted.by}" if wanted.by else wanted.what
    if wanted.kind == RADIO:
        return NO_RADIO
    if wanted.kind == SOMETHING or not what:
        return NOTHING_TO_PLAY
    return f"I can't find a playlist called {what} here." if wanted.kind == PLAYLIST else f"I can't find {what} to play here."


def did_not_play(title: str, *, child: bool = False) -> str:
    return "Oops, that didn't work. Can a grown-up help?" if child else f"I found {title}, but it wouldn't play."


def cannot_skip(tv: str, *, child: bool = False) -> str:
    if child:
        return "I can't skip that one from here. A grown-up can use the remote!"
    return f"I can't skip to the next episode on {_the(tv)} from here. You'll need its remote."


def _the(name: str | None) -> str:
    return name if not name or "'" in name or plain(name).startswith(("the ", "my ", "our ")) else f"the {name}"
