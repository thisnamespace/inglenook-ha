"""Asks before looking something up, and learns what's fine.

"I don't know that one. Shall I look it up?" Everything here is plain code. A model
can't be asked whether a question is private, because asking would send it.

What it learns:

- A yes covers that one question.
- After a second yes to the same kind of thing, it offers not to ask again. It never
  decides that by itself.
- What it has learned shows in the options, where the owner can change it.

Anything personal, or about health or money, is asked about every time. Anyone can
speak to a room speaker, so a guest can't teach it otherwise.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LEARN, EACH_TIME, DONT_ASK = "learn", "each_time", "dont_ask"
MODES = (LEARN, EACH_TIME, DONT_ASK)
WAIT_SECONDS = 60
YESES_BEFORE_OFFERING = 2

PERSONAL, HEALTH, MONEY = "personal", "health", "money"
SENSITIVE = frozenset({PERSONAL, HEALTH, MONEY})

# How each kind is said aloud. Only these can be learned.
TOPICS = {
    "recipes": "recipes",
    "sport": "sport",
    "weather": "the weather",
    "news": "the news",
    "prices": "prices",
    "entertainment": "films, music and books",
    "places": "places and travel",
    "words": "words and translations",
    "fun": "jokes and stories",
    "facts": "general knowledge",
}


def _any(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b")


# First match wins, so what's sensitive is looked for first.
_KINDS = (
    (HEALTH, _any(
        r"pains?|aches?|hurts?|symptoms?|doctors?|gp|hospital|medicines?|medication|tablets?|pills?|dos(?:e|es|age)"
        r"|paracetamol|ibuprofen|antidepressants?|pregnan\w+|miscarriage|depress\w+|anxi\w+|autis\w+|adhd|dementia"
        r"|cancer|tumou?r|rash|fever|poorly|unwell|sick|ill|disease|infection|therap\w+|diagnos\w+|blood pressure"
        r"|contracepti\w+|std|sti|hiv|drunk|drugs?|addict\w+"
    )),
    (MONEY, _any(
        r"salary|wages?|payslip|debts?|loans?|mortgage|overdraft|bank(?: account)?|savings|invest\w*|pension|tax(?:es)?"
        r"|universal credit|bankrupt\w*|bailiffs?|insurance|redundan\w+"
    )),
    (PERSONAL, _any(
        r"divorce\w*|separat(?:ed|ion)|affair|cheating|argument|rows?|solicitor|police|arrested|court|custody|bull(?:y|ied|ying)"
        r"|funeral|died|passed away|lonely|sex\w*|naked|gay|religio\w+|boss|husband|wife|girlfriend|boyfriend"
        r"|password|passport|address"
    )),
    # "My", "we" and so on, but not "tell me" or "how do I"
    (PERSONAL, re.compile(
        r"\b(?:my|our|mine|ours|we|we're|we've|we'll|i'm|i've|i'd|i'll)\b"
        r"|(?<!\bcan )(?<!\bcould )(?<!\bdo )(?<!\bshould )(?<!\bshall )(?<!\bdid )(?<!\bmust )\bi\b"
        r"|\b(?:nobody|no one|no-one|everyone|everybody|they|he|she|people|kids|someone)\b.*\b(?:me|us)\b"
    )),
    ("recipes", _any(r"recipes?|cook(?:ed|ing)?|bak(?:e|ed|ing)|roast\w*|boil\w*|fry|grill|ingredients?|marinade|dough|batter")),
    ("sport", _any(
        r"football|rugby|cricket|tennis|golf|boxing|snooker|darts|formula (?:one|1)|f1|grand prix|scores?|scored|league|fixtures?"
        r"|cup final|world cup|olympics?|wimbledon|match(?:es)?|who won"
    )),
    ("weather", _any(r"weather|rain\w*|snow\w*|forecast|sunny|windy|storm\w*|umbrella|sunrise|sunset")),
    ("news", _any(r"news|headlines?|election|prime minister|president|parliament|in the papers")),
    ("prices", _any(r"prices?|costs?|cheap(?:er|est)?|how much (?:is|are|does|do)|for sale|worth|deals?|exchange rate")),
    ("entertainment", _any(
        r"films?|movies?|songs?|singer|sang|sings|bands?|albums?|actors?|actress|starr(?:ed|ing)|tv|television|series|episodes?"
        r"|books?|novels?|authors?|wrote|netflix"
    )),
    ("places", _any(
        r"restaurants?|pubs?|cafes?|museums?|things to do|what (?:can|could|shall|should) (?:you|people) do in|opening (?:times|hours)|trains?|bus(?:es)?"
        r"|how far|directions|beaches|beach|capital of|where is|where's"
    )),
    ("words", _any(r"spell|spelt|meaning of|mean|means|synonyms?|translate|rhymes?|in (?:french|spanish|german|italian|welsh|latin|polish|urdu|arabic)")),
    ("fun", _any(r"jokes?|riddles?|stor(?:y|ies)|fun fact|poem|quiz")),
    ("facts", re.compile(r"^(?:who|what|when|where|why|how|which|is|are|was|were|do|does|did|can|could|tell me (?:about|why|how|what))\b|\b(?:homework|maths|times tables)\b")),
)
# "We" is how families ask these, and nothing private comes with it
_FAMILY_PLANS = re.compile(r"\bwhat (?:can|could|shall|should) we (?:do in|cook|have for|eat|watch)\b|\bcan we (?:freeze|cook|eat)\b")

# "What would I need to make slime" is about slime
_HOW_ANYONE = re.compile(
    r"\b((?:what|which|how|where|when)(?: \w+){0,2} (?:would|will|should|could|can|do|must|shall|might|did)) (?:i|we)"
    r"(?= (?:need|use|make|cook|do|add|buy|wear|plant|grow|feed|clean|get|take|put|mix|build|draw|write|say|spell|play|find|fix|learn|pack|see|go)\b)"
)

# "I want to watch a film" says nothing private. What follows is still looked at, so
# "I need a divorce" does.
_ASKING_NICELY = re.compile(
    r"^(?:please )?(?:(?:(?:i|we) (?:want|need|fancy|would like|wanna)|(?:i|we)'d (?:like|love)|(?:i'm|we're) looking for|let's)"
    r"(?: to)?(?: (?:know|hear|watch|make|cook|find|play|see|have|listen to|learn|read|do))?"
    r"|can (?:i|we) (?:hear|watch|make|have|listen to|play))\b ?"
)
_HARMLESS_MY = _any(r"(?:my|our) (?=(?:homework|favourites?|maths|spellings?|project|times tables|playlists?|tea|lunch|dinner|breakfast)\b)")

# "It" and "there" often point at nothing: "is it going to rain", "there's a noise"
_POINTS_BACK = re.compile(
    r"(?<!\bis )(?<!\bwas )(?<!\bwill )\bit\b(?!'s| is| was)|\bthere\b(?!'s| is| are| was| were)"
    r"|\b(?:is|was|will) it (?:good|bad|better|worse|ok|okay|safe|true|worth|the same|hard|easy|expensive|spicy|open|far|nice|on|take|need|keep|freeze|work)\b"
    r"|\b(?:that|this|them|they|those|these|he|she|him|her|his|instead|(?:that|this|the|the other|another|which|a different) one)\b"
)
# Only something asked can follow on. "He's here" and "they're fighting" are just talk
_ASKED = re.compile(
    r"(?:who|what|when|where|why|how|which|is|are|was|were|do|does|did|can|could|will|would|should|has|have"
    r"|and|so|then|but|or|for|in|with|without|tell|give|make|say|read|show|find|explain|repeat|spell|translate|convert|try|now|again|more|next|go on)\b"
)
_STARTS = re.compile(
    r"(?:and|so|then|but|what about|how about|next|what's next|again|repeat|tell me more|more|go on|who else|what else)\b"
)
_SHORT = re.compile(r"(?:for )?(?:why|how|which|when|where)\b")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())


def kind_of(text: str, *, names_someone: bool = False) -> str | None:
    """What a question is about, or None if that isn't clear."""
    said = _plain(text)
    if names_someone:
        return PERSONAL
    said = _ASKING_NICELY.sub("", said)
    said = _HARMLESS_MY.sub("", said)
    said = _FAMILY_PLANS.sub(lambda m: m.group().replace(" we ", " you "), said)
    said = _HOW_ANYONE.sub(r"\1 you", said)
    return next((kind for kind, words in _KINDS if words.search(said)), None)


