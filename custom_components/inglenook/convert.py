"""Works out "6 ounces in grams" at home: no model, no network, nothing sent.

It answers only when the whole sentence is a conversion it is sure of. Anything
else gives None and carries on as a general question. Cups are left out because a
cup isn't one size, and so is weight to volume, which depends on what's in it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Unit:
    kind: str
    size: float  # in the kind's base unit
    one: str
    many: str
    metric: str = ""  # what "in metric" means for this unit
    imperial: str = ""


_UNITS: dict[str, Unit] = {
    # Weight, in grams
    "mg": Unit("weight", 0.001, "milligram", "milligrams", imperial="oz"),
    "g": Unit("weight", 1, "gram", "grams", imperial="oz"),
    "kg": Unit("weight", 1000, "kilogram", "kilograms", imperial="lb"),
    "oz": Unit("weight", 28.349523125, "ounce", "ounces", metric="g"),
    "lb": Unit("weight", 453.59237, "pound", "pounds", metric="kg"),
    "st": Unit("weight", 6350.29318, "stone", "stone", metric="kg"),
    # Length, in metres
    "mm": Unit("length", 0.001, "millimetre", "millimetres", imperial="in"),
    "cm": Unit("length", 0.01, "centimetre", "centimetres", imperial="in"),
    "m": Unit("length", 1, "metre", "metres", imperial="ft"),
    "km": Unit("length", 1000, "kilometre", "kilometres", imperial="mi"),
    "in": Unit("length", 0.0254, "inch", "inches", metric="cm"),
    "ft": Unit("length", 0.3048, "foot", "feet", metric="m"),
    "yd": Unit("length", 0.9144, "yard", "yards", metric="m"),
    "mi": Unit("length", 1609.344, "mile", "miles", metric="km"),
    # Volume, in millilitres. Pints, gallons and fluid ounces are the UK's.
    "ml": Unit("volume", 1, "millilitre", "millilitres", imperial="floz"),
    "l": Unit("volume", 1000, "litre", "litres", imperial="pt"),
    "tsp": Unit("volume", 5, "teaspoon", "teaspoons", metric="ml"),
    "tbsp": Unit("volume", 15, "tablespoon", "tablespoons", metric="ml"),
    "floz": Unit("volume", 28.4130625, "fluid ounce", "fluid ounces", metric="ml"),
    "pt": Unit("volume", 568.26125, "pint", "pints", metric="ml"),
    "gal": Unit("volume", 4546.09, "gallon", "gallons", metric="l"),
    # Temperature is worked out separately
    "c": Unit("heat", 0, "degree Celsius", "degrees Celsius", imperial="f"),
    "f": Unit("heat", 0, "degree Fahrenheit", "degrees Fahrenheit", metric="c"),
}
_DIFFERS_ABROAD = {"floz", "pt", "gal"}

_WORDS: dict[str, str] = {
    "milligram": "mg", "gram": "g", "gramme": "g", "kilogram": "kg", "kilo": "kg",
    "ounce": "oz", "pound": "lb", "stone": "st",
    "millimetre": "mm", "millimeter": "mm", "centimetre": "cm", "centimeter": "cm",
    "metre": "m", "meter": "m", "kilometre": "km", "kilometer": "km",
    "inch": "in", "foot": "ft", "yard": "yd", "mile": "mi",
    "millilitre": "ml", "milliliter": "ml", "litre": "l", "liter": "l",
    "teaspoon": "tsp", "tablespoon": "tbsp", "fluid ounce": "floz",
    "pint": "pt", "gallon": "gal",
    "celsius": "c", "centigrade": "c", "fahrenheit": "f",
}  # fmt: skip
_NAMES: dict[str, str] = (
    {name: key for name, key in _WORDS.items()}
    | {f"{name}s": key for name, key in _WORDS.items()}
    | {"feet": "ft", "inches": "in", "fl oz": "floz", "lbs": "lb", "kgs": "kg"}
    | {key: key for key in _UNITS if key not in ("floz", "in")}
)

_SMALL = {
    word: number
    for number, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_TENS = {
    word: 10 * number
    for number, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2
    )
}

_ANY_UNIT = "|".join(sorted(map(re.escape, _NAMES), key=len, reverse=True))
_ANY_WORD = "|".join([*_SMALL, *_TENS])
_FRACTION = r"(?:a |one )?(?:half|quarter)(?: of)?(?: an?)?"
_NUMBER = (
    rf"(?:minus )?(?:\d+/\d+(?: of)?(?: an?)?|\d+(?:\.\d+)?|{_FRACTION}|an?"
    rf"|(?:(?:{_ANY_WORD}|a|hundred)(?: and)? ?)+)(?: and (?:a )?(?:half|quarter))?"
)
_AMOUNT = (
    rf"(?P<number>{_NUMBER}) ?(?:degrees? )?(?P<unit>{_ANY_UNIT})"
    rf"(?:(?: and)? (?P<extra>\d+|{'|'.join(_SMALL)})(?: (?P<small>inch|inches|in|pounds?|lbs?))?)?"
)
_POLITE = r"(?:please |can you |could you |tell me |do you know )*"
_FORMS = (
    re.compile(
        rf"{_POLITE}(?:convert |change |turn |what is |what's |whats |how much is )?"
        rf"{_AMOUNT} (?:in|to|into|as) (?:degrees? )?(?P<target>{_ANY_UNIT}|metric|imperial)"
    ),
    re.compile(
        rf"{_POLITE}(?:how many|what is|what's) (?P<target>{_ANY_UNIT})"
        rf"(?: are| is)?(?: there)?(?: in)? {_AMOUNT}"
    ),
)


def convert(text: str, *, uk: bool = True) -> str | None:
    """The answer to a conversion, or None if this isn't one."""
    text = _tidy(text)
    match = next((m for form in _FORMS if (m := form.fullmatch(text))), None)
    if match is None:
        return None
    number = _number(match["number"])
    source = _NAMES[match["unit"]]
    target = match["target"]
    target = getattr(_UNITS[source], target) if target in ("metric", "imperial") else _NAMES[target]
    if number is None or not target or source == target:
        return None
    if not uk and _DIFFERS_ABROAD & {source, target}:
        return None
    have, want = _UNITS[source], _UNITS[target]
    if have.kind != want.kind:
        return None

    said = _say(number, have)
    if match["extra"]:
        small = {"ft": "in", "st": "lb"}.get(source)
        extra = _number(match["extra"])
        if small is None or extra is None or match["small"] and _NAMES.get(match["small"], "in") != small:
            return None  # "10 stone 7 inches"
        said += f" {_say(extra, _UNITS[small])}"
        number += extra * _UNITS[small].size / have.size

    if have.kind == "heat":
        value = (number - 32) * 5 / 9 if source == "f" else number * 9 / 5 + 32
    else:
        value = number * have.size / want.size
    answer, exact = _answer(value, target)
    return f"{said} is {'' if exact else 'about '}{answer}"


