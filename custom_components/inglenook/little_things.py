"""Small things nobody should have to send away to find out: the date, a sum, a coin."""
from __future__ import annotations

import re
from datetime import date
from random import choice, randint

from .convert import _number, _NUMBER
from .day import _ordinal
from .family import days_in, plain

_DATE = re.compile(
    r"what(?:'s| is)? (?:the )?(?:day|date)(?: is it| is today| today)*|what(?:'s| is) today(?:'s date)?|what day of the week is it(?: today)?"
)
_DATE_THEN = re.compile(r"what(?:'s| is)? (?:the )?(?:day of the week|day|date)(?: is it| is| was it)? (?P<day>.+)")
_OF = re.compile(rf"(?:what's|what is|work out|calculate)? ?(?P<a>{_NUMBER}) ?(?:percent|per cent|%) of (?P<b>{_NUMBER})")
_SUM = re.compile(
    rf"(?:(?:what's|what is|work out|calculate|how much is) )?(?P<a>{_NUMBER}) (?P<do>plus|add|and|minus|take away|times|multiplied by|x|divided by|\+|-|\*|/) (?P<b>{_NUMBER})"
)
_SURE_SUM = re.compile(r"^(?:what's|what is|work out|calculate|how much is) ")


def little_thing(text: str, today: date) -> str | None:
    """The answer, or None if it isn't one of these."""
    said = plain(text)
    if _DATE.fullmatch(said):
        return f"It's {today:%A} the {_ordinal(today.day)} of {today:%B}."
    if (match := _DATE_THEN.fullmatch(said)) and (then := days_in(match["day"], today)) and then.one:
        return f"It's {then.first:%A} the {_ordinal(then.first.day)} of {then.first:%B}."
    if re.fullmatch(r"(?:flip|toss)(?: me)? a coin|heads or tails", said):
        return f"It's {choice(('heads', 'tails'))}."
    if re.fullmatch(r"(?:roll|throw)(?: me)? (?:a|the) (?:dice|die)", said):
        return f"It's a {randint(1, 6)}."
    sums = " ".join(re.sub(r"[^\w'%+*/. -]+", " ", text.casefold().replace("\u2019", "'").replace("whats ", "what's ")).split()).strip(" .")
    if match := _OF.fullmatch(sums):
        a, b = _number(match["a"]), _number(match["b"])
        return None if None in (a, b) else f"That's {_say(a * b / 100)}."
    if (match := _SUM.fullmatch(sums)) and _SURE_SUM.match(sums):
        a, b, do = _number(match["a"]), _number(match["b"]), match["do"]
        if None in (a, b):
            return None
        if do in ("divided by", "/"):
            return "You can't divide by nothing." if b == 0 else f"That's {_say(a / b)}."
        if do in ("times", "multiplied by", "x", "*"):
            return f"That's {_say(a * b)}."
        return f"That's {_say(a - b if do in ('minus', 'take away', '-') else a + b)}."
    return None


_AGAIN = re.compile(
    r"(?:(?:sorry|pardon|what|can you|could you|please) )*(?:say|repeat) (?:that|it|the last bit)(?: one more time| again| once more)*(?: please)?"
    r"|(?:sorry )?what (?:did you say|was that)(?: again)?|(?:i beg your )?pardon|(?:sorry )?i (?:didn't|did not) (?:hear|catch|get) (?:that|you)|come again"
)


def say_again(text: str) -> bool:
    """"Pardon?" gets the same words again. Nothing is done twice, and nothing is sent."""
    return bool(_AGAIN.fullmatch(plain(text)))


def _say(value: float) -> str:
    """Two decimal places at most, and it says when it has rounded."""
    near = round(value, 2)
    if abs(near) >= 1e15:  # more digits than were worked out
        return f"about {near:.3g}".replace("e+", " times ten to the ")
    return f"{'' if abs(near - value) < 1e-9 else 'about '}{near:,.2f}".rstrip("0").rstrip(".") if near % 1 else f"{'' if abs(near - value) < 1e-9 else 'about '}{int(near):,}"