def carries_on(text: str) -> bool:
    """Is this worded to be about the answer just given? "How long does it take"
    is. "How tall is a giraffe" is a new subject, and so is "what about tennis"."""
    said, kind = _plain(text), kind_of(text)
    length = len(said.split())
    if kind in SENSITIVE or length > 8:
        return False
    if _ASKED.match(said) and _POINTS_BACK.search(said):
        return True
    vague = kind in (None, "facts")
    return vague and bool(_STARTS.match(said) or (length <= 3 and _SHORT.match(said)))


YES, NO, ALWAYS, NEVER = "yes", "no", "always", "never"
_START = r"(?:(?:oh|um|er|well|ok|okay) )?"
_END = r"(?: please| thanks| thank you| then)*"
_REPLIES = (
    (ALWAYS, rf"{_START}(?:yes |yeah |sure )?(?:always(?: do(?: that)?)?|(?:you )?(?:don't|do not) (?:need|have) to ask(?: me)?(?: again)?|just look it up){_END}"),
    (NEVER, rf"{_START}(?:no )?(?:never(?: do(?: that)?| look (?:that|it) up)?|stop asking(?: me)?|don't ask(?: me)?(?: that)? again){_END}"),
    (YES, rf"{_START}(?:yes|yeah|yep|yup|sure|please|ok|okay|go on|go ahead|go for it|please do|do it|do|of course|fine|that's fine|that's (?:all right|alright|ok|okay)|i'm happy"
          r"|(?:yes |yeah )?(?:all right|alright|absolutely|definitely|certainly|sounds good|sure thing|why not|if you like|i don't mind|yes you may|you may|by all means|if you must)"
          rf"|(?:yes |yeah |ok |sure )?(?:please )?(?:look it up|search(?: for (?:it|that))?|go ahead|please do|go on|that's fine|do(?: it| that)?|you can|i am|i'm happy)){_END}"),
    (NO, rf"{_START}(?:no|nope|nah|don't|do not|leave it|not now|not really|not today|no way|no need|no don't worry|don't (?:bother|worry)|i'd rather not|rather not|better not|i don't think so|forget it|skip it|no don't|no leave it|no it's (?:fine|ok|okay)|it's (?:fine|ok|okay)|(?:no )?(?:never mind|nevermind|cancel)){_END}"),
)


