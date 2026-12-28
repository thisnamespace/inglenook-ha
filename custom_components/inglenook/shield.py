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
import unicodedata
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

# The ones that are also what people ask about. "Does summer start in June" isn't about Summer
_ALSO_THINGS = frozenset(
    "art dawn hope holly iris ivy jade jasmine joy june lily may miles olive pearl poppy rose rosemary ruby sky summer violet".split()
)
# Surnames that are ordinary words, which are hidden only with a capital in mid-sentence
_ALSO_SURNAMES = frozenset(
    "baker banks black bell bird bishop brown bush butcher carpenter carter cook cooper cross day dean draper farmer field fields fisher fox french frost"
    " gardener gold green grey hall hill hunt hunter ice iron king knight lake lane long love marsh mason miller moon noble page painter park parks pope porter"
    " potter price rice rivers shepherd short singer snow stone street summers sweet swan taylor turner walker wall ward waters weaver west white winter wolf wood woods wright young".split()
)
_AFTER_A_NAME = re.compile(
    r"\s+(?:has|had|wants|needs|likes|loves|hates|says|said|keeps|hasn't|isn't|wasn't|doesn't|got|can't"
    r"|(?:is|was)(?! (?:a|an|the|it|there|that|this|good|in season|\w+er than)\b))\b"
)
_BEFORE_A_NAME = re.compile(r"\b(?:should|would|could|does|did|might|can)\s+$")
_BEFORE_A_THING = re.compile(
    r"(?:^|\b(?:a|an|the|some|any|of|in|by|per|next|last|this|every|fresh|red|pink|white|yellow|wild|dried|chopped|more|with|nautical|how many|when|what|who|where)\s+)$"
)
_SPEAKS_OF_SOMEBODY = re.compile(r"\b(?:he|she|his|him|her|hers|birthday|years? old|months? old)\b")

_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"  # email, and one said aloud
    r"|(?<!\blook )(?<!\bgood )\b(?!(?:look|is|go|out|up|are|was|looking|shop|buy|video|page|article) at )\w+(?: dot \w+)* at \w+(?: \w+)? dot \w+(?: dot \w+)*\b",
    re.IGNORECASE,
)
_NUMBERS = re.compile(r"(?<![\w.])\+?\(?\d(?:[\s().\-\u2010-\u2015]*\d){6,14}(?!\w)")
_DIGIT = r"(?:oh|zero|nought|one|two|three|four|five|six|seven|eight|nine)"
_SPOKEN_NUMBER = re.compile(rf"\b(?:(?:double|triple) )?{_DIGIT}(?:[ ,]+(?:(?:double|triple) )?{_DIGIT}){{6,}}\b", re.IGNORECASE)


def _is_a_phone_number(found: str) -> bool:
    """Not "0.3333333", "10 000 000" or "1969 1972"."""
    digits = re.sub(r"\D", "", found)
    if re.fullmatch(r"\d+\.\d+", found):
        return False
    return found[0] in "+(0" or len(digits) >= 10 or bool(re.fullmatch(r"\d{3}[\s.\-]\d{4}", found))


# UK. The last two letters are never C, I, K, M, O or V, which spares "b12 5mg", and it has
# to start with a real area, which spares "ps5 2nd hand". ZZ99 is the official made-up one.
_POSTCODE = re.compile(
    r"\b(?:a[bl]|b[abdhlnrst]?|c[abfhmortvw]|d[adeghlnty]|e[chnx]?|f[ky]|g[luy]?|h[adgprsux]|i[gmpv]|je|k[atwy]|l[adelnsu]?|m[ekl]?|n[egnprw]?|o[lx]"
    r"|p[aehlor]|r[ghm]|s[aegklmnoprstwy]?|t[adfnqrsw]|ub|w[acdfnrsv]?|yo|z[ez])\d[a-z\d]? ?\d[abd-hjlnp-uw-z]{2}\b"
    r"|\b[a-ceghj-nprstvxy]\d[a-ceghj-nprstv-z] ?\d[a-ceghj-nprstv-z]\d\b"  # Canada
    r"|\b[ac-fhknprtv-y]\d[\dw] ?(?=[\da-z]{0,3}[a-z])[\dac-fhknprtv-y]{4}\b",  # Ireland
    re.IGNORECASE,
)
_ZIP = re.compile(r"(?<=zip )\d{5}(?:-\d{4})?\b|(?<=zip code )(?:is )?\d{5}(?:-\d{4})?\b", re.IGNORECASE)
_RELATIVE = re.compile(r"\b(?:[Gg]randma|[Gg]randpa|[Gg]randad|[Gg]ran|[Nn]an|[Nn]anny|[Nn]ana|[Aa]untie|[Aa]unty|[Aa]unt|[Uu]ncle) (?!(?:Ben|Bessie|Sam|Buck|Fester|Vernon)\b)(?P<name>[A-Z][\w-]+)")
# "We live in Brighton", but not "live music in Brighton"
_LIVES = re.compile(
    r"\b(?:i|we|he|she|they) (?:live|lived|used to live)\b"
    r"|\b(?:lives|living) (?:in|near|at|on|by)\b"
    r"|\b(?:my|our) (?:\w+ )?(?:house|home|flat|street|road|school|nursery|son|daughter|kids?|children|boys?|girls?|mum|dad|parents|wife|husband|partner|brother|sister|family)\b"
    r"|\bfor the (?:kids|children)\b",
    re.IGNORECASE,
)
_ALIAS = re.compile(r"\b(?:Person|Place|Contact) [A-Z]+\b")
_PERSON = re.compile(r"\bPerson [A-Z]+\b")


