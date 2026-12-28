"""Alarms and reminders: what was asked for, and what to say. Pure code, and all at home.

Every reply says the time back in full, so a mis-heard one is caught while someone is
still standing there.

"Set the alarm" with no time isn't taken as one of these. In most homes that's the
burglar alarm, which a room never gets.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from .aloud_words import said_back, sentence
from .clock_words import Said, at_the_end, at_the_start, clock, settle, spoken, spoken_repeat, the_whole, tidy

ALARM, REMINDER = "alarm", "reminder"
SET, CANCEL, LIST, STOP, SNOOZE = "set", "cancel", "list", "stop", "snooze"
SNOOZE_MINUTES = 9

ALARMS_OFF = "I can't set alarms or reminders here yet. They can be switched on in Inglenook's settings"
WHAT_TIME = "What time?"
A_CLOCK_TIME = "I need a time on the clock, like 6 o'clock. When would you like it?"
TAKEN_BACK = "All right, I've taken that back."
GONE = "That time has already gone. When would you like it?"
TOO_MANY = "That's as many as I can keep. Cancel one first, and then I can set it."
NO_SPEAKER = "I can only do that from a speaker, because it has to know where to ring."
CANNOT_RING = "This speaker can't sound an alarm, so I haven't set it."
STOPPED = "All right, it's off."
NOTHING_RINGING = "There's nothing ringing in here."
ALL_GONE = "All right, they're all cancelled."

_POLITE = r"(?:(?:please|can you|could you|will you|would you|hey|ok|okay|and|i need you to|i'd like you to) )*"
_MARKED = r"(?:an?|another|my|the|me an?|us an?|me|us)"
_ALARM = re.compile(
    rf"^{_POLITE}(?:(?:set|create|make|put|start|add|give)(?: on)?(?: {_MARKED})? (?:(?P<between>.+?) )?alarm(?: call| clock)?(?: on)?|(?P<wake>wake (?:me|us)(?: up)?|get (?:me|us) up)|i need (?:an alarm|(?P<wake2>waking(?: up)?|to (?:wake|get) up)))(?P<rest>\b.*)$"
)
_REMIND = re.compile(
    rf"^{_POLITE}(?:remind (?P<who>me|us|[\w'-]+)|(?:set|create|make|add|give)(?: me| us)?(?: an?| another| my)? reminder(?: for me| for us)?"
    rf"|(?:don't|do not) let (?:me|us) forget|i need (?:reminding|a reminder|to be reminded))(?P<rest>\b.*)$"
)
_KINDS = r"(?P<kind>alarms?|reminders?)"
_CANCEL = re.compile(
    rf"^{_POLITE}(?P<verb>cancel|delete|remove|clear|stop|forget|get rid of|turn off|switch off)(?P<all> all| every)?(?: of)?(?P<mine> my| our| the| that| this)?(?: (?P<which>.+?))? {_KINDS}(?P<rest>\b.*)$"
)
_LIST = re.compile(
    rf"^{_POLITE}(?:(?:what|which)(?:'s| are| is)?(?: my| the| our)? {_KINDS}(?: (?:do (?:i|we) have|have (?:i|we) got|are|is|did i set).*)?"
    r"|(?:what are|tell me|read(?: me)?|list|show me|check)(?: all)?(?: my| the| our)? (?P<kind2>alarms?|reminders?)"
    r"|(?:do i have|have i got|do we have|have we got|are there|is there)(?: any| an?)? (?P<kind3>alarms?|reminders?)(?: set| on)?(?: here| today| tomorrow| tonight)?"
    r"|(?:when(?:'s| is)|what time(?:'s| is))(?: my| the| our)?(?: next)? (?P<kind4>alarm|reminder)(?: set)?(?: for)?"
    r"|(?:is|did i set)(?: my| an?) (?P<kind5>alarm)(?: set| on)?(?: for .+)?"
    r"|what time (?:am i|are we) (?:getting|waking) up)$"
)
# Only while one is ringing in this room, so these can be short
_STOP = re.compile(
    rf"^{_POLITE}(?:no |yes |alright |all right |right )*(?:stop(?: it| that| ringing| now| the (?:alarm|noise|sound))?|(?:turn|switch) (?:it|that|the alarm|my alarm) off|(?:turn|switch) off(?: the alarm| my alarm| it)?"
    r"|off|enough|that's enough|quiet|be quiet|shush|shut up|cancel(?: it| that| the alarm| my alarm)?|i'm (?:up|awake|on it|doing it|getting up)|(?:it's )?done(?: it| that)?|got it|i've (?:done|got) (?:it|that)|will do"
    r"|okay|ok|thanks|thank you|cheers|never ?mind|dismiss(?: it)?|good morning|morning)(?: (?:please|thanks|thank you|now))*$"
)
_SNOOZE = re.compile(
    rf"^{_POLITE}(?:snooze(?: it| that)?(?: (?:for )?(?P<n>\d+|five|ten|fifteen|twenty)(?: more)? minutes?)?|(?:(?:give me |just )*)(?P<n2>\d+|five|ten|fifteen|twenty|a few) more minutes?|later|not (?:yet|now)|(?:remind me |wake me |ask me |tell me )?(?:again )?(?:later|in (?P<n3>\d+|five|ten|fifteen|twenty) minutes?))(?: please)?$"
)
_COUNTS = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "a few": 5}
_NOT_OURS = re.compile(r"\b(?:burglar|house|security|smoke|fire|intruder|car|garage|system|monoxide)\b")


@dataclass(frozen=True)
class Asked:
    do: str
    kind: str = ALARM
    said: Said | None = None  # the time as said, or None if there wasn't one
    waking: bool = False
    what: str = ""  # what to be reminded of, worded to say back
    who: str = ""  # "remind Pip to..."
    joined: str = "to"  # or "that", or "about"
    every: bool = False  # all of them
    minutes: int = SNOOZE_MINUTES


def asked(text: str, now: datetime) -> Asked | None:
    """What this asks for, or None if it isn't about an alarm or a reminder."""
    said = tidy(text)
    if _LIST.match(said):
        kind = next((kind for key, kind in _LIST.match(said).groupdict().items() if kind), "alarm")
        return Asked(LIST, REMINDER if kind.startswith("reminder") else ALARM)
    if (match := _CANCEL.match(said)) and not _NOT_OURS.search(said):
        return _cancelling(match, now)
    if (match := _ALARM.match(said)) and not _NOT_OURS.search(said):
        return _setting_an_alarm(match, now)
    if match := _REMIND.match(said):
        return _setting_a_reminder(match, text, now)
    return None


