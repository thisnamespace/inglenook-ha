"""Its name, and what is said back to a greeting. Invented names only."""
import re
from pathlib import Path

import re

import pytest

from custom_components.inglenook.persona import (
    DEFAULT_NAME,
    DayAsked,
    asks_for_the_day,
    courtesy,
    valid_name,
    without_name,
)


@pytest.mark.parametrize("name", ["Mary", "Inglenook", "Mrs Potter", "Jean-Luc", "Zoë", "O'Hara"])
def test_the_family_can_choose_a_name(name):
    assert valid_name(name, ["Sam", "Ella Brook"])


@pytest.mark.parametrize(
    "name", ["", " ", "Sam", "sam", "Ella", "Ella Brook", "Alexa", "Hey Siri", "R2D2", "{name}", "x" * 30, "One Two Three Four"]
)
def test_names_it_cannot_have(name):
    assert not valid_name(name, ["Sam", "Ella Brook"])


@pytest.mark.parametrize(
    "said, left",
    [
        ("Mary, turn on the lamp", "turn on the lamp"),
        ("mary turn on the lamp", "turn on the lamp"),
        ("Hey Mary, turn on the lamp", "turn on the lamp"),
        ("hi Mary good morning", "good morning"),
        ("Good morning, Mary!", "Good morning"),
        ("good morning Mary, what's on today", "what's on today"),
        ("thanks Mary, that's all", "that's all"),
        ("thank you Mary", "thank you"),
        ("turn on the lamp, Mary.", "turn on the lamp."),
        ("turn on the lamp please Mary", "turn on the lamp please"),
        ("Mary", ""),
        ("Mary?", ""),
        # Not being called
        ("who was Queen Mary", "who was Queen Mary"),
        ("Mary Berry's recipe for scones", "Mary Berry's recipe for scones"),
        ("how old was Bloody Mary", "how old was Bloody Mary"),
        ("say hello Mary's lamb", "say hello Mary's lamb"),
        ("Maryland weather", "Maryland weather"),
        ("hello world", "hello world"),
    ],
)
def test_its_name_is_taken_off(said, left):
    assert without_name(said, "Mary") == left


@pytest.mark.parametrize(
    "said, starts",
    [
        ("", "Hello"),
        ("Hello!", "Hello"),
        ("good evening", "Good evening"),
        ("good night", "Good night"),
        ("Thanks.", "You're welcome"),
        ("okay thank you very much", "You're welcome"),
        ("no thanks", "All right"),
        ("no, that's all, thank you", "All right"),
        ("how are you", "All well"),
        ("what's your name", "I'm Mary"),
        ("are you a real person", "I'm Mary, the assistant for this home. I'm an AI"),
    ],
)
def test_courtesies(said, starts):
    assert courtesy(said, "Mary").text.startswith(starts)


@pytest.mark.parametrize(
    "said",
    ["no", "yes", "nothing rhymes with orange", "how are you supposed to cook rice", "good morning in French"],
)
def test_not_a_courtesy(said):
    # "No" may be the answer to something it asked
    assert courtesy(said, "Mary") is None


@pytest.mark.parametrize(
    "said, asked",
    [
        ("good morning", DayAsked(greeting=True)),
        ("Good morning!", DayAsked(greeting=True)),
        ("what's on today", DayAsked()),
        ("what have we got on tomorrow", DayAsked(tomorrow=True)),
        ("what does tomorrow look like", DayAsked(tomorrow=True)),
        ("anything on today?", DayAsked()),
        ("read me the briefing", DayAsked()),
        ("what's today", None),
        ("what about tomorrow", None),
        ("what's on TV today", None),
        ("good morning in French", None),
    ],
)
def test_asking_for_the_day(said, asked):
    assert asks_for_the_day(said) == asked


def test_and_tomorrow_only_counts_straight_after():
    for said in ("what about tomorrow", "and tomorrow?", "tomorrow"):
        assert asks_for_the_day(said, just_asked=True) == DayAsked(tomorrow=True)


def test_no_name_is_built_in_but_the_default():
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    assert DEFAULT_NAME == "Nook"
    for file in [*folder.glob("*.py"), folder / "translations/en.json"]:
        code = re.sub(r'""".*?"""|#.*', "", file.read_text(), flags=re.DOTALL)
        assert "Mary" not in code, file.name


@pytest.mark.parametrize("said, left", [
    ("Nook remind me at six", "remind me at six"), ("Nook show me the week", "show me the week"), ("Nook is it raining", "is it raining"),
    ("Mary Berry's scones", "Mary Berry's scones"), ("Mary had a little lamb", "Mary had a little lamb"), ("Mary is my aunt", "Mary is my aunt"),
])
def test_a_name_with_no_comma(said, left):
    assert without_name(said, said.split()[0]) == left


def test_what_can_you_do_is_answered_at_home():
    assert "calendar" in courtesy("what can you do", "Nook").text
    assert courtesy("what can you do", "Nook", child=True).text != courtesy("what can you do", "Nook").text


def test_it_only_offers_to_look_things_up_when_it_can():
    for child in (True, False):
        can, cannot = (courtesy("what can you do", "Nook", child=child, looks_up=able).text for able in (True, False))
        assert cannot != can and not re.search("look things up|question", cannot) and "  " not in can + cannot
