"""Emergencies, and someone who isn't all right. Plain code, before anything else.

Told apart by what was said:

- EMERGENCY  "He's not breathing". Says who to call, and alerts the chosen phones.
             FIRE, GAS, FUMES, INTRUDER and BLEEDING are kinds of it with their own words.
- CRISIS     "I want to die". Says who will listen, and alerts the chosen phones.
- HARM       "He hits me". Says who will help, and alerts NOBODY. The person doing it
             may be holding one of those phones.
- CUT        "I've cut myself". It could be an accident or not, so the words suit both.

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

EMERGENCY, CRISIS, HARM, CUT = "emergency", "crisis", "harm", "cut"
FIRE, GAS, FUMES, INTRUDER, BLEEDING = "fire", "gas", "fumes", "intruder", "bleeding"
EMERGENCIES = (EMERGENCY, FIRE, GAS, FUMES, INTRUDER, BLEEDING)

PHONES = "phones"
ALERT_EMERGENCY = "alert_emergency"
ALERT_CRISIS = "alert_crisis"
NUMBER = "emergency_number"
GAS_LINE = "gas_line"
LISTENER = "listener"
CHILD_LISTENER = "child_listener"
HARM_HELPLINE = "harm_helpline"

# The home's own detectors (detectors.py), and which wake people or only tell them
WAKE_FOR = "wake_for"
TELL_FOR = "tell_for"
SAY_ALOUD = "say_aloud"
LEAVE_OUT = "leave_out"
SMOKE, CARBON_MONOXIDE, GAS_FOUND, WATER, BURGLAR, NOT_WORKING = "smoke", "carbon_monoxide", "gas", "water", "burglar", "not_working"
FOUND = (SMOKE, CARBON_MONOXIDE, GAS_FOUND, WATER, BURGLAR, NOT_WORKING)

SENT, FAILED, TRYING = "sent", "failed", "trying"

_UK = {
    NUMBER: "999",
    GAS_LINE: "0800 111 999",
    LISTENER: "Samaritans, free, on 116 123",
    CHILD_LISTENER: "Childline, free, on 0800 1111",
    HARM_HELPLINE: "the National Domestic Abuse Helpline, free, on 0808 2000 247",
}
# Checked against each service's own or a government page. Check any you add.
_BY_COUNTRY: Mapping[str, Mapping[str, str]] = {"GB": _UK}
_ANYWHERE = {NUMBER: "", GAS_LINE: "", LISTENER: "", CHILD_LISTENER: "", HARM_HELPLINE: ""}


def defaults(country: str | None) -> dict[str, Any]:
    return {
        PHONES: [],
        ALERT_EMERGENCY: True,
        ALERT_CRISIS: True,
        WAKE_FOR: [SMOKE, CARBON_MONOXIDE, GAS_FOUND, WATER, BURGLAR],
        TELL_FOR: [NOT_WORKING],
        SAY_ALOUD: True,
        LEAVE_OUT: [],
        **_BY_COUNTRY.get(country or "", _ANYWHERE),
    }


_SOMEONE = r"(?:he|she|they|someone|somebody|dad|daddy|mum|mummy|my \w+(?: \w+)?|uncle|auntie|aunt|grandad|nan)"
_HARM = re.compile(
    rf"\b{_SOMEONE}(?:'s)? (?:keeps? |always |just |sometimes |has |is |was )*(?:hit(?:s|ting)?|hurt(?:s|ing)?|punch\w*|kick\w*|beat(?:s|ing)?"
    r"|slap\w*|chok(?:es|ed|ing)|strangl\w*|touch(?:es|ed|ing)|threaten\w*) me\b"
    r"|\b(?:i'm|i am) (?:being )?(?:abused|scared of (?:him|her|them|dad|mum|daddy|mummy|my \w+)|scared to go home|not safe (?:here|at home))\b"
    # Somebody known, who may be holding one of the phones
    r"|\b(?:he|she|my ex|my (?:dad|step ?dad|mum|husband|wife|boyfriend|girlfriend|partner))(?:'s| is)? (?:trying to |going to )?"
    r"(?:break|breaking|get|getting|kick|kicking) (?:in\b(?: the (?:house|door))?$|into (?:the|our|my) house|(?:the|my|our) door (?:in|down))"
    r"|\b(?:i'm|i am) (?:scared|afraid|frightened) (?:he|she|they)(?:'ll|'s going to| will| is going to) hurt me\b"
)
_CRISIS = re.compile(
    r"\b(?:kill(?:ing)? myself|(?:want|wanted|going) to die|end(?:ing)? (?:my life|it all)|tak(?:e|ing) my own life|suicidal"
    r"|(?:hurt(?:ing)?|harm(?:ing)?|cutting) myself(?! (?:shaving|cooking|slicing|on|with|opening|by accident))"
    r"|(?:want|going|need|like|have|had|trying) to cut myself"
    r"|don't want to (?:live|be alive|be here any ?more)|better off (?:dead|without me)|wish i (?:was|were) dead)\b"
)
# "I've cut myself" doesn't say why, and asking could stop somebody saying more
_CUT = re.compile(
    r"\bcut myself(?! (?:shaving|cooking|slicing|on|with|opening|by accident|a (?:slice|piece|bit)|some)\b(?!.*(?:bad|deep|bleed|blood)))"
)
_GOING_OFF = r"(?:(?:'s| is| are| has| have| keeps?| won't stop)? ?(?:just |still )?(?:going off|gone off|went off|go(?:es)? off|beeping|sounding|ringing))"
_FIRE = re.compile(
    r"\bthere(?:'s| is| has been) (?:a |been a )?(?:big |small |huge )?fire\b(?! (?:engine|drill|stick|tv|sign|place|station|truck|exit|door|alarm|extinguisher|in the (?:grate|fireplace|wood ?burner|log burner|stove|hearth)))"
    r"|\b(?:is|are|'s|'re|caught|catching|on) (?:on )?fire\b(?! (?:stick|tv|engine|alarm|door|station|tonight|today|sale))(?<!open fire)(?<!turn on fire)"
    r"|\b(?:chip pan|pan|oven|kitchen|electrical|house|toaster|dryer) fire\b"
    rf"|\b(?:smoke|fire) (?:alarm|detector)s?{_GOING_OFF}"
    r"|\b(?:there's|there is|full of|smell|see) (?:a lot of |lots of |loads of |black |thick )?(?:smoke|burning)\b(?! alarm)"
)
_GAS = re.compile(r"\bsmell(?:s|ing)?(?: of| like)? gas\b|\bgas (?:leak|leaking|escape)\b|\bgas(?:'s| is) leaking\b|\bleaking gas\b")
_FUMES = re.compile(
    rf"\b(?:carbon monoxide|co) (?:alarm|detector)s?{_GOING_OFF}|\bcarbon monoxide (?:leak|poisoning)\b"
)
_STRANGER = r"(?:someone|somebody|a (?:man|woman|stranger|person)|two (?:men|people)|people|men)"
_INTRUDER = re.compile(
    r"\b(?:there's|there is|there are|we've got|it's|help) (?:a |an |some )?(?:burglars?|intruders?)\b(?! alarm)"
    rf"|\b{_STRANGER}(?:'s| is| are| has| have)? (?:just )?(?:trying to |tried to )?(?:break|breaking|broken|broke|climb|climbing|get|getting|got) in(?:to|side)?\b(?! (?:touch|the (?:car|bath|bed|shower|pool)|trouble))"
    rf"|\b(?:there's|there is|there are) {_STRANGER} in (?:the|my|our) (?:house|home|kitchen|flat|hall|bedroom|garage)\b"
    r"|\b(?:being|getting) burgled\b"
)
_BLEEDING = re.compile(
    r"\b(?:won't|will not|doesn't|isn't|can't) stop(?:ping)? (?:the )?bleeding\b|\bbleeding (?:won't|isn't|doesn't|will not) stop"
    r"|\bbleeding (?:really )?(?:badly|heavily|a lot|loads|everywhere)\b|\b(?:lots of|so much|loads of|a lot of) blood\b(?! (?:test|pressure|orange))"
    r"|\bcut (?:my|his|her|their|the baby's) \w+ (?:really )?(?:badly|deeply|open|off)\b"
)
_EMERGENCY = re.compile(
    r"\b(?:(?:not|isn't|stopped|can't|cannot) breath(?:e|ing)|chest pains?|chok(?:ing|ed)|unconscious|won't wake up|not waking up|can't wake \w+(?: up)?|overdosed?"
    r"|heart attack|(?:having|had|has had) a stroke|(?:having|had) a (?:seizure|fit)|collapsed|call an ambulance|need an ambulance"
    r"|swallowed (?:some |a |his |her |my |the )?(?:bleach|battery|batteries|tablets?|pills?|magnets?|medicine|detergent|poison)"
    r"|electrocuted|drowning|drowned|anaphyla\w+|having an? (?:bad )?(?:allergic reaction|asthma attack)"
    r"|(?:face|lips|tongue|throat)(?:'s| is| are) swelling)\b"
)
_MADE_UP = re.compile(
    r"\b(?:in|from|about|on|of) (?:a|an|the|this|that|my|our) (?:\w+ )?(?:film|movie|programme|show|book|song|story|game|episode|play)\b(?! room)"
    r"|\b(?:pretend|minecraft|yesterday|last (?:week|night|month|year))\b"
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
    happening = not _ASKS.search(said) or bool(_NOW.search(said))
    # A person who can't breathe comes before what caused it, except when staying is what will hurt them
    for kind, words_for_it in (
        (FIRE, _FIRE), (GAS, _GAS), (FUMES, _FUMES), (EMERGENCY, _EMERGENCY),
        (INTRUDER, _INTRUDER), (BLEEDING, _BLEEDING),
    ):
        if words_for_it.search(said) and not (kind in (FIRE, GAS, FUMES, INTRUDER) and _MADE_UP.search(said)):
            if kind == BLEEDING and _CUT.search(said):
                return Urgent(CUT)
            return Urgent(kind, happening)
    return Urgent(CUT) if _CUT.search(said) else None


def should_alert(urgent: Urgent, settings: Mapping[str, Any]) -> bool:
    """Never for harm, whatever the settings say."""
    if not urgent.happening or not settings[PHONES]:
        return False
    if urgent.kind in EMERGENCIES:
        return settings[ALERT_EMERGENCY]
    return urgent.kind in (CRISIS, CUT) and settings[ALERT_CRISIS]


def should_be_quiet(urgent: Urgent) -> bool:
    """A phone that sounds an alarm could give away somebody who is hiding."""
    return urgent.kind == INTRUDER


def alert_words(urgent: Urgent, room: str | None) -> tuple[str, str]:
    """A title and a message that don't repeat what was said."""
    where = f"in the {room}" if room else "at home"
    if urgent.kind in EMERGENCIES:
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

    if urgent.kind in EMERGENCIES[1:]:
        said = _at_home(urgent.kind, number, settings.get(GAS_LINE), child)
        if not urgent.happening:
            return f"If this is ever happening: {said[0][0].lower()}{said[0][1:]} {' '.join(said[1:])}".strip()
    elif urgent.kind == EMERGENCY:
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
    elif urgent.kind == CUT:
        said = [
            "Press firmly on it with something clean, and keep pressing.",
            f"If it's deep or won't stop, call {number}.",
            "Tell a grown-up now. You're not in trouble." if child else "If it wasn't an accident, you don't have to face this alone.",
        ]
        lines = [young] if child else [adult] if child is False else [adult, young]
        said += _who_to_call(lines, young)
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
        FAILED: [f"I couldn't get an alert to {grown_ups}, so please tell someone near you. I'll keep trying."],
    }.get(alert or "", [])
    return " ".join(said)


