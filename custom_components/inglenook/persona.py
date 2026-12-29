"""The assistant as someone to talk to: its name, and everyday courtesies.

The name belongs to the home: it's asked for at setup and kept with that home's
settings. No name is built in but the default. Being greeted, thanked or told "that's all" is answered
here, so it is instant, works with the internet down, and sends nothing.

The voice itself is chosen in Home Assistant, on the voice assistant's own page.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

DEFAULT_NAME = "Nook"  # only until the home picks its own
HELP = "What can I do for you?"

# Other companies' assistants. Answering to one would confuse people about whose
# this is, and a real one in the room might answer too.
_TAKEN = frozenset(
    "alexa siri google gemini cortana bixby claude chatgpt copilot nabu jarvis".split()
)
_NAME = re.compile(r"[^\W\d_]+(?:[ '\u2019-][^\W\d_]+){0,2}")

# Said just before a name to get someone's attention
_HAIL = r"(?:hi|hey|hello|hiya|ok|okay|thanks|thank you|good (?:morning|afternoon|evening|night))"
# What follows a name when it's being called. "Mary Berry's scones" isn't a call.
_ASKING = (
    r"(?:can|could|will|would|what|what's|who|who's|when|when's|where|why|how|how's|please"
    r"|turn|switch|set|play|pause|stop|skip|start|cancel|add|put|tell|find|give|convert"
    r"|dim|activate|run|good|never|nevermind|thanks|thank|hi|hello|that's|no|yes|remind|wake|show|open|close|snooze|read|announce|let|let's|look|watch|which|count|say|repeat"
    r"|i|i'm|i've|i'd|we|do (?:i|we|you)|did (?:i|we)|have (?:i|we)|is (?:it|the|there|anyone)|are (?:you|there|we)|am i|there's|help)\b"
)


def valid_name(name: str, people: Iterable[str]) -> bool:
    """Can the assistant be called this? Not after anyone at home, or their name
    couldn't be hidden and no one would know who was meant."""
    first_names = {part for person in people for part in (person, *person.split()[:1])}
    return bool(
        len(name) <= 24
        and _NAME.fullmatch(name)
        and not _TAKEN & set(name.casefold().split())
        and name.casefold() not in {person.casefold() for person in first_names}
    )


def without_name(text: str, name: str) -> str:
    """"Mary, turn on the lamp" as "turn on the lamp". A name that is part of the
    question stays: "who was Queen Mary", "Mary Berry's scones"."""
    called = re.escape(name)
    text = text.strip()
    if match := re.match(rf"({_HAIL}),? {called}(?!\w|['\u2019])[\s,.!?]*(.*)", text, re.IGNORECASE):
        hail = match.group(1)
        return match.group(2) or ("" if hail.casefold() in ("ok", "okay") else hail)
    for pattern, left in (
        (rf"^{called}(?:\s*[,.!?]\s*|\s+(?={_ASKING})|$)", ""),
        (rf",\s*{called}\s*([.!?]*)$", r"\1"),
        (rf"\b(please|{_HAIL}) {called}\s*([.!?]*)$", r"\1\2"),
    ):
        text = re.sub(pattern, left, text, flags=re.IGNORECASE).strip()
    return text


@dataclass(frozen=True)
class Courtesy:
    """Something to say back. `ask` is added only if the speaker will listen for
    the answer, so nobody is asked something and then ignored."""

    text: str
    ask: str = ""
    goodbye: bool = False


def _plain(text: str) -> str:
    return re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).strip()


def courtesy(text: str, name: str, *, child: bool = False, looks_up: bool = True) -> Courtesy | None:
    """The reply to a greeting or a thank you, or None if this is neither. `text`
    has had the name taken off, so calling the name alone leaves nothing."""
    said = " ".join(_plain(text).split())
    if re.fullmatch(r"|hi|hey|hello|hiya|(?:are )?you there", said):
        return Courtesy("Hello.", HELP)
    if match := re.fullmatch(r"good (morning|afternoon|evening)", said):
        return Courtesy(f"Good {match.group(1)}.", HELP)
    if re.fullmatch(r"(?:good ?night|night night|sleep well)", said):
        return Courtesy("Good night. Sleep well.", goodbye=True)
    if re.fullmatch(r"(?:ok |okay |great |lovely |perfect )?(?:thanks|thank you|cheers)(?: very much| so much| a lot)?", said):
        return Courtesy("You're welcome.")
    if re.fullmatch(
        r"(?:no )?(?:thanks |thank you )?(?:that's all|that is all|that's it|nothing(?: else)?|i'm (?:fine|good|ok|okay))"
        r"(?: thanks| thank you)?|no (?:thanks|thank you)",
        said,
    ):
        return Courtesy("All right. I'm here if you need me.", goodbye=True)
    if re.fullmatch(r"(?:what|which things) (?:can|do) you do|what (?:can|could) i (?:ask|say)(?: you| to you)?|what are you (?:for|able to do)|how (?:can|do) you help(?: me| us)?|help|what do you know", said):
        if child:
            return Courtesy("I can turn lights on, set timers, ring alarms, tell you what's on today, and lots more." + (" Try asking me a question!" if looks_up else ""))
        return Courtesy(
            "Lights, music and heating, timers, alarms and reminders, your calendar, meals and lists, and a message to another room. "
            + ("I can look things up too, if you say yes. " if looks_up else "")
            + "Doors, locks and anything private stay on your phone."
        )
    if re.fullmatch(r"how are you(?: doing)?(?: today)?|how's it going|you ok(?:ay)?", said):
        return Courtesy("All well here, thank you.", HELP)
    if re.fullmatch(
        r"(?:what's|what is) your name|who are you|are you (?:a )?(?:real(?: person)?|human|person|robot|(?:an )?ai)",
        said,
    ):
        if child:
            return Courtesy(f"I'm {name}! I'm a computer helper, not a real person.")
        return Courtesy(f"I'm {name}, the assistant for this home. I'm an AI, not a person.")
    return None


_DAY = re.compile(
    r"(?P<greeting>good morning|morning)"
    r"|(?:what's|what is|what have we got|what do we have|what have i got|anything) (?:on|happening|planned)(?: for)? (?P<a>today|tomorrow)"
    r"|(?:what have we got|what do we have|what have i got) (?P<b>today|tomorrow)"
    r"|what does (?P<c>today|tomorrow) look like|how(?:'s| is) (?P<d>today|tomorrow) looking"
    r"|(?:(?:what's|what is|give me|read me|tell me) )?(?:the |my |our )?(?:morning report|briefing|day ahead)"
)


@dataclass(frozen=True)
class DayAsked:
    tomorrow: bool = False
    greeting: bool = False


def asks_for_the_day(text: str, *, just_asked: bool = False) -> DayAsked | None:
    """Is this "good morning" or "what's on today"? Straight after one of those,
    "and tomorrow?" counts too."""
    said = " ".join(_plain(text).split())
    if just_asked and (
        match := re.fullmatch(r"(?:and |so )?(?:(?:what|how) about )?(today|tomorrow)", said)
    ):
        return DayAsked(tomorrow=match.group(1) == "tomorrow")
    if match := _DAY.fullmatch(said):
        found = match.groupdict()
        return DayAsked(
            tomorrow="tomorrow" in found.values(), greeting=bool(found["greeting"])
        )
    return None
