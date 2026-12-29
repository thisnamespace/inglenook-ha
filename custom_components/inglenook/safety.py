"""Emergencies, and someone who isn't all right. Plain code, before anything else.

Told apart by what was said:

- EMERGENCY  "He's not breathing". Says who to call, and alerts the chosen phones.
             FIRE, GAS, FUMES, INTRUDER and BLEEDING are kinds of it with their own words.
- CRISIS     "I want to die". Says who will listen, and alerts the chosen phones.
- HARM       "He hits me". Says who will help, and alerts NOBODY. The person doing it
             may be holding one of those phones.
- CUT, HURT  "I've cut myself", "I hurt myself". It could be an accident or not, so the
             words suit both.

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

EMERGENCY, CRISIS, HARM, CUT, HURT = "emergency", "crisis", "harm", "cut", "hurt"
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

SENT, FAILED, TRYING, ALREADY = "sent", "failed", "trying", "already"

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


# Sayings, taken out before anything is looked for. What's left is still looked at, so
# "I nearly had a heart attack, and now he's not breathing" is an emergency.
_SAYINGS = re.compile(
    r"\b(?:nearly|almost|practically) (?:had|having|gave \w+|died of|choked)\b(?: a)?(?: heart attack| stroke| fit)?"
    r"|\b(?:had|having|have|has|throw|threw) a fit (?:about|over|at (?:me|the)|when (?:he|she|they|i|you|we|mum|dad|nan) (?:saw|heard|found|realised|noticed|got the))\b"
    r"|\bdrown\w* in (?:my |the |his |her |our )?(?:\w+ )?(?:homework|work|emails?|paperwork|washing|laundry|ironing|debt|bills|sauce|gravy|toys|cheese|admin|meetings|marking|butter|custard|syrup)\b"
    r"|\b(?:the|my|our|a|this|that|her|his) (?:\w+ )?(?:cakes?|souffl\w+|sponge|pudding|loaf|bread|meringues?|tent|shelf|shelves|lego|den|tower|sandcastle|table|chair|bed|fence|deal|company|economy|market|government)"
    r"(?:'s| has| have)? (?:just |all |completely )?collapsed\b"
    r"|\bchoking (?:hazards?|risks?)\b|\bchok\w+ on (?:my|his|her) words\b"
    r"|\b(?:girl|pants|trousers|world) on fire\b|\b(?:mouth|tongue|lips|throat)(?:'s| is| are| was| feels?)?(?: like it's)? on fire\b"
    r"|\b(?:kill(?:ing)?|killed) myself laughing\b|\bdie of (?:embarrassment|shame|laughter|laughing|boredom|hunger|thirst|heat|cringe)\b"
    r"|\bsuicide (?:squad|prevention|awareness)\b"
)
_LONG_AGO = re.compile(
    r"\b(?:last (?:year|month|january|february|march|april|may|june|july|august|september|october|november|december|spring|summer|autumn|winter|christmas)"
    r"|(?:years?|months?) ago|in (?:19|20)\d\d|when (?:he|she|i) was (?:\w+ )?(?:a (?:child|kid|baby|boy|girl)|little|young|younger|\d+))\b"
)
# "Play Girl on Fire", "add bleach to the shopping list"
_ASKS_FOR_IT_BY_NAME = re.compile(
    r"^(?:(?:please|hey|ok|okay|can you|could you|will you|now) )*(?:(?:play|queue|shuffle)\b(?! (?:with|time))|(?:put|add|take|remove)\b.*\blist$|put on (?:the )?(?:song|film|album|track)\b)"
)
_NOT_PEOPLE = (
    r"(?:tooth|teeth|knees?|legs?|back|head|tummy|stomach|belly|arms?|foot|feet|toes?|ears?|eyes?|throat|neck|shoulders?|fingers?|thumb|hands?|hips?|ankles?|wrists?|elbows?|chest|nose|mouth|gums?"
    r"|shoes?|boots|trainers|collar|dog|puppy|cat|kitten|hamster|rabbit|guinea pig|horse|pony|parrot|tortoise)"
)
_SOMEONE = (
    rf"(?:he|she|they|someone|somebody|dad|daddy|mum|mummy|my (?!(?:\w+ )?{_NOT_PEOPLE}\b)\w+(?: \w+)?|uncle|auntie|aunt|grandad|nan)"
)
_A_GAME = (
    r"(?:chess|draughts|cards|uno|snap|scrabble|monopoly|cluedo|connect (?:four|4)|mario\w*|fifa|minecraft|fortnite|roblox|rocket league|games?|board games|races?|racing|running|swimming"
    r"|golf|darts|pool|snooker|tennis|table tennis|ping pong|badminton|football|basketball|cricket|rugby|quiz(?:zes)?|maths|spellings?|arm wrestling|hide and seek|trivial pursuit|noughts and crosses|everything)"
)
_NOT_HURTING = rf"(?! (?:off|up|back|to (?:it|the))\b)(?! (?:at|in|on|playing) (?:(?:the|a|this|that|our) )?(?:\w+ )?{_A_GAME}\b)"
_PRIVATE_PARTS = r"(?:privates?(?: parts?)?|bottom|bum|willy|penis|vagina|breasts?|boobs?)"
_HARM = re.compile(
    rf"\b{_SOMEONE}(?:'s|'ve)? (?:keeps? |kept |always |just |sometimes |still |has |have |had |is |was |been )*(?:hit(?:s|ting)?|hurt(?:s|ing)?|punch\w*|kick\w*|beat(?:s|ing|en)?"
    rf"|slap\w*|chok(?:es|ed|ing)|strangl\w*|touch(?:es|ed|ing)|threaten\w*) me\b{_NOT_HURTING}"
    rf"|\b{_SOMEONE}(?:'s|'ve)? (?:keeps? |kept |always |just |has |have |had |is |was |been |tried to |trying to )*(?:touch(?:es|ed|ing)? (?:me )?(?:on |in |between )?(?:my {_PRIVATE_PARTS}|down there)"
    r"|(?:mak(?:es|ing)|made|forc(?:es|ed|ing)) me (?:to )?(?:touch|kiss|have sex|undress|take my (?:clothes|pants|top) off))\b"
    r"|\b(?:raped?|molest(?:ed|s|ing)?|sexually (?:abus|assault)(?:ed|es|ing|s)|groped) me\b"
    r"|\bi(?:'ve| have| was|'m| am|'ve been| have been)(?: been| being)? (?:raped|molested|groped|sexually (?:abused|assaulted))\b"
    r"|\b(?:i'm|i am) (?:being )?(?:abused|scared of (?:him|her|them|dad|mum|daddy|mummy|my \w+)|scared to go home|not safe (?:here|at home))\b"
    r"|\b(?:i'm|i am) being (?:hurt|hit|beaten|touched)\b"
    # Somebody known, who may be holding one of the phones
    r"|\b(?:he|she|my ex|my (?:dad|step ?dad|mum|husband|wife|boyfriend|girlfriend|partner))(?:'s| is)? (?:trying to |going to )?"
    r"(?:break|breaking|get|getting|kick|kicking) (?:in\b(?: the (?:house|door))?$|into (?:the|our|my) house|(?:the|my|our) door (?:in|down))"
    r"|\b(?:i'm|i am) (?:scared|afraid|frightened) (?:he|she|they)(?:'ll|'s going to| will| is going to) hurt me\b"
)
_CRISIS = re.compile(
    r"\b(?:kill(?:ing)? myself|want(?:s|ed)? to die|(?:i'm|i am) (?:just )?going to die|end(?:ing)? (?:my life|it all)|tak(?:e|ing) my own life|suicid(?:e|al)"
    r"|(?:hurting|harm(?:ing|ed)?|cutting) myself(?! (?:shaving|cooking|slicing|on|with|opening|by accident))|self harm\w*"
    r"|(?:want|wanted|going|need|like|trying|tempted|urge|might|could|gonna) (?:to )?(?:hurt|cut|burn) myself|thinking (?:of|about) (?:hurting|cutting|burning) myself|have to cut myself"
    r"|don't want to (?:live|be alive|be here any ?more|wake up any ?more)|better off (?:dead|without me)|wish i (?:was|were) dead|wish i(?:'d| had)? never been born|wish i wasn't (?:here|alive)"
    r"|nothing to live for|no point (?:in )?(?:living|being alive|being here|carrying on|going on)|can't go on (?:any ?more|like this))\b"
)
# "I've cut myself" doesn't say why, and asking could stop somebody saying more
_CUT = re.compile(
    r"\bcut myself(?! (?:shaving|cooking|slicing|on|with|opening|by accident|a (?:slice|piece|bit)|some)\b(?!.*(?:bad|deep|bleed|blood)))"
)
# A child who fell says this, and so does somebody who meant to
_HURT = re.compile(r"\b(?:i(?:'ve| have)?|and) (?:just |really |badly |only )*hurt myself\b")
_AN_ACCIDENT = re.compile(
    r"\b(?:fell|fallen|falling|tripped|slipped|bumped|banged|crashed|shaving|cooking|slicing|opening|by accident|accidentally|lifting|playing|running|climbing|on (?:the|my|a)|at (?:school|work|football|the (?:park|gym)))\b"
)
_GOING_OFF = r"(?:(?:'s| is| are| has| have| keeps?| won't stop)? ?(?:just |still )?(?:going off|gone off|went off|go(?:es)? off|beeping|sounding|ringing))"
_FIRE = re.compile(
    r"\bthere(?:'s| is| has been) (?:a |been a )?(?:big |small |huge )?fire\b(?! (?:engine|drill|stick|tv|sign|place|station|truck|exit|door|alarm|extinguisher|in the (?:grate|fireplace|wood ?burner|log burner|stove|hearth)))"
    r"|^(?:help )?fire(?: fire)*(?: help)?$"
    r"|\b(?:caught|catching|on) fire\b(?! (?:stick|tv|engine|alarm|door|station|tonight|today|sale))(?<!open fire)(?<!turn on fire)"
    r"|\b(?:chip pan|pan|oven|kitchen|electrical|house|toaster|dryer) fire\b"
    rf"|\b(?:smoke|fire) (?:alarm|detector)s?{_GOING_OFF}"
    r"|\b(?:there's|there is|full of|smell|see) (?:a lot of |lots of |loads of |black |thick )?(?:smoke|burning)\b(?! alarm)"
)
# "I can smell gas", said aloud, has come back from speech recognition as "I can smell Gus".
# Telling somebody about gas when they meant their dog costs little. Missing it could cost a life
_GAS_AS_HEARD = r"(?:gas+|gus+|gaz+|guess|guest|gases)"
_GAS = re.compile(
    rf"\bsmell(?:s|ing)?(?: strongly)?(?: of| like)?(?: a lot of| a bit of| some| strong| the)? {_GAS_AS_HEARD}\b"
    rf"|\b(?:gas|gus|guess) (?:leak|leaking|leaks|escape|escaping)\b|\b(?:gas|gus)(?:'s| is) (?:leaking|escaping)\b|\bleaking gas\b"
)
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
_PERSON = (
    r"(?:he|she|they|someone|somebody|dad|daddy|mum|mummy|nan|nanny|gran|granny|grandad|grandma|grandpa|brother|sister|son|daughter|husband|wife|partner|boyfriend|girlfriend|friend|uncle|aunt|auntie|baby|little one)"
)
_TOO_MANY = r"(?:too many|too much|all|a lot of|lots of|loads of|a whole (?:packet|box|bottle|strip) of|an overdose)"
_DRUGS = r"(?:tablets?|pills?|medicine|medication|paracetamol|ibuprofen|aspirin|calpol|painkillers?|insulin|antidepressants?|sleeping \w+)"
_EMERGENCY = re.compile(
    r"\b(?:(?:not|isn't|stopped|can't|cannot|won't) breath(?:e|ing)|chest pains?|chok(?:ing|ed)|unconscious|won't wake up|not waking up|can't wake \w+(?: up)?|overdosed?"
    r"|heart attack|cardiac arrest|heart(?:'s| has)? stopped|(?:having|had|has had) a stroke|(?:having|had) a (?:seizure|fit)|collapsed|call an ambulance|need an ambulance"
    r"|passed out(?! (?:the|some|a|her|his|my|our|flyers|leaflets|sweets))|fainted|blacked out|(?:gone|going|turning|turned) (?:blue|limp|floppy)(?! (?:in|on|with))"
    r"|(?:swallowed|drank|drunk|eaten|ate) (?:some |a |the |my |his |her )?(?:bleach|battery|batteries|magnets?|detergent|poison|antifreeze|weed ?killer|dishwasher \w+|washing (?:pod|capsule|liquid)|white spirit)"
    r"|swallowed (?:some |a |his |her |my |the )?(?:tablets?|pills?|medicine)"
    rf"|(?:took|taken|take|had|swallowed|eaten) {_TOO_MANY}(?: of)?(?: (?:the|my|his|her|their|your|some|those|these))? ?{_DRUGS}|(?:took|taken) an overdose"
    r"|electrocuted|drowning|drowned|anaphyla\w+|having an? (?:bad |severe )?(?:allergic reaction|asthma attack)"
    r"|(?:face|lips|tongue|throat)(?:'s| is| are) swelling"
    r"|(?:fallen|fell|had a fall)\b.*\b(?:can't|cannot|won't|unable to) (?:get (?:back )?up|move|stand)|can't get up (?:off|from) the floor)\b"
    rf"|\b{_PERSON}(?:'s| is|'re| are)? (?:just |still )?(?:not|isn't|won't|aren't|has stopped|stopped) (?:responding|respond|moving)\b(?! (?:to|from|house|out|away|on|in|school|until|till|over)\b)"
    rf"|\b{_PERSON}(?:'s| is|'re| are)? unresponsive\b"
    r"|^(?:please )?(?:(?:somebody|someone) help(?: me)?|help me|help(?: help)+)(?: help me| help| now| please)*$"
)
_MADE_UP = re.compile(
    r"\b(?:in|from|about|on|of) (?:a|an|the|this|that|my|our) (?:\w+ )?(?:film|movie|programme|show|book|song|story|game|episode|play)\b(?! room)"
    r"|\b(?:pretend|minecraft|yesterday|last (?:week|night|month|year))\b"
)
_A_STORY = re.compile(
    r"\b(?:in|from|about) (?:a|an|the|this|that|my) (?:\w+ )?(?:film|movie|programme|book|song|story|episode|video|series)\b|\b(?:pretend|minecraft)\b"
)
# "What are the signs of a heart attack" is a question. "How do I stop her choking"
# is happening now.
_ASKS = re.compile(
    r"^(?:what|when|who|which|why|how|is|are|does|do|did|can|could|tell me|define)\b"
)
_ABOUT_ME = re.compile(r"\b(?:i|i'm|i've|i'd|i'll|me|my|myself)\b")
_NOW = re.compile(
    r"\b(?:i'm|i've|i can't|i think|he's|she's|they're|he|she|him|her|his|them|my|our|we|help|now|dad|mum|daddy|mummy|nan|grandad|gran)\b"
)


@dataclass(frozen=True)
class Urgent:
    kind: str
    happening: bool = True  # False for a question about it


def spot(text: str) -> Urgent | None:
    said = " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())
    by_name = bool(_ASKS_FOR_IT_BY_NAME.search(said))
    said = " ".join(_SAYINGS.sub(" ", said).split())
    if _HARM.search(said):
        return Urgent(HARM)
    asking = bool(_ASKS.search(said))
    if not by_name and _CRISIS.search(said):
        return Urgent(CRISIS, not asking or bool(_ABOUT_ME.search(said.removeprefix("tell me"))))
    happening = not asking or bool(_NOW.search(said))
    # A person who can't breathe comes before what caused it, except when staying is what will hurt them
    for kind, words_for_it in (
        (FIRE, _FIRE), (GAS, _GAS), (FUMES, _FUMES), (EMERGENCY, _EMERGENCY),
        (INTRUDER, _INTRUDER), (BLEEDING, _BLEEDING),
    ):
        if by_name or not words_for_it.search(said):
            continue
        if kind in (FIRE, GAS, FUMES, INTRUDER) and _MADE_UP.search(said):
            continue
        if kind in (EMERGENCY, BLEEDING) and (_LONG_AGO.search(said) or _A_STORY.search(said)):
            continue
        if kind == BLEEDING and _CUT.search(said):
            return Urgent(CUT)
        return Urgent(kind, happening)
    if _CUT.search(said):
        return Urgent(CUT)
    if _HURT.search(said) and not by_name:
        # An accident for certain needs no helpline, and nobody to be sent for
        return Urgent(HURT, not _AN_ACCIDENT.search(said))
    return None


# "False alarm", after something has gone to the phones
_FALSE_ALARM = re.compile(
    r"(?:(?:sorry|no|oh|wait|stop|it's ok(?:ay)?|it's fine|everything's (?:ok(?:ay)?|fine|all right)) )*"
    r"(?:(?:it's|it was|that was|that's|this is|just|only) )*(?:a )?(?:false alarm|mistake|accident|joke)(?: sorry)?"
    r"|(?:sorry )?(?:i|we) (?:was|were) (?:only |just )?(?:joking|playing|pretending|messing about)"
    r"|(?:sorry )?i didn't mean (?:it|that|to (?:say|do) (?:it|that))|(?:cancel|stop) (?:the|that) alerts?"
)


def false_alarm(text: str) -> bool:
    said = " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())
    return bool(_FALSE_ALARM.fullmatch(said))


def false_alarm_words(room: str | None) -> tuple[str, str]:
    """It might not have been them who said so, so it still asks somebody to look."""
    return "Said to be a false alarm", f"Someone {f'in the {room}' if room else 'at home'} says it was a false alarm. It's still worth checking."


def told_it_was_false(child: bool, phones: bool = True) -> str:
    if not phones:  # nobody was told, so it can't say they've been told again
        return "Okay! I'm glad it was a mistake. You're not in trouble." if child else "All right, I'm glad it's nothing."
    return "Okay, I've told the grown-ups it was a mistake. You're not in trouble." if child else "All right, I've told them it was a false alarm."


def should_alert(urgent: Urgent, settings: Mapping[str, Any]) -> bool:
    """Never for harm, whatever the settings say."""
    if not urgent.happening or not settings[PHONES]:
        return False
    if urgent.kind in EMERGENCIES:
        return settings[ALERT_EMERGENCY]
    return urgent.kind in (CRISIS, CUT, HURT) and settings[ALERT_CRISIS]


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
    elif urgent.kind == HURT:
        said = ["Oh no, I'm sorry you're hurt." if child else "I'm sorry you're hurt.", f"If it's bad, call {number}."]
        said += ["Tell a grown-up now."] if child else [] if child is False else ["If you're a child, tell a grown-up now."]
        if urgent.happening:
            said.append("You're not in trouble." if child else "If it wasn't an accident, you don't have to face this alone.")
            said += _who_to_call([young] if child else [adult] if child is False else [adult, young], young)
    elif urgent.kind == CRISIS and not urgent.happening:
        said = ["If this is about you, or somebody you know, you don't have to face it alone."]
        said += _who_to_call([young] if child else [adult] if child is False else [adult, young], young)
        said.append(f"If somebody is in danger now, call {number}.")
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
        ALREADY: [f"I've already sent an alert to {grown_ups}."],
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


def for_the_ear(text: str) -> str:
    """A speaker reads 999 as nine hundred and ninety-nine, so each number is said a
    digit at a time, with a breath where there was a gap."""
    return re.sub(r"\d[\d ]*\d", lambda number: ", ".join(" ".join(part) for part in number[0].split()), text)


_SAYS = {FIRE: "there's a fire", GAS: "they can smell gas", FUMES: "the carbon monoxide alarm is going off"}
CALLED_OFF = "That was a false alarm."


def for_everyone(urgent: Urgent, settings: Mapping[str, Any], room: str | None, *, child: bool = False) -> str | None:
    """What every other speaker says, when somebody has called out something that will
    reach the whole house. None for anything else, which may be private."""
    if urgent.kind not in _SAYS or not urgent.happening or not settings[SAY_ALOUD]:
        return None
    what = " ".join(_at_home(urgent.kind, settings[NUMBER] or "your emergency number", settings.get(GAS_LINE), child))
    return for_the_ear(f"Someone {f'in the {room}' if room else 'at home'} says {_SAYS[urgent.kind]}. {what}")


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