def _setting_an_alarm(match: re.Match, now: datetime) -> Asked | None:
    waking = bool(match["wake"] or match["wake2"])
    between, rest = (match["between"] or "").strip(), match["rest"].strip()
    if between:  # "a 7 o'clock alarm"
        when = the_whole(between, now)
        if when is None:
            return None
        if rest and (more := the_whole(rest, now)):
            _join(when, more)
        return Asked(SET, ALARM, when, waking)
    if not rest:
        # "Set the alarm" is the burglar's. "Set an alarm" and "wake me up" are ours
        return Asked(SET, ALARM, None, waking) if waking or re.search(r"\b(?:an|my|another) alarm", match.string) else None
    if when := the_whole(rest, now):
        return Asked(SET, ALARM, when, waking)
    if found := at_the_start(rest, now):
        when, left = found
        if re.match(r"(?:to|so|because|for|please|and)\b", left):
            return Asked(SET, ALARM, when, waking)
    if re.match(r"(?:at|for|in|around|about|by|on|tomorrow|tonight)\b", rest) and (waking or re.search(r"\b(?:an|my|another) alarm", match.string)):
        return Asked(SET, ALARM, None, waking)  # one of ours, at a time that wasn't understood
    return None


def _join(when: Said, more: Said) -> None:
    for key in more.seen - when.seen:
        setattr(when, key, getattr(more, key))
        when.seen.add(key)


_JOINING = re.compile(r"^(?:to|that|about|of|i need to|i have to|i've got to|we need to)\b\s*")


def _setting_a_reminder(match: re.Match, text: str, now: datetime) -> Asked | None:
    who, rest = match["who"] or "", match["rest"].strip()
    if who in ("me", "us"):
        who = ""
    if re.match(r"(?:what|when|who|where|why|how|if|whether|is|are)\b", rest):
        return None  # "remind me what's on today" is a question
    if who and not re.search(r"\b(?:to|that|about)\b", rest):
        return None  # "remind yourself", or a sentence about something else
    when, what = None, rest
    if found := at_the_start(rest, now):
        said, left = found
        if not left or _JOINING.match(left):
            when, what = said, left
    if ended := at_the_end(what, now):
        before, said = ended
        if when is None:
            when, what = said, before
        elif not said.seen & when.seen:
            _join(when, said)
            what = before
    if when is None and not _JOINING.match(what):
        return Asked(SET, REMINDER, None) if not what and not who else None
    joined = _JOINING.match(what)
    joined = joined[0].strip() if joined and joined[0].strip() in ("that", "about", "of") else "to"
    return Asked(
        SET, REMINDER, when, what=said_back(_as_typed(_JOINING.sub("", what), text)), who=_as_typed(who, text), joined=joined
    )


def _as_typed(words: str, text: str) -> str:
    """With the capitals it came with."""
    pattern = r"[\W_]+".join(map(re.escape, words.split()))
    match = pattern and re.search(rf"(?<!\w){pattern}(?!\w)", text.replace("\u2019", "'"), re.IGNORECASE)
    return " ".join(match[0].split()) if match else words


