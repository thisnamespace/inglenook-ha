"""A message to one room, and the answer to it. Invented names only."""
import pytest

from custom_components.inglenook.message_words import asked, prefixed, question, replied, room_said, say_sent
from custom_components.inglenook.routing import not_passed_on

ROOMS = {"Kitchen": "k", "Study": "s", "Ella's room": "e", "Pips bedroom": "p"}


def _asked(text):
    return asked(text, ROOMS, ["Ella", "Pip", "Sam"])


# --- what is never passed on ------------------------------------------------

@pytest.mark.parametrize("words", [
    "Please unlock the front door.", "Open the garage door.", "Please open the front door.", "You can open the gate now.", "Disarm the alarm.",
    "Please turn off the burglar alarm.", "Turn the oven on.", "Please switch on the hob.", "The house will be empty on Friday.", "Preheat the oven.",
    "Please open up the garage.", "Please turn the alarm off.", "Please leave the back door open.",
])
def test_nobody_is_told_to_open_up(words):
    """A guest in the kitchen could be telling a child to."""
    assert not_passed_on(words)


@pytest.mark.parametrize("words", [
    "Dinner's ready.", "Please shut the front door.", "Please close the garage door.", "Please turn the oven off.", "Please call Gran.", "Please buy some milk.",
    "I'm coming.", "Yes.", "Please open your presents.", "Did you lock the car?", "Please turn off the light.", "The door's stuck.", "Please feed the cat.",
])
def test_ordinary_things_are(words):
    assert not not_passed_on(words)


# --- who it's for -----------------------------------------------------------

@pytest.mark.parametrize("text, words, room, to", [
    ("Tell Ella in her room that tea's ready", "Tea's ready.", "e", "Ella"),
    ("tell Ella up in her bedroom to come down", "Please come down.", "e", "Ella"),
    ("tell Sam in the study that tea's ready", "Tea's ready.", "s", "study"),
    ("tell Ella in the kitchen it's time to go", "It's time to go.", "k", "kitchen"),
    ("tell Granny in the study lunch is ready", "Lunch is ready.", "s", "study"),
])
def test_somebody_in_a_room(text, words, room, to):
    told = _asked(text)
    assert (told.words, told.rooms, told.to, told.asks) == (words, (room,), to, False)


@pytest.mark.parametrize("text, words, room, to", [
    ("ask Sam in the study if he wants tea", "Do you want tea?", "s", "study"),
    ("ask Ella if she's coming down", "Are you coming down?", "e", "Ella"),
    ("ask Pip what he wants for lunch", "What do you want for lunch?", "p", "Pip"),
    ("ask the kitchen if tea's ready", "They'd like to know if tea's ready.", "k", "kitchen"),
    ("ask the study to be quiet", "Could you be quiet, please?", "s", "study"),
    ("can you ask Ella whether she has done her homework", "Have you done your homework?", "e", "Ella"),
])
def test_a_question(text, words, room, to):
    told = _asked(text)
    assert (told.words, told.rooms, told.to, told.asks) == (words, (room,), to, True)


def test_asking_everyone():
    told = _asked("ask everyone who wants tea")
    assert (told.words, told.rooms, told.asks) == ("Who wants tea?", (), True)


def test_nobody_knows_where_they_are():
    assert _asked("ask Sam if he wants tea").unknown and _asked("tell Sam in his room that tea's ready").unknown


@pytest.mark.parametrize("text", [
    "tell Ella tea's ready",  # announce_words.py has always known that one
    "ask me a question", "ask Nan if she wants tea", "ask Ella about dinosaurs", "tell me about the kitchen", "ask", "what did Ella ask", "tell Ella a story in her room",
])
def test_the_rest_is_left_alone(text):
    assert _asked(text) is None


@pytest.mark.parametrize("rest, words", [
    ("if he wants tea", "Do you want tea?"), ("if they want tea", "Do you want tea?"), ("whether she can hear me", "Can you hear me?"),
    ("if he is hungry", "Are you hungry?"), ("if he's hungry", "Are you hungry?"), ("where he put the keys", "They'd like to know where you put the keys."),
    ("what time she's leaving", "What time are you leaving?"), ("if she needs a lift", "Do you need a lift?"), ("who wants tea", "Who wants tea?"),
    ("if she'd like some cake", "Would you like some cake?"), ("if the cat is there", "They'd like to know if the cat is there."),
    ("do you want tea", "Do you want tea?"), ("how his homework is going", "They'd like to know how your homework is going."),
])
def test_putting_the_question_to_them(rest, words):
    assert question(rest) == words


# --- answering --------------------------------------------------------------

@pytest.mark.parametrize("text, words, sure", [
    ("reply: I'm coming", "I'm coming.", True), ("reply I'm coming", "I'm coming.", True), ("reply yes please", "Yes please.", True),
    ("answer that I'm on my way", "I'm on my way.", True), ("reply saying five minutes", "Five minutes.", True), ("reply", "", True),
    ("tell them yes", "Yes.", False), ("tell them I'm coming", "I'm coming.", False), ("tell her to start without me", "Please start without me.", False),
    ("say back that I'm busy", "I'm busy.", True), ("reply to them no thanks", "No thanks.", True),
])
def test_an_answer(text, words, sure):
    assert replied(text) == (words, sure)


@pytest.mark.parametrize("text", [
    "yes", "tell the kitchen I'm coming", "tell me a joke", "what's the answer to 7 times 8", "tell them all dinner's ready", "tell them a story", "answer the phone",
    "answer the door", "how do I reply to a wedding invitation",
])
def test_not_an_answer(text):
    assert replied(text) is None


# --- what is said -----------------------------------------------------------

def test_who_it_is_from():
    assert prefixed("Do you want tea?", "Kitchen", asks=True) == "A question from the Kitchen. Do you want tea?"
    assert prefixed("Yes.", "Ella's room", answers=True) == "An answer from Ella's room. Yes."
    assert prefixed("Do you want tea?", None, asks=True) == "Do you want tea?"


def test_what_it_says_back():
    assert say_sent(_asked("ask Ella if she wants tea")) == "I've asked Ella."
    assert say_sent(_asked("ask Sam in the study if he wants tea")) == "I've asked in the study."
    assert say_sent(_asked("ask everyone who wants tea"), child=True) == "Okay! I've asked everyone."
    assert room_said("Ella's room") == "Ella's room" and room_said("Kitchen") == "kitchen"
