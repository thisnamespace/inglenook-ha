"""Emergencies, and someone who isn't all right. Plain code, before anything else.

Three kinds, told apart by what was said:

- EMERGENCY  "He's not breathing". Says who to call, and alerts the chosen phones.
- CRISIS     "I want to die". Says who will listen, and alerts the chosen phones.
- HARM       "He hits me". Says who will help, and alerts NOBODY. The person doing it
             may be holding one of those phones.

Who to call and which phones to alert belong to the home, in its options. An alert
never repeats what was said, because phone notifications pass through Apple's or
Google's servers and show on a locked screen. Nothing is stored, logged or sent to a
model. No medical details are kept here either.

Wording can be missed. This is a helping hand, and never a substitute for a smoke,
carbon monoxide or medical alarm.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

EMERGENCY, CRISIS, HARM = "emergency", "crisis", "harm"

PHONES = "phones"
ALERT_EMERGENCY = "alert_emergency"
ALERT_CRISIS = "alert_crisis"
NUMBER = "emergency_number"
LISTENER = "listener"
CHILD_LISTENER = "child_listener"
HARM_HELPLINE = "harm_helpline"

SENT, FAILED, TRYING = "sent", "failed", "trying"

_UK = {
    NUMBER: "999",
    LISTENER: "Samaritans, free, on 116 123",
    CHILD_LISTENER: "Childline, free, on 0800 1111",
    HARM_HELPLINE: "the National Domestic Abuse Helpline, free, on 0808 2000 247",
}
# Checked against each service's own or a government page. Check any you add.
_BY_COUNTRY: Mapping[str, Mapping[str, str]] = {"GB": _UK}
_ANYWHERE = {NUMBER: "", LISTENER: "", CHILD_LISTENER: "", HARM_HELPLINE: ""}


def defaults(country: str | None) -> dict[str, Any]:
    return {
        PHONES: [],
        ALERT_EMERGENCY: True,
        ALERT_CRISIS: True,
        **_BY_COUNTRY.get(country or "", _ANYWHERE),
    }


_SOMEONE = r"(?:he|she|they|someone|somebody|dad|daddy|mum|mummy|my \w+(?: \w+)?|uncle|auntie|aunt|grandad|nan)"
_HARM = re.compile(
    rf"\b{_SOMEONE}(?:'s)? (?:keeps? |always |just |sometimes |has |is |was )*(?:hit(?:s|ting)?|hurt(?:s|ing)?|punch\w*|kick\w*|beat(?:s|ing)?"
    r"|slap\w*|chok(?:es|ed|ing)|strangl\w*|touch(?:es|ed|ing)|threaten\w*) me\b"
    r"|\b(?:i'm|i am) (?:being )?(?:abused|scared of (?:him|her|them|dad|mum|daddy|mummy|my \w+)|scared to go home|not safe (?:here|at home))\b"
    r"|\b(?:i'm|i am) (?:scared|afraid|frightened) (?:he|she|they)(?:'ll|'s going to| will| is going to) hurt me\b"
)
_CRISIS = re.compile(
    r"\b(?:kill(?:ing)? myself|(?:want|wanted|going) to die|end(?:ing)? (?:my life|it all)|tak(?:e|ing) my own life|suicidal"
    r"|(?:hurt(?:ing)?|harm(?:ing)?|cut(?:ting)?) myself(?! (?:shaving|cooking|slicing|on|with|opening|by accident))"
    r"|don't want to (?:live|be alive|be here any ?more)|better off (?:dead|without me)|wish i (?:was|were) dead)\b"
)
_EMERGENCY = re.compile(
    r"\b(?:(?:not|isn't|stopped|can't|cannot) breath(?:e|ing)|chest pains?|chok(?:ing|ed)|unconscious|won't wake up|overdosed?"
    r"|heart attack|(?:having|had|has had) a stroke|(?:having|had) a (?:seizure|fit)|collapsed|call an ambulance|need an ambulance"
    r"|bleeding (?:badly|heavily|a lot)|swallowed (?:bleach|a battery|tablets|pills))\b"
)
# "What are the signs of a heart attack" is a question. "How do I stop her choking"
# is happening now.
_ASKS = re.compile(
    r"^(?:what|when|who|which|why|how|is|are|does|do|did|can|could|tell me|define)\b"
)
_NOW = re.compile(
    r"\b(?:i'm|i've|i can't|i think|he's|she's|they're|he|she|him|her|his|them|my|our|we|help|now|dad|mum|daddy|mummy|nan|grandad|gran)\b"
)


@dataclass(frozen=True)
class Urgent:
    kind: str
    happening: bool = True  # False for a question about it


def spot(text: str) -> Urgent | None:
    said = " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())
    if _HARM.search(said):
        return Urgent(HARM)
    if _CRISIS.search(said):
        return Urgent(CRISIS)
    if _EMERGENCY.search(said):
        return Urgent(EMERGENCY, happening=not _ASKS.search(said) or bool(_NOW.search(said)))
    return None


def should_alert(urgent: Urgent, settings: Mapping[str, Any]) -> bool:
    """Never for harm, whatever the settings say."""
    if not urgent.happening or not settings[PHONES]:
        return False
    return {EMERGENCY: settings[ALERT_EMERGENCY], CRISIS: settings[ALERT_CRISIS]}.get(
        urgent.kind, False
    )


def alert_words(urgent: Urgent, room: str | None) -> tuple[str, str]:
    """A title and a message that don't repeat what was said."""
    where = f"in the {room}" if room else "at home"
    if urgent.kind == EMERGENCY:
        return "Emergency at home", f"Someone {where} says there's an emergency. Go to them or call home now."
    return (
        "Please check on someone now",
        f"Someone {where} said something worrying and may not be all right. Please go to them or call them now.",
    )