def _cancelling(match: re.Match, now: datetime) -> Asked | None:
    kind = REMINDER if match["kind"].startswith("reminder") else ALARM
    which, rest = (match["which"] or "").strip(), match["rest"].strip()
    when = next((found for part in (which, rest) if part and (found := the_whole(part, now))), None)
    what = "" if when else _JOINING.sub("", rest)
    if (which or rest) and not when and not (kind == REMINDER and (what or which)):
        return None
    mine = (match["mine"] or "").strip() in ("my", "our")
    if kind == ALARM and match["verb"].startswith(("turn", "switch", "stop", "clear")) and not (mine or when):
        return None  # "turn off the alarm" is the burglar alarm, unless one of ours is ringing
    every = bool(match["all"]) or match["kind"].endswith("s") and not when and not what and not which
    return Asked(CANCEL, kind, when, what=said_back(what or which) if not when else "", every=every)


def while_ringing(text: str) -> Asked | None:
    said = tidy(text)
    if match := _SNOOZE.match(said):
        count = match["n"] or match["n2"] or match["n3"]
        minutes = _COUNTS.get(count) or int(count) if count else SNOOZE_MINUTES
        return Asked(SNOOZE, minutes=min(max(minutes, 1), 60))
    return Asked(STOP) if _STOP.match(said) else None


# --- what to say ------------------------------------------------------------


def moment(ask: Asked, now: datetime) -> datetime | None:
    return settle(ask.said, now, waking=ask.waking, alarm=ask.kind == ALARM) if ask.said else None


def _when(at: datetime, days: tuple[int, ...], now: datetime) -> str:
    return spoken_repeat(at, days) if days else spoken(at, now)


def say_set(ask: Asked, at: datetime, now: datetime, *, child: bool = False) -> str:
    offset = ask.said.offset if ask.said else None
    when = _when(at, ask.said.days if ask.said else (), now)
    if soon := bool(offset and offset.total_seconds() < 3600):
        minutes = max(1, round(offset.total_seconds() / 60))
        when = f"in {minutes} minute{'s' * (minutes != 1)}, {when}"
    if ask.kind == ALARM:
        if child and ask.waking:
            return f"Okay! I'll wake you {when}. Sleep tight!"
        return f"{'Okay! ' * child}{'It will ring ' if soon else 'Alarm set for '}{when if soon else when.removeprefix('at ')}."
    whom = ask.who or "you"
    about = f" {ask.joined} {ask.what}" if ask.what else ""  # so a wrong split is heard at once
    return f"{'Okay! ' if child else 'All right, '}I'll remind {whom}{about}{',' * bool(about)} {when}."


def say_ringing(kind: str, what: str, who: str, at: datetime, now: datetime, *, child: bool = False) -> str:
    """What the speaker says when it's time."""
    late = now.timestamp() - at.timestamp() > 120
    if kind == ALARM:
        hello = "Good morning. " if 4 <= now.hour < 12 else ""
        if child and hello:
            hello = "Good morning, sleepyhead! "
        return f"{hello}{'This alarm was for' if late else 'It is'} {clock(at)}{_oclock(at)}."
    start = f"{who}, here's a reminder." if who else "Here's your reminder!" if child else "Here's your reminder."
    if late:
        start = f"{start} It was for {clock(at)}{_oclock(at)}."
    if who:
        what = re.sub(r"\b(?:his|her|their)\b", "your", what)
    return f"{start} {sentence(what)}".strip()


def _oclock(at: datetime) -> str:
    return "" if at.minute or at.hour in (0, 12) else " o'clock"


def on_a_screen(kind: str, what: str, who: str, at: datetime) -> str:
    """The same, to be read."""
    if kind == ALARM or not what:
        return f"{clock(at)}{_oclock(at)}".capitalize()
    return sentence(f"{who}: {what}" if who else what).rstrip(".")


def say_snoozed(minutes: int, *, child: bool = False) -> str:
    return f"{'Okay! ' if child else 'All right. '}{minutes} more minute{'s' * (minutes != 1)}."


@dataclass(frozen=True)
class Shown:
    """One that's set, as it's told back."""

    kind: str
    at: datetime
    days: tuple[int, ...] = ()
    what: str = ""
    who: str = ""


def say_list(kind: str, kept: Sequence[Shown], now: datetime, *, child: bool = False) -> str:
    kept = [each for each in kept if each.kind == kind]
    if not kept:
        return f"There {'are no reminders' if kind == REMINDER else 'is no alarm'} set in here."
    said = []
    for each in kept[:5]:
        when = _when(each.at, each.days, now)
        about = f", {'for ' + each.who + ' to ' if each.who else 'to '}{each.what}" if each.what else ""
        said.append(f"{when.removeprefix('at ')}{about}")
    start = {1: f"There's one {kind}, for"}.get(len(kept), f"There are {len(kept)} {kind}s, for")
    more = f" And {len(kept) - 5} more after that." if len(kept) > 5 else ""
    return f"{'Okay! ' * child}{start} {'; '.join(said)}.{more}"


