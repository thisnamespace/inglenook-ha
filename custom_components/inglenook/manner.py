"""How it speaks, going by who is likely to be listening.

A child gets shorter, warmer words in every reply, not only some. Two things say so:

- **The room.** The home says which rooms are the children's.
- **The voice,** in any room, if the home has a sensor that hears whether it's a child
  or whose voice it is (hearing.py).

A voice can only make it gentler. In a child's room it stays a child's, even if the
voice sounds grown up. When nothing says so, the words have to suit anyone.

Every fixed line has a child's version here, and a test fails if one is missing.
Replies worked out on the spot take a `child` argument where they're written.
"""
from __future__ import annotations

from collections.abc import Collection

from . import aloud_words, announce_words, brain, cameras, covers, message_words, music_words, pages, permission, persona, recipes, reminder_words, spoken_rule
from .place_rule import ROOM_REFUSAL
from .family import NOT_A_DAY
from .voice_words import DAY_OFF, HALF_DONE, KEEP_ASKING, LIST_NOT_READ, LIST_NOT_SAVED, NO_MEALS, NO_TV, NOT_AT_HOME, NOT_FROM_HERE, NOT_GUARDED, NOT_ON_THE_LIST, TOO_LONG, WHAT_TO_DO

YOUNGER, OLDER, SOME_CHILD = "younger", "older", "child"  # the last is a child of any age
ADULT = "adult"

ASK_A_GROWN_UP = "That's one to ask a grown-up."
TELL_A_GROWN_UP = "That sounds like a good thing to tell a grown-up about."
NEEDS_A_GROWN_UP = "I'd have to look that up, and I need a grown-up to say that's all right first."

_CHILD: dict[str, str] = {
    ROOM_REFUSAL: ASK_A_GROWN_UP,
    DAY_OFF: "I can't see the calendar. A grown-up can switch it on for you.",
    NOT_A_DAY: "Hmm, I don't know that day. Which day did you mean?",
    NOT_FROM_HERE: "Hmm, I can't find that one. A grown-up might know.",
    WHAT_TO_DO: "Which one do you mean?",
    TOO_LONG: "Phew, that was a lot of words! Can you say a short one?",
    HALF_DONE: "Oops, I may only have done half of that!",
    LIST_NOT_READ: "Hmm, I can't get to the shopping list just now.",
    LIST_NOT_SAVED: "Oops, I couldn't save all of that. Can a grown-up check the list?",
    NOT_ON_THE_LIST: "Hmm, I can't see that on the shopping list!",
    NOT_AT_HOME: "I'm not working properly just now. Please tell a grown-up.",
    NOT_GUARDED: "I'm not working properly just now. Please tell a grown-up.",
    NO_MEALS: "I can't see what's for tea. A grown-up will know!",
    NO_TV: "I can't find the TV. A grown-up can help with that.",
    cameras.HIDDEN: "Okay, all gone!",
    pages.NO_PINS: "There aren't any pictures pinned up. A grown-up can switch that on.",
    pages.NO_SCREEN: "I can't see a family screen in here.",
    recipes.CLOSED: "Okay, the recipe's all put away!",
    KEEP_ASKING: "Okay, I'll keep asking.",
    spoken_rule.FORGOTTEN: "Okay, all forgotten!",
    spoken_rule.NOTHING_KEPT: "There's nothing to forget! I hadn't kept anything.",
    announce_words.ANNOUNCE_OFF: "I can't talk in the other rooms yet. A grown-up can switch it on.",
    announce_words.NOWHERE: "I can't find another speaker to say it on.",
    announce_words.NOT_HEARD: "That didn't work. Can you go and tell them?",
    announce_words.NOT_A_ROOM: "I can only talk in rooms. Try saying, tell everyone!",
    announce_words.TOO_OFTEN: "Phew, that's a lot of messages! Let's have a little rest.",
    announce_words.WHAT_TO_SAY: "What shall I say?",
    covers.NO_BLINDS: "I can't see any blinds or curtains in here!",
    covers.WHICH_ROOM: "Which room? You could say, the kitchen blinds!",
    covers.ALL_THE_WAY: "Those can only go all the way up or all the way down!",
    covers.CANNOT_STOP: "Hmm, I can't stop those in the middle.",
    covers.ONE_SPEED: "That fan only knows one speed!",
    covers.DID_NOT_WORK: "Oops, that didn't work. Can a grown-up have a look?",
    covers.STOPPED: "Okay, they've stopped!",
    covers.IS_FASTER: "Whoosh! The fan's faster now.",
    covers.IS_SLOWER: "Okay, the fan's slower now!",
    music_words.NO_SPEAKER: "I can't find anything in here to play it on.",
    music_words.NO_SPEAKER_FOR_IT: "I can't find your speaker just now. Can a grown-up help?",
    music_words.WHERE: "Which room shall I play it in?",
    music_words.NOTHING_TO_PLAY: "Hmm, I can't find any music on that!",
    music_words.NO_RADIO: "I can't find the radio. A grown-up might know!",
    music_words.NOT_IN_A_CHILDS_ROOM: "I can't put the radio on in here. How about some music?",
    music_words.NO_EPISODE: "I can't see a programme on just now!",
    music_words.NEXT_EPISODE: "Here comes the next one!",
    message_words.NOTHING_TO_ANSWER: "Nobody's sent a message in here. Try saying, tell the kitchen!",
    message_words.QUIET_THERE: "Shh, it's quiet time in there! Let's not wake them.",
    aloud_words.NOT_ALOUD: "I can't say that one out loud. Can you think of another way?",
    reminder_words.ALARMS_OFF: "I can't set alarms yet. A grown-up can switch them on for you.",
    reminder_words.WHAT_TIME: "What time would you like?",
    reminder_words.A_CLOCK_TIME: "I need a clock time, like 6 o'clock. When would you like it?",
    reminder_words.TAKEN_BACK: "Okay, all gone!",
    reminder_words.GONE: "Oops, that time has gone! What time would you like?",
    reminder_words.TOO_MANY: "I've got lots already! Cancel one first, and then I can set it.",
    reminder_words.NO_SPEAKER: "Ask me that from a speaker, so I know where to ring!",
    reminder_words.CANNOT_RING: "This speaker can't ring, so I haven't set it. Please tell a grown-up.",
    reminder_words.STOPPED: "Okay, all quiet!",
    reminder_words.NOTHING_RINGING: "It's all quiet in here already!",
    reminder_words.ALL_GONE: "Okay, they're all gone!",
    brain.OFF: "I can't look things up here. Try asking a grown-up.",
    brain.CAPPED: "I've answered lots of questions today, so I'm having a rest. Ask me again tomorrow!",
    brain.OFFLINE: "I can't find that out right now. Let's try again later.",
    brain.NOT_WORKING: "Something's not working. Please tell a grown-up.",
    brain.NO_ANSWER: "Hmm, I can't help with that one. Try asking a grown-up.",
    permission.LEFT_IT: "Okay, no problem!",
    permission.LOST_TRACK: "Oops, I got muddled. What would you like?",
    permission.WAS_THAT_A_YES: "Was that a yes or a no?",
    persona.HELP: "What shall we do?",
    "Hello.": "Hello there!",
    "Good morning.": "Good morning!",
    "Good afternoon.": "Good afternoon!",
    "Good evening.": "Good evening!",
    "Good night. Sleep well.": "Night night. Sleep tight!",
    "You're welcome.": "You're welcome!",
    "All right. I'm here if you need me.": "Okay! I'm here if you need me.",
    "All well here, thank you.": "I'm very well, thank you for asking!",
}

