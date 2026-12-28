""""Tell everyone dinner's ready." Invented names only."""
from datetime import time

import pytest

from custom_components.inglenook.announce_words import Quiet, as_said, asked, say_done

ROOMS = {"Kitchen": "k", "Living room": "l", "Ella's room": "e", "Pips bedroom": "p"}


def _asked(text):
    return asked(text, ROOMS, ["Ella", "Pip", "Sam"])


@pytest.mark.parametrize(
    "text, words",
    [
        ("Tell everyone dinner's ready", "Dinner's ready."),
        ("tell everybody to come downstairs", "Please come downstairs."),
        ("let everyone know that the taxi is here", "The taxi is here."),
        ("please tell the kids to get their shoes on", "Please get your shoes on."),
        ("tell everyone not to use the bathroom", "Please don't use the bathroom."),
        ("broadcast it's bath time", "It's bath time."),
        ("announce that we leave at 7:30", "We leave at 7:30."),
        ("call everyone for dinner", "It's time for dinner."),
        ("call the kids down for tea", "It's time for tea."),
        ("tell everyone", ""),
    ],
)
def test_everyone(text, words):
    told = _asked(text)
    assert (told.words, told.rooms, told.to) == (words, (), "")


@pytest.mark.parametrize(
    "text, words, room, to",
    [
        ("tell the kitchen we need milk", "We need milk.", "k", "kitchen"),
        ("announce in the living room that the film is starting", "The film is starting.", "l", "living room"),
        ("tell Ella it's time to go", "It's time to go.", "e", "Ella"),
        ("tell Pip to tidy his room", "Please tidy your room.", "p", "Pip"),
        ("tell Ella's room it's bedtime", "It's bedtime.", "e", "Ella's room"),
    ],
)
def test_one_room(text, words, room, to):
    told = _asked(text)
    assert (told.words, told.rooms, told.to, told.unknown) == (words, (room,), to, False)


def test_somebody_with_no_room():
    assert _asked("tell Sam dinner is ready").unknown


@pytest.mark.parametrize("text", ["tell me a joke", "tell Ella a story", "call Sam", "tell the kitchen about dogs", "text everyone", "message Sam I'm late", "tell Nan I'm late", "what did you tell everyone", "tell us the news"])
def test_not_an_announcement(text):
    assert _asked(text) is None


def test_it_does_not_sound_as_if_the_assistant_were_leaving():
    assert as_said("I'm leaving in five minutes.", "Kitchen") == "A message from the Kitchen. I'm leaving in five minutes."
    assert as_said("Dinner's ready.", "Kitchen") == "Dinner's ready."


def test_quiet_time_goes_past_midnight():
    quiet = Quiet(time(19), time(7))
    assert [quiet.now(time(hour)) for hour in (18, 19, 23, 0, 6, 7)] == [False, True, True, True, True, False]
    assert not Quiet(time(7), time(7)).now(time(7))


def test_what_it_says_back():
    told = _asked("tell everyone dinner's ready")
    assert say_done(told, []) == "I've told everyone."
    assert say_done(told, ["Ella's room"]) == "I've told everyone, except in Ella's room, where it's quiet time."
    assert say_done(_asked("tell the kitchen hello there"), []) == "I've said it in the kitchen."


def test_a_light_is_not_spoken_to():
    rooms = {"Hall": "h", "Kitchen": "k"}
    assert asked("tell the hall light to go off", rooms) is None and asked("tell the kitchen lights to turn on", rooms) is None
    assert asked("tell the hall that dinner's ready", rooms).words == "Dinner's ready."