def matching(ask: Asked, kept: Sequence[Shown], now: datetime) -> list[int]:
    """Which of these it means, by position."""
    of_kind = [n for n, each in enumerate(kept) if each.kind == ask.kind]
    if ask.every:
        return of_kind
    if ask.said:
        said = ask.said
        return [
            n for n in of_kind
            if ("hour" not in said.seen or _same_time(said, kept[n].at))
            and (said.day is None or kept[n].at.date() == said.day)
            and (not said.days or set(said.days) == set(kept[n].days))
            and (said.offset is None)
        ]
    if ask.what:
        words = _telling(ask.what)
        best = [(len(words & _telling(f"{kept[n].who} {kept[n].what}")), n) for n in of_kind]
        top = max((score for score, _ in best), default=0)
        return [n for score, n in best if score == top] if top else []
    return of_kind


def _same_time(said: Said, at: datetime) -> bool:
    if said.minute != at.minute:
        return False
    if said.exact:
        return said.hour == at.hour
    half = said.half or {"morning": "am", "afternoon": "pm", "evening": "pm"}.get(said.part or "")
    return said.hour % 12 == at.hour % 12 and (half is None or half == ("am" if at.hour < 12 else "pm"))


def _telling(words: str) -> set[str]:
    return set(re.findall(r"[\w']+", words.casefold().replace("'s ", " ").removesuffix("'s"))) - {"the", "a", "an", "to", "my", "your", "of", "for", "and", "it", "about"}


def say_cancelled(ask: Asked, gone: Shown | None, now: datetime, *, child: bool = False) -> str:
    if gone is None:
        return ALL_GONE
    when = _when(gone.at, gone.days, now)
    about = f" to {gone.what}" if gone.what else ""
    return f"{'Okay! ' if child else ''}I've cancelled the {gone.kind}{about} {when}."


def say_which(ask: Asked, kept: Collection[Shown], now: datetime) -> str:
    """More than one could be meant."""
    each = [_when(k.at, k.days, now) + (f" to {k.what}" if k.what else "") for k in list(kept)[:4]]
    return f"There are {len(kept)}: {'; '.join(each)}. Which one, or shall I cancel all the {ask.kind}s?"


def say_none(ask: Asked) -> str:
    return f"I can't find {'an alarm' if ask.kind == ALARM else 'a reminder'} like that in here."


_WHEN_ISH = re.compile(
    r"^(?:(?:um|er|oh|just|maybe|some ?time) )*(?:after|before|around|about|when|once|as soon as|later|soon|early|late|at|in|on|by|this|next|tonight|tomorrow|morning|afternoon|evening|night|not sure|i don't (?:know|mind))\b"
)


def sounds_like_when(text: str) -> bool:
    """"After tea" is an answer to "what time?", but not one that can be kept."""
    return bool(_WHEN_ISH.match(tidy(text))) and len(text.split()) <= 6


_TAKE_IT_BACK = re.compile(
    r"(?:(?:no|oh|sorry|wait|actually|please) )*(?:cancel|undo|scrap|forget|delete|remove) (?:that|it|that one|the last one)(?: please)?"
    r"|(?:no|oh no|sorry|wait)(?: no)?,? (?:that's|that is|that was) (?:wrong|not right|not what i (?:said|meant))|that's (?:wrong|not right)|i didn't (?:say|mean) that"
)


def takes_it_back(text: str) -> bool:
    return bool(_TAKE_IT_BACK.fullmatch(tidy(text)))


_ORDER = {"first": 0, "second": 1, "third": 2, "fourth": 3, "last": -1}


def which_one(text: str, shown: Sequence[Shown], now: datetime) -> list[int]:
    """The answer to "Which one?": "both", "the second", "the 7 o'clock one", "the dentist"."""
    said = re.sub(r"^(?:um |er |oh |yes |cancel |the |it's |that's )+|(?: one)?(?: please)?$", "", tidy(text))
    if re.fullmatch(r"(?:all|both)(?: of (?:them|those))?|every(?: one|one)?|all the (?:alarms|reminders)|them all|the lot|lot", said):
        return list(range(len(shown)))
    if said in _ORDER:
        n = _ORDER[said]
        return [len(shown) - 1] if n < 0 else [n] if n < len(shown) else []
    kind = shown[0].kind if shown else ALARM
    when = the_whole(said, now)
    return matching(Asked(CANCEL, kind, when, what="" if when else said), shown, now) if said else []


def answer_to_what_time(text: str, now: datetime) -> Said | None:
    return the_whole(tidy(text), now)
