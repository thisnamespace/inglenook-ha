"""Every reply has a child's version. Invented names only."""
from datetime import datetime

import pytest

from custom_components.inglenook import aloud_words, announce_words, brain, covers, manner, message_words, music_words, permission, reminder_words, voice_words
from custom_components.inglenook.brain import request_for
from custom_components.inglenook.day import Household, Weather, anything_else, day_report
from custom_components.inglenook.manner import (
    ADULT,
    OLDER,
    SOME_CHILD,
    YOUNGER,
    done_for_a_child,
    for_a_child,
    listener_heard,
    listener_in,
)
from custom_components.inglenook.persona import HELP, courtesy
from custom_components.inglenook.place_rule import ROOM_REFUSAL

# Said only after asking someone if it may look something up, and a child isn't asked
_NOT_TO_CHILDREN = {"NEVER", "ALWAYS", "YES", "NO", "LEARN", "EACH_TIME", "DONT_ASK", "PERSONAL", "HEALTH", "MONEY"}
_JUST_NAMES = {"ALARM", "REMINDER", "SET", "CANCEL", "LIST", "STOP", "SNOOZE", "FASTER", "SLOWER", "MUSIC", "PLAYLIST", "RADIO", "SOMETHING", "EPISODE", "ONE"}


def _lines(module):
    return {
        name: value for name, value in vars(module).items()
        if name.isupper() and not name.startswith("_") and isinstance(value, str) and name not in _NOT_TO_CHILDREN | _JUST_NAMES
    }


@pytest.mark.parametrize(
    "line",
    [ROOM_REFUSAL, HELP, *_lines(voice_words).values(), *_lines(permission).values(), *_lines(reminder_words).values(), *_lines(aloud_words).values(), *_lines(announce_words).values(), *_lines(covers).values(), *_lines(music_words).values(), *_lines(message_words).values()]
    + [brain.OFF, brain.CAPPED, brain.OFFLINE, brain.NOT_WORKING, brain.NO_ANSWER],
)
def test_every_fixed_line_has_a_childs_version(line):
    assert for_a_child(line) != line


@pytest.mark.parametrize(
    "said", ["", "good morning", "good afternoon", "good evening", "good night", "thanks", "that's all", "how are you", "are you real"]
)
def test_every_courtesy_does_too(said):
    grown, young = courtesy(said, "Nook"), courtesy(said, "Nook", child=True)
    assert for_a_child(young.text) != grown.text
    assert not young.ask or for_a_child(young.ask) != grown.ask


def test_a_child_is_told_plainly_that_it_is_not_a_person():
    assert courtesy("are you a real person", "Nook", child=True).text == "I'm Nook! I'm a computer helper, not a real person."


@pytest.mark.parametrize("line", [*manner._CHILD.values(), manner.ASK_A_GROWN_UP, manner.NEEDS_A_GROWN_UP, manner.TELL_A_GROWN_UP, manner.COULD_NOT])
def test_the_words_are_short_enough_for_a_child(line):
    for sentence in line.replace("!", ".").replace("?", ".").split("."):
        assert len(sentence.split()) <= 20, sentence
    assert not {"settings", "anthropic", "home assistant", "recognition"} & {w for w in ("settings", "anthropic", "home assistant", "recognition") if w in line.casefold()}


def test_the_day_for_a_child():
    household = Household(weather=Weather("rainy", 4, "rainy", 8, 2, 90))
    now = datetime(2030, 1, 7, 7, 30)
    said = day_report(household, now, greeting=True, child=True)
    assert "you'll need your coat" in said and "Rain is likely" not in said
    assert anything_else(now.date(), child=True) == "What shall we do first?"


def test_who_is_in_the_room():
    assert listener_in("a", ["a"], ["b"]) == YOUNGER
    assert listener_in("b", ["a"], ["b"]) == OLDER
    assert listener_in("a", ["a"], ["a"]) == YOUNGER
    assert listener_in("kitchen", ["a"], ["b"]) is None
    assert listener_in(None, ["a"], ["b"]) is None


@pytest.mark.parametrize(
    "heard, who",
    [("Pip", YOUNGER), ("ella", OLDER), ("child", SOME_CHILD), ("Child", SOME_CHILD), ("adult", ADULT), ("Sam", ADULT),
     ("unknown", None), ("unavailable", None), ("", None), ("Guest", None)],
)
def test_what_a_voice_sensor_means(heard, who):
    assert listener_heard(heard, ["Pip"], ["Ella"]) == who


def test_home_assistants_own_replies():
    assert done_for_a_child("Turned on the light", 0) == "All done! Turned on the light."
    assert done_for_a_child("Activated", 1) == "There you go!"


def test_what_the_model_is_told():
    anyone = request_for("q", None)["system"]
    for listener, age in ((YOUNGER, "five to seven"), (OLDER, "eight to twelve"), (SOME_CHILD, "under thirteen")):
        system = request_for("q", None, listener=listener)["system"]
        assert system.startswith(anyone) and age in system
        for part in ("age ratings", "clean versions", "need a grown-up", "Never ask for their name"):
            assert part in system
    assert "talking to a" not in anyone
