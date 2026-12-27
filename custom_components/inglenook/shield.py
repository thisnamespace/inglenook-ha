"""Swaps private words for aliases before a question leaves the house.

"What should Sam cook" is sent as "What should Person A cook", and the answer is
swapped back before it is spoken. Always hidden: the people Home Assistant knows,
and words the owner has typed in, such as a surname or a street.

A place is hidden only when it is tied to someone. "Weather in Brighton" goes as it
is, even from a home with a zone called Brighton, or it couldn't be answered. "What
can Sam do in Brighton" and "we live in Brighton" hide it.

Full postcodes, phone numbers and email addresses are always hidden.

Make a new one for each question, or for each talk when follow-up questions are on,
so that aliases link nothing else.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

# Names that are also everyday words. These are hidden only when it's clear they
# are a name: a capital in mid-sentence, or an apostrophe. Otherwise "will it
# rain" would be sent as nonsense.
_ALSO_WORDS = frozenset(
    "art bill dawn daisy drew faith frank grace grant harry holly hope iris ivy jack "
    "jade jasmine joy june lily mark may miles olive penny pearl poppy ray rob robin "
    "rose rosemary ruby sky sue summer violet will".split()
)

# Zone names too ordinary to give anything away, and too common to swap: a zone
# called Work would spoil "how do magnets work".
_ORDINARY_PLACES = frozenset(
    "home house work school college university nursery office gym pool park shop "
    "shops supermarket church station garage garden village town city".split()
)

_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"  # email
    r"|(?<![\w+])\+?\d(?: ?\d){9,}(?!\w)"  # ten digits or more: a phone number
)
# UK. The last two letters are never C, I, K, M, O or V, which spares "b12 5mg".
_POSTCODE = re.compile(
    r"\b[a-z]{1,2}\d[a-z\d]? ?\d[abd-hjlnp-uw-z]{2}\b", re.IGNORECASE
)
# "We live in Brighton", but not "live music in Brighton"
_LIVES = re.compile(
    r"\b(?:i|we|he|she|they) (?:live|lived|used to live)\b"
    r"|\b(?:lives|living) (?:in|near|at|on|by)\b",
    re.IGNORECASE,
)
_ALIAS = re.compile(r"\b(?:Person|Place|Contact) [A-Z]+\b")
_PERSON = re.compile(r"\bPerson [A-Z]+\b")


Matcher = tuple[re.Pattern[str] | None, dict[str, str]]


def _matcher(names: Iterable[tuple[str, str]]) -> Matcher:
    """A pattern for these (kind, name) pairs, and the kind of each name."""
    kinds: dict[str, str] = {}
    for kind, name in names:
        name = " ".join(name.split()).casefold()
        if len(name) > 1:
            kinds[name] = kind
    # Longest first, so "Ella Brook" goes before "Ella"
    longest_first = "|".join(map(re.escape, sorted(kinds, key=len, reverse=True)))
    pattern = re.compile(rf"(?<!\w)(?:{longest_first})(?!\w)", re.IGNORECASE)
    return (pattern if kinds else None), kinds


class Shield:
    """Hides private words in a question, and puts them back in the answer."""

    def __init__(
        self, people: Iterable[str], places: Iterable[str], words: Iterable[str]
    ) -> None:
        self._aliases: dict[str, str] = {}
        self._said: dict[str, str] = {}
        self.know(people, places, words)

    def know(
        self, people: Iterable[str], places: Iterable[str], words: Iterable[str]
    ) -> None:
        """What to hide from now on. Aliases already given out stay the same."""
        self._private = _matcher(
            [("Place", word) for word in words]
            + [("Person", part) for name in people for part in (name, *name.split()[:1])]
        )
        self._places = _matcher(
            ("Place", name)
            for name in places
            if name.strip().casefold() not in _ORDINARY_PLACES
        )

    def hide(self, text: str) -> str:
        """The question, safe to send."""
        text = _CONTACT.sub(lambda m: self._alias("Contact", m.group()), text)
        text = _POSTCODE.sub(lambda m: self._alias("Place", m.group()), text)
        text = self._hide_known(self._private, text)
        if _about_someone(text):
            text = self._hide_known(self._places, text)
        return text

    def ties_someone_to_a_place(self, hidden: Iterable[str]) -> bool:
        """Would sending these together say where someone is? Each has been
        through hide(), which only looks at one text at a time."""
        hidden = list(hidden)
        pattern, _ = self._places
        return any(map(_about_someone, hidden)) and any(
            pattern.search(text) for text in hidden if pattern
        )

    def reveal(self, text: str) -> str:
        """The answer, with the real words back in it."""
        return _ALIAS.sub(lambda m: self._said.get(m.group(), m.group()), text)

    def _hide_known(self, known: Matcher, text: str) -> str:
        pattern, kinds = known

        def swap(match: re.Match[str]) -> str:
            said = match.group()
            name = said.casefold()
            if name in _ALSO_WORDS:
                mid_sentence_capital = said[0].isupper() and match.start() > 0
                possessive = re.match(r"['\u2019]s\b", text[match.end() :])
                if not (mid_sentence_capital or possessive):
                    return said
            return self._alias(kinds[name], said)

        return pattern.sub(swap, text) if pattern else text

    def _alias(self, kind: str, said: str) -> str:
        key = said.casefold()
        if key not in self._aliases:
            taken = sum(alias.startswith(kind) for alias in self._aliases.values())
            alias = f"{kind} {_letters(taken)}"
            self._aliases[key], self._said[alias] = alias, said
        return self._aliases[key]


def _about_someone(hidden: str) -> bool:
    return bool(_PERSON.search(hidden) or _LIVES.search(hidden))


def _letters(number: int) -> str:
    """0 is A, 25 is Z, 26 is AA."""
    letters = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters
