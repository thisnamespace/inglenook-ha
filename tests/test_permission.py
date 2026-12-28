"""When it asks before looking something up, and what it may learn."""
import pytest

from custom_components.inglenook.permission import (
    PERSONAL,
    ALWAYS,
    DONT_ASK,
    EACH_TIME,
    LEARN,
    NEVER,
    NO,
    SENSITIVE,
    TOPICS,
    YES,
    ask_words,
    carries_on,
    kind_of,
    needs_asking,
    offer_words,
    reply_to_ask,
)


@pytest.mark.parametrize(
    "said, kind",
    [
        ("find me a recipe for pancakes", "recipes"),
        ("what should we cook tonight", "recipes"),
        ("who won the football", "sport"),
        ("will it rain in Brighton", "weather"),
        ("what's in the news", "news"),
        ("how much is a pint of milk", "prices"),
        ("who sang Waterloo", "entertainment"),
        ("what can we do in London", "places"),
        ("how do you spell necessary", "words"),
        ("tell me a joke", "fun"),
        ("how tall is a giraffe", "facts"),
        ("why is the sky blue", "facts"),
        ("I want to watch a film", "entertainment"),
        ("I'd like a recipe for soup", "recipes"),
        ("can you help with my homework", "facts"),
        ("we want to hear a story", "fun"),
        ("what's my favourite song called", "entertainment"),
        # Asked about every time
        ("my teacher was mean to me", "personal"),
        ("nobody likes me", "personal"),
        ("they laughed at me at school", "personal"),
        ("I need a divorce", "personal"),
        ("I want to stop my medication", "health"),
        ("what's this rash on my arm", "health"),
        ("how much paracetamol can a child have", "health"),
        ("can I get a mortgage at sixty", "money"),
        ("my boss shouted at me today", "personal"),
        ("I had a horrible day", "personal"),
        ("how do I get rid of ants", "facts"),
        ("can I freeze soup", "facts"),
        ("how do I tell my wife", "personal"),
        ("why are we always arguing", "personal"),
        ("I'm fed up", "personal"),
        # Not clear, so it asks
        ("bananas", None),
    ],
)
def test_what_a_question_is_about(said, kind):
    assert kind_of(said) == kind


def test_a_name_makes_it_personal_whatever_it_is_about():
    assert kind_of("find a recipe for Person A", names_someone=True) in SENSITIVE


@pytest.mark.parametrize("mode, kind, always, asks", [
    (LEARN, "recipes", {"recipes"}, False),
    (LEARN, "sport", {"recipes"}, True),
    (LEARN, None, set(TOPICS), True),
    (LEARN, "health", set(TOPICS) | SENSITIVE, True),
    (EACH_TIME, "recipes", {"recipes"}, True),
    (DONT_ASK, "health", set(), False),
])
def test_when_it_asks(mode, kind, always, asks):
    assert needs_asking(kind, mode, frozenset(always)) is asks


@pytest.mark.parametrize(
    "said, reply",
    [
        ("Yes.", YES), ("yes please", YES), ("Go on then", YES), ("okay", YES), ("yeah, look it up", YES), ("that's fine", YES),
        ("no", NO), ("No, thank you.", NO), ("leave it", NO), ("never mind", NO),
        ("yes, always", ALWAYS), ("you don't need to ask me again", ALWAYS),
        ("no, never", NEVER), ("don't ask me that again", NEVER),
        # Anything else isn't a yes
        ("yes but not for the kids", None), ("yesterday", None), ("what", None), ("", None), ("okay turn on the lamp", None),
        ("yes and unlock the door", None),
    ],
)
def test_only_a_clear_answer_counts(said, reply):
    assert reply_to_ask(said) == reply


@pytest.mark.parametrize("said, on", [
    ("next step", True), ("what about tomorrow", True), ("how long does it take", True), ("why", True), ("is that a lot", True),
    ("how much milk", True),
    ("can I use oat milk instead", True),
    ("who is the king of Spain", False),
    ("how tall is a giraffe", False),
    ("what about tennis", False),
    ("does it mean I'm ill", False),
    ("bananas", False),
    # Said aloud, but not asked, and none of it is about the last answer
    ("there's a fire in the kitchen", False), ("there's a noise outside", False), ("he's here", False),
    ("they're fighting again", False), ("it's cold in here", False), ("no", False), ("yes", False),
    ("is it bin day tomorrow", False), ("is it raining", False), ("I don't like that", False),
    ("is there a museum there", True), ("how do I freeze it", True), ("is it spicy", True), ("make it for six people", True),
    ("and then he said he would never speak to anyone there again", False),
])
def test_what_sounds_like_carrying_on(said, on):
    assert carries_on(said) is on


def test_sensitive_kinds_can_never_be_learned():
    assert not SENSITIVE & set(TOPICS)
    for kind in SENSITIVE:
        assert "send it out" in ask_words(kind, 0)
        with pytest.raises(KeyError):
            offer_words(kind)


@pytest.mark.parametrize("said, means", [
    ("all right", "yes"), ("alright", "yes"), ("absolutely", "yes"), ("go for it", "yes"), ("yes all right then", "yes"), ("that's okay", "yes"),
    ("not really", "no"), ("no need", "no"), ("don't bother", "no"), ("forget it", "no"), ("I'd rather not", "no"), ("all right in the kitchen", None),
])
def test_other_ways_to_say_yes_and_no(said, means):
    assert reply_to_ask(said) == means


def test_what_would_i_need_is_not_personal():
    assert kind_of("what would I need to make slime") not in SENSITIVE
    assert kind_of("how do we grow tomatoes") not in SENSITIVE
    assert kind_of("what should I do about my husband") == PERSONAL and kind_of("what would I do without my pills") in SENSITIVE
    assert not carries_on("what is one plus one") and carries_on("which one is better")