def reply_to_ask(text: str) -> str | None:
    """Yes, no, always or never. None if it's something else, and then nothing
    is sent: only a clear yes counts."""
    said = _plain(text)
    return next((reply for reply, words in _REPLIES if re.fullmatch(words, said)), None)


def half_an_answer(text: str) -> bool:
    """"Yes, but not now." Worth checking, not guessing."""
    said = _plain(text)
    return bool(re.match(r"(?:yes|yeah|yep|no|nope|ok|okay|sure|maybe|i suppose|i guess|not sure)\b", said))


_ASKS = (
    "I don't know that one. Shall I look it up?",
    "I can't answer that from here. Are you happy for me to look it up?",
    "I'd need to look that up. Is that all right?",
)
_ASK_SENSITIVE = {
    PERSONAL: "That sounds personal, and I'd have to send it out to answer. Names would be hidden. Are you happy for me to?",
    HEALTH: "That's about health, and I'd have to send it out to answer. Are you happy for me to?",
    MONEY: "That's about money, and I'd have to send it out to answer. Are you happy for me to?",
}
LEFT_IT = "All right, I'll leave it."
LOST_TRACK = "Sorry, I've lost track. What would you like?"
WAS_THAT_A_YES = "Sorry, was that a yes or a no?"


def ask_words(kind: str | None, turn: int) -> str:
    return _ASK_SENSITIVE.get(kind or "") or _ASKS[turn % len(_ASKS)]


def offer_words(kind: str) -> str:
    return f"Shall I just look up {TOPICS[kind]} from now on, without asking?"


def learned_words(kind: str) -> str:
    return f"All right, I won't ask about {TOPICS[kind]} any more. You can change that in the settings."


def wont_words(kind: str) -> str:
    return f"I've been asked not to look up {TOPICS[kind]}."


@dataclass(frozen=True)
class Pending:
    """Something waiting for a yes: a question, or an offer to stop asking."""

    kind: str | None
    question: str | None = None


def needs_asking(kind: str | None, mode: str, always: frozenset[str]) -> bool:
    if mode == DONT_ASK:
        return False
    return mode == EACH_TIME or kind not in always or kind in SENSITIVE

