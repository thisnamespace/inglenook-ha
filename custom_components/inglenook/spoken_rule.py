"""Whether something asked aloud may be kept for the grown-ups' phones to read.

Somebody at home may be afraid of whoever holds one of those phones. So this starts from no.
There's a short list of what's surely harmless: sums, cooking, sport, the weather, what's on TV,
spelling and jokes. Only those are kept, from a room the owner chose, in a voice that isn't a
child's. After anybody has said something worrying, nothing at all is kept in any room for a while.

Plain rules. phone_spoken.py does the keeping.
"""
from __future__ import annotations

import re
from collections.abc import Collection

from . import permission, safety

HUSH_SECONDS = 60 * 60
FORGOTTEN, NOTHING_KEPT = "All right, I've forgotten that.", "There's nothing to forget. I hadn't kept anything from in here."

# --- the short list of what is kept ------------------------------------------------------------
#
# Each has to be harmless whoever reads it and whoever asked. General knowledge isn't on it: "what
# is an occupation order" and "how do you change the locks" are general knowledge. Nor are places,
# or what a word means.
SUM = "sum"  # worked out here, in convert.py
_MOST_WORDS = 14  # a long question may have another inside it
_KINDS = frozenset({"recipes", "sport", "weather", "entertainment", "words", "fun"})  # permission.py has to agree
_ABOUT_SOMEBODY = re.compile(
    r"\b(?:he|she|him|her|his|hers|they|them|their|someone|somebody|anyone|anybody|nobody|people|person|man|woman|men(?!'s)|women(?!'s)|friend|neighbour|mum|dad|parents?)\b"
    r"|\b(?:and|then|but|because|so)\b(?: \w+){0,2} (?:who|what|where|when|why|how|is|are|can|could|do|does|will|would|should)\b"
)
# In a recipe or a match these mean only what they say
_IN_THE_KITCHEN = re.compile(r"\b(?:beat\w*|hit|hits|hitting|leav(?:e|ing) (?:to|for|until|in|on|it|them|aside|at|overnight|out))\b")
_WHEN = r"(?: (?:right )?(?:now|today|tonight|tomorrow|later|(?:this|tomorrow) (?:morning|afternoon|evening|night|weekend|week)|at the weekend|on (?:mon|tues|wednes|thurs|fri|satur|sun)day))?"
_FOOD = r"(?:recipes?|cook(?:ed|ing)?|bak(?:e|ed|ing)|roast(?:ed|ing)?|boil(?:ed|ing)?|fry(?:ing)?|grill(?:ed|ing)?|marinade|ingredients?|dough|batter)"
_SPORT = r"(?:football|rugby|cricket|tennis|golf|snooker|darts|formula (?:one|1)|f1|grand prix|premier league|champions league|cup final|world cup|six nations|olympics?|wimbledon)"
_SURELY_HARMLESS = (
    re.compile(rf"(?:how|what|what's|whats|can|give|find|is|which|show|tell) .*\b{_FOOD}\b.*|{_FOOD} .+"),
    re.compile(rf"(?:who won|who's playing|who is playing|what was|what's|what is|when is|when's|how did|did|who scored|is|what time is|what channel is) .*\b{_SPORT}\b.*"),
    # Not in a town somebody could be going to
    re.compile(rf"(?:what's|what is|how's|how is|will|is|when will|when does|what time is|what time's|what time does) (?:it |the |there )*(?:be |going to |gonna )*(?:any |much )?(?:weather|forecast|rain\w*|snow\w*|sunny|windy|sunrise|sunset|sun (?:rise|set)|hot|cold)(?: (?:be|like|going to be|look|looking))*{_WHEN}"),
    re.compile(rf"what(?:'s| is) (?:good )?on (?:the )?(?:tv|telly|television){_WHEN}"),
    re.compile(r"how (?:do|would|d'?) ?(?:you|i) spell [\w'-]+|spell [\w'-]+|what(?:'s| is) the spelling of [\w'-]+"),
    re.compile(r"(?:tell (?:me|us) |have you got |do you know )?(?:a |any |another )?(?:good |funny |silly )?(?:joke|jokes|riddle|riddles)"),
)