_COULD_NOT_TELL = frozenset({"", "unknown", "unavailable", "none", "nobody", "unsure", "guest", "someone"})
_CHILD_WORDS = frozenset({"child", "kid", "children", "a child"})

_CHEERS = ("All done!", "There you go!", "Done!")


def listener_in(
    area_id: str | None, younger: Collection[str], older: Collection[str]
) -> str | None:
    """Who is likely to be listening in this room. If it's in both lists, the
    younger wins. None means it could be anyone."""
    if area_id is None:
        return None
    return YOUNGER if area_id in younger else OLDER if area_id in older else None


def listener_heard(heard: str, younger: Collection[str], older: Collection[str]) -> str | None:
    """What a voice sensor's word means: "child", "adult", or somebody's name. A name
    that isn't a child's is an adult's. None if it couldn't tell."""
    heard = " ".join(heard.split()).casefold()
    if heard in _COULD_NOT_TELL:
        return None
    if heard in {name.casefold() for name in younger}:
        return YOUNGER
    if heard in {name.casefold() for name in older}:
        return OLDER
    return SOME_CHILD if heard in _CHILD_WORDS else ADULT


def for_a_child(text: str) -> str:
    """The child's version of a fixed line. Anything else is left as it is."""
    return _CHILD.get(text, text)


def done_for_a_child(text: str, turn: int) -> str:
    """Home Assistant's "Turned on the light" is fine, with something friendlier in
    front. A bare "Activated" isn't a sentence, so it goes."""
    cheer = _CHEERS[turn % len(_CHEERS)]
    text = text.strip().rstrip(".")
    return f"{cheer} {text}." if " " in text else cheer


# These tell you something, so "All done!" would be odd in front
_TELLS = ("HassGet", "HassClimateGet", "HassTimerStatus", "HassShoppingListLastItems", "HassRespond", "HassNevermind")


def did_something(intent_type: str) -> bool:
    return not intent_type.startswith(_TELLS)


COULD_NOT = "Hmm, I couldn't do that one. Can you say it another way?"