Matcher = tuple[re.Pattern[str] | None, dict[str, str]]


def _folded(text: str) -> tuple[str, list[int]]:
    """In small letters with no accents, so "Zo\u00eb" and "Zoe" are one name, and where each
    letter came from."""
    letters, came_from = [], []
    for at, letter in enumerate(text):
        for plain in unicodedata.normalize("NFKD", letter.casefold()):
            if not unicodedata.combining(plain) and unicodedata.category(plain) != "Cf":
                letters.append("'" if plain == "\u2019" else plain)
                came_from.append(at)
    return "".join(letters), [*came_from, len(text)]


def _tidy_name(name: str) -> str:
    return " ".join(re.sub(r"[-\u2010-\u2015]", " ", _folded(name)[0]).split())


def _matcher(names: Iterable[tuple[str, str]]) -> Matcher:
    """A pattern for these (kind, name) pairs, and the kind of each name."""
    kinds: dict[str, str] = {}
    for kind, name in names:
        if len(tidy := _tidy_name(name)) > 1:
            kinds.setdefault(tidy, kind)
    # Longest first, so "Ella Brook" goes before "Ella". Heard aloud, "Jean-Luc" may have a
    # space, a hyphen or neither, and "Sam's" no apostrophe
    longest_first = "|".join(
        r"[\s\-\u2010-\u2015]*".join(map(re.escape, name.split())) for name in sorted(kinds, key=len, reverse=True)
    )
    pattern = re.compile(rf"(?<!\w)(?P<name>{longest_first})(?P<s>(?:'?s)?)(?![^\W\d])")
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
            + [("Person", name.split()[-1]) for name in people if len(name.split()) > 1]
        )
        self._places = _matcher(
            ("Place", name)
            for name in places
            if name.strip().casefold() not in _ORDINARY_PLACES
        )

    def hide(self, text: str) -> str:
        """The question, safe to send."""
        text = unicodedata.normalize("NFC", text)
        text = _CONTACT.sub(lambda m: self._alias("Contact", m.group()), text)
        text = _NUMBERS.sub(lambda m: self._alias("Contact", m.group()) if _is_a_phone_number(m.group()) else m.group(), text)
        text = _SPOKEN_NUMBER.sub(lambda m: self._alias("Contact", m.group()), text)
        for places in (_POSTCODE, _ZIP):
            text = places.sub(lambda m: self._alias("Place", m.group()), text)
        text = _RELATIVE.sub(lambda m: m.group().removesuffix(m["name"]) + self._alias("Person", m["name"]), text)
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
            pattern.search(_folded(text)[0]) for text in hidden if pattern
        )

    def reveal(self, text: str) -> str:
        """The answer, with the real words back in it."""
        return _ALIAS.sub(lambda m: self._said.get(m.group(), m.group()), text)

    def _hide_known(self, known: Matcher, text: str) -> str:
        pattern, kinds = known
        if pattern is None:
            return text
        plain, came_from = _folded(text)
        done, sent = 0, []
        for match in pattern.finditer(plain):
            start, end = came_from[match.start("name")], came_from[match.end("name")]
            name = _tidy_name(match["name"])
            kind = kinds.get(name) or next(kinds[each] for each in kinds if each.replace(" ", "") == name.replace(" ", ""))
            said, owns = text[start:end], bool(match["s"])
            also_a_word = name in _ALSO_WORDS or kind == "Person" and name in _ALSO_SURNAMES
            if also_a_word and not _is_the_name(name, said, match, plain):
                continue
            sent += [text[done:start], self._alias(kind, said)]
            done = end
            if owns and match["s"] == "s":  # "Sams birthday"
                sent.append("'")
        return "".join([*sent, text[done:]])

    def _alias(self, kind: str, said: str) -> str:
        key = _tidy_name(said) or said
        if key not in self._aliases:
            taken = sum(alias.startswith(kind) for alias in self._aliases.values())
            alias = f"{kind} {_letters(taken)}"
            self._aliases[key], self._said[alias] = alias, said
        return self._aliases[key]


def _is_the_name(name: str, said: str, match: re.Match[str], plain: str) -> bool:
    """Will, Rose and Mark are also words. Is this the person? A miss sends a first name,
    and a mistake the other way spoils "will it rain", so it goes by what's around it."""
    before, after = plain[: match.start()], plain[match.end() :]
    if match["s"] == "'s" or said[0].isupper() and before.strip():
        return True
    if match["s"] or name in _ALSO_SURNAMES:
        return bool(re.search(r"\b(?:mr|mrs|miss|ms|dr) $", before))
    if _BEFORE_A_THING.search(before) and before.strip():
        return False
    if _AFTER_A_NAME.match(after):
        return True
    if name not in _ALSO_THINGS and _BEFORE_A_NAME.search(before):
        return True
    return name not in ("will", "may") and bool(before.strip()) and bool(_SPEAKS_OF_SOMEBODY.search(plain))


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