def _tidy(text: str) -> str:
    text = text.casefold().replace("\u2019", "'").replace("°", " ").replace(",", "")
    text = re.sub(r"(?<!\d)-(?=\d)", "minus ", text)
    text = re.sub(r"(\d)([a-z])", r"\1 \2", text).replace("-", " ")
    return " ".join(re.sub(r"[?!]|\.(?!\d)", " ", text).split())


def _number(text: str) -> float | None:
    """ "six", "26.2", "half a", "two and a half" or "one hundred and fifty"."""
    text = text.strip()
    if text.startswith("minus "):
        rest = _number(text[6:])
        return None if rest is None else -rest
    if fraction := re.match(r"(\d+)/(\d+)", text):
        top, bottom = int(fraction[1]), int(fraction[2])
        return top / bottom if bottom else None
    total = 0.0
    if part := re.search(r"(?:^| and )(?:a |one )?(half|quarter)\b.*$", text):
        total = 0.5 if part[1] == "half" else 0.25
        text = text[: part.start()].strip()
        if not text:
            return total
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return total + float(text)
    count = _counted(text.split())
    return None if count is None else total + count


def _counted(words: list[str]) -> int | None:
    """"One hundred and twenty six". "One two" and "nineteen ninety" aren't one number,
    and adding them up would be worse than not knowing."""
    if words in (["a"], ["an"]):
        return 1
    if "hundred" in words:
        at = words.index("hundred")
        before, after = words[:at], [word for word in words[at + 1:] if word != "and"]
        hundreds = 1 if before in ([], ["a"]) else _counted(before)
        rest = _counted(after) if after else 0
        return None if None in (hundreds, rest) or hundreds > 9 or rest > 99 else hundreds * 100 + rest
    if len(words) == 1:
        return {**_SMALL, **_TENS}.get(words[0])
    if len(words) == 2 and words[0] in _TENS and 1 <= _SMALL.get(words[1], 0) <= 9:
        return _TENS[words[0]] + _SMALL[words[1]]
    return None


def _say(number: float, unit: Unit) -> str:
    sign = "minus " if number < 0 else ""
    return f"{sign}{abs(number):,.10g} {unit.one if abs(number) == 1 else unit.many}"


def _answer(value: float, target: str) -> tuple[str, bool]:
    """The value as you'd say it, and whether it is exact."""
    split = {"ft": ("in", 12), "st": ("lb", 14)}.get(target)
    if split and 1 <= value < 100 and value != int(value):
        small, per = split
        total = round(value * per)
        big, rest = divmod(total, per)
        said = _say(big, _UNITS[target])
        if rest:
            said += f" {_say(rest, _UNITS[small])}"
        return said, abs(total - value * per) < 1e-6
    places = 0 if abs(value) >= 100 else 1 if abs(value) >= 10 else 2
    if 0 < abs(value) < 0.1:
        places = 4
    rounded = round(value, places)
    if not rounded and value:
        return f"less than {_say(0.0001, _UNITS[target])}", False
    return _say(rounded, _UNITS[target]), abs(rounded - value) < 1e-6