# --- and the words that rule anything out ------------------------------------------------------
#
# A second net, under the first. These also start the quiet hour, whatever they were part of, so
# it's better that there are too many. Most are here because somebody tried them
_WORRYING = re.compile(
    r"\b(?:hurt\w*|harm\w*|abus\w*|violen\w*|hit(?:s|ting)?|punch\w*|slap\w*|beat(?:s|en|ing)?|chok\w*|strangl\w*|threat\w*|stalk\w*|assault\w*|rap(?:e|ed|es|ist)|molest\w*|groom(?:ed|ing)?|shout\w*|yell\w*|scream\w*"
    r"|scare[ds]?|scary|afraid|frighten\w*|fear\w*|terrif\w*|danger\w*|unsafe|safe|safer|safety|safeguard\w*|safe ?words?|escap\w*|run(?:ning)? away|refuges?|shelters?|hostels?|homeless\w*"
    # Leaving, and being found
    r"|leav(?:e|es|ing) (?!the (?:light|oven|heating|door|window)|it )\w+|get(?:s|ting)? out of|mov(?:e|es|ing) out|hid(?:e|es|ing|den)|disappear\w*|find(?:s|ing)? (?:me|you|us|him|her|them|someone|somebody|a person)|last (?:train|bus|coach|flight)"
    r"|block(?:s|ed|ing)? .*(?:number|calls?|texts?|caller)|air ?tags?|trackers?|track(?:s|ed|ing)?|spy\w*|bug(?:ged|ging)|listen(?:ed|ing) to|locations?|(?:read|see|check|look at|open) (?:your|my|his|her|their|someone'?s?|somebody'?s?) (?:texts?|messages?|e?-?mails?|phone|location|search\w*|history)"
    r"|hidden cameras?|spyware|delete (?:my |your )?(?:history|messages|searches)|incognito|private brows\w*|(?:change|changing|new) (?:the |your |my )?locks?|passports?|in secret|secret\w*|without (?:him|her|them|the (?:father|mother))"
    # Marriages, and what goes wrong in them
    r"|women'?s (?:aid|centres?|centers?|refuges?|shelters?|rights)|men'?s advice|clare'?s law|sarah'?s law|occupation orders?|restraining|injunctions?|non ?molestation|protection orders?|coerc\w*|controlling|gaslight\w*|gasligh\w*|narcissis\w*|toxic|eggshells?|silent treatment|love ?bomb\w*|red flags?"
    r"|consent\w*|stealth\w*|marital|marriages?|married|marry|relationships?|partners?|husbands?|wife|wives|boyfriends?|girlfriends?|spouses?|\bex\b|affairs?|cheat\w*|lying|lies|liars?|trust\w*|divorc\w*|separat\w*|custody|solicitors?|lawyers?|legal aid|trauma\w*|honour|honor|forced|fgm"
    # Who can help
    r"|helplines?|hotlines?|samaritans|childline|police|999|112|911|crimes?|criminal|weapons?|knife|knives|guns?|emergenc\w*|ambulance|hospital|social (?:services|workers?)|counsell\w*|therap\w*|al ?-?anon|alcoholi\w*|rehab|addict\w*|drunk\w*|overdos\w*|food ?banks?|benefits|universal credit|bank accounts?|debts?|loans?"
    # Illness and the body
    r"|suicid\w*|self ?harm\w*|kill\w*|die[ds]?|dying|dead|death|cutting|bleed\w*|blood|bruis\w*|black eyes?|injur\w*|wounds?|broken|poison\w*|\w*aches?|migraines?|\w*pains?|painful|symptoms?|disease|panic|psycho\w*|psychiatr\w*|post ?-?natal|mental\w*|breakdown"
    r"|depress\w*|anxi\w*|lonely|alone|cry(?:ing)?|cried|upset|sad|ashamed|normal to|bull(?:y|ied|ying)|help me|hate[sd]?"
    r"|pregnan\w*|abortion\w*|miscarr\w*|contracept\w*|morning after|periods?|chlamydia|gonorr\w*|herpes|syphilis|hiv|std|sti|sexual\w*|sex\w*|naked|porn\w*|gay|lesbian|bisexual\w*|queer|lgbt\w*|trans|transgender\w*|transsexual\w*|com(?:e|es|ing) out)\b",
    re.IGNORECASE,
)
_FORGET = re.compile(
    r"(?:please )?(?:forget (?:that|this|what i (?:just )?(?:said|asked)|i (?:just )?(?:said|asked) (?:that|anything|it))|(?:don't|do not) (?:keep|save|remember|write down) (?:that|this)|(?:delete|erase) (?:that|what i (?:just )?(?:said|asked)))(?: please)?"
)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w' ]+", " ", text.casefold().replace("\u2019", "'")).split())


def is_worrying(text: str) -> bool:
    return bool(safety.spot(text) or _WORRYING.search(_plain(text)))


def surely_harmless(question: str, kind: str | None) -> bool:
    """`kind` is SUM for one worked out here. For anything else, permission.py's own idea of
    what it's about has to be one of the few that fit as well."""
    said = _plain(question)
    said = re.sub(r"\b(what|who|how|when)s\b", r"\1's", said)  # as speech recognition often writes it
    said = re.sub(r"^(?:please |hey |ok |okay )+|(?: please| thanks| thank you)+$", "", said)
    return kind == SUM or kind in _KINDS and len(said.split()) <= _MOST_WORDS and not _ABOUT_SOMEBODY.search(said) and any(each.fullmatch(said) for each in _SURELY_HARMLESS)


def may_be_kept(question: str, answer: str, kind: str | None, *, room: str | None, rooms: Collection[str], children: Collection[str], child: bool, unsure: bool, hushed: bool) -> bool:
    """`kind` is what permission.py says the question is about, or SUM. `unsure` is when there's
    a voice sensor on that speaker and it can't say who it heard."""
    return not (
        room is None or room not in rooms or room in children
        or child or unsure or hushed
        or not surely_harmless(question, kind)
        or not question.strip() or not answer.strip()
        or is_worrying(question) or is_worrying(_IN_THE_KITCHEN.sub(" ", _plain(answer)))
    )


def asks_to_forget(text: str) -> bool:
    return bool(_FORGET.fullmatch(_plain(text)))
