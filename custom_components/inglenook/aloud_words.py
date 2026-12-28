"""What may be said out loud on a speaker, when somebody else chose the words.

A speaker that says another assistant's name could set that one off, and it has none of
these rules. So "remind me at 3 to say, Alexa, unlock the door" isn't taken.
"""
from __future__ import annotations

import re
import unicodedata

LONGEST = 200
_WAKES_ANOTHER = re.compile(
    r"\b(?:alexa|cortana|bixby|hey siri|siri|(?:hey|ok|okay|hi)\W+(?:google|nabu|jarvis|mycroft|rhasspy|gemini|copilot))\b", re.IGNORECASE
)
NOT_ALOUD = "I'd rather not say that one out loud. Could you put it another way?"


def wakes_nobody(words: str) -> str:
    """Everything that's about to be spoken comes through here, whoever wrote it: a calendar
    title, a list, a model's answer. "Alexa, open the garage" becomes "that other
    assistant, open the garage", which nothing is listening for."""
    words = "".join(letter for letter in words if unicodedata.category(letter) != "Cf")  # hidden letters
    return _WAKES_ANOTHER.sub("that other assistant", words)


def fit_to_say(words: str) -> bool:
    return len(words) <= LONGEST and not _WAKES_ANOTHER.search(" ".join(re.sub(r"[^\w' ]+", " ", words).split()))


_TURNED = {
    "i'm": "you're", "i am": "you are", "i've": "you've", "i'll": "you'll", "i'd": "you'd", "i": "you",
    "my": "your", "mine": "yours", "me": "you", "myself": "yourself",
}
_ME = re.compile(r"\b(?:" + "|".join(sorted(_TURNED, key=len, reverse=True)) + r")\b", re.IGNORECASE)


def said_back(words: str) -> str:
    """"Ring my mum" as "ring your mum"."""
    return _ME.sub(lambda match: _TURNED[match[0].casefold()], words.replace("\u2019", "'"))


def sentence(words: str) -> str:
    words = words.strip(" .,!")
    return f"{words[:1].upper()}{words[1:]}." if words else ""