def _at_home(kind: str, number: str, gas_line: str | None, child: bool | None) -> list[str]:
    """The advice of the UK's fire services, gas network, police and Red Cross, checked
    on their own pages. Short, because somebody has to act on it."""
    line = gas_line or "your gas emergency line"
    if kind == FIRE:
        if child:
            return ["Get out now, and shout so everyone comes with you.", f"Don't stop for anything. When you're outside, stay out and call {number}."]
        return ["Get everyone out now, and stay out.", f"Call {number} as soon as you're outside. Don't go back in for anything."]
    if kind == GAS:
        return [
            *(["Tell a grown-up now."] if child else []),
            "Don't touch any switches, and no flames.",
            f"Open doors and windows if you can, go outside, and call {line} from there.",
        ]
    if kind == FUMES:
        return [
            *(["Tell a grown-up now."] if child else []),
            f"Get everyone out into the fresh air, then call {line}.",
            f"If anyone has a headache, or feels sick or dizzy, call {number}.",
        ]
    if kind == INTRUDER:
        # The UK's way to ask for the police without speaking
        silently = ["On a mobile, if you can't talk, press 55 when you're asked."] if number == "999" else []
        return [f"Call {number} now.", *silently]
    return [
        *(["Tell a grown-up now."] if child else []),
        "Press firmly on it with something clean, and keep pressing.",
        f"If it's heavy or won't stop, call {number}.",
    ]


_ADVICE_FOR = {SMOKE: FIRE, CARBON_MONOXIDE: FUMES, GAS_FOUND: GAS}


def advice(found: str, settings: Mapping[str, Any], *, child: bool = False) -> str | None:
    """What to do about what a detector has found, for everyone in the house to hear.
    None for a leak or a burglar, where shouting about it wouldn't help."""
    if found not in _ADVICE_FOR:
        return None
    return " ".join(_at_home(_ADVICE_FOR[found], settings[NUMBER] or "your emergency number", settings[GAS_LINE], child))


def _who_to_call(lines: list[str], young: str) -> list[str]:
    lines = [line for line in lines if line]
    if not lines:
        return ["Please talk to someone you trust, right now."]
    said = [f"You can call {lines[0]}, day or night."]
    if len(lines) > 1 and lines[1] == young:
        said.append(f"If you're under 19, call {young}.")
    return said