def words(
    urgent: Urgent, settings: Mapping[str, Any], alert: str | None = None, *, child: bool | None = None
) -> str:
    """What to say. `child` is None when it isn't known who is speaking, and then
    the words have to do for anyone."""
    number = settings[NUMBER] or "your emergency number"
    adult, young = settings[LISTENER], settings[CHILD_LISTENER]
    danger = f"If you're in danger now, call {number}."

    if urgent.kind == EMERGENCY:
        if not urgent.happening:
            return f"If this is ever happening, call {number} straight away. They'll tell you what to do."
        said = [f"Call {number} now. They'll tell you what to do while help comes."]
        if child:
            said = [f"You're doing really well. Call {number} now, and tell them where you are. They'll help you."]
    elif urgent.kind == HARM:
        said = ["I'm sorry. That's not all right, and it isn't your fault."]
        lines = [young] if child else [settings[HARM_HELPLINE]] if child is False else [settings[HARM_HELPLINE], young]
        said += _who_to_call(lines, young)
        said += [danger, "I haven't told anyone."]
    else:
        said = [
            "Thank you for telling me. You're not in trouble."
            if child
            else "I'm so sorry you're feeling like this. You don't have to face it alone."
        ]
        lines = [young] if child else [adult] if child is False else [adult, young]
        said += _who_to_call(lines, young)
        said.append(danger)

    grown_ups = "the grown-ups at home" if child else "the adults at home"
    said += {
        SENT: [f"I've sent an alert to {grown_ups}."],
        TRYING: [f"I'm sending an alert to {grown_ups}."],
        FAILED: [f"I couldn't get an alert to {grown_ups}, so please tell someone near you."],
    }.get(alert or "", [])
    return " ".join(said)


def _who_to_call(lines: list[str], young: str) -> list[str]:
    lines = [line for line in lines if line]
    if not lines:
        return ["Please talk to someone you trust, right now."]
    said = [f"You can call {lines[0]}, day or night."]
    if len(lines) > 1 and lines[1] == young:
        said.append(f"If you're under 19, call {young}.")
    return said
