"""Asking for the TV. The apps here are invented, to show that no real one is needed."""
import re
from pathlib import Path

import pytest

from custom_components.inglenook.watch import (
    Asked,
    allowed_from_a_room,
    asked_for,
    films_like,
    matching,
    music_to_play,
    picked,
    spoken_list,
)

PLACES = ["Lounge TV", "Lounge", "Pips room"]
APPS = ["Zed iPlay", "Zed Sounds", "Moonflix", "Big Video+", "Channel 9", "TV"]


@pytest.mark.parametrize(
    "said, asked",
    [
        ("open Moonflix", Asked("open", "moonflix")),
        ("put Moonflix on", Asked("open", "moonflix")),
        ("put Moonflix on the TV", Asked("open", "moonflix", "tv", maybe=True)),
        ("can you open the Moonflix app on the lounge TV please", Asked("open", "the moonflix", "lounge tv")),
        ("switch to channel 9 in the lounge", Asked("open", "channel 9", "lounge")),
        ("I want to watch The Tin Robot", Asked("open", "the tin robot", None, True)),
        ("watch Up There", Asked("open", "up there", None, True)),
        ("play the film The Tin Robot", Asked("open", "the tin robot", None, True)),
        ("what can we watch", Asked("there")),
        ("what's on the telly", Asked("there", where="telly")),
        ("what apps are there on the lounge TV", Asked("there", where="lounge tv")),
        ("suggest a film", Asked("suggest")),
        ("I want to watch a film", Asked("suggest")),
        ("what films have we got", Asked("suggest")),
        ("pick a good family film for us tonight", Asked("suggest")),
        # Not the TV
        ("turn on the TV", None),
        ("turn on the lounge TV", None),
        ("what's on today", None),
        ("how tall is a giraffe", None),
        ("good morning", None),
    ],
)
def test_what_is_being_asked(said, asked):
    assert asked_for(said, PLACES) == asked


@pytest.mark.parametrize(
    "said, found",
    [
        ("moonflix", ["Moonflix"]), ("the moonflix", ["Moonflix"]), ("moon flix", ["Moonflix"]), ("iplay", ["Zed iPlay"]), ("zed", ["Zed iPlay", "Zed Sounds"]),
        ("big video", ["Big Video+"]), ("channel 9", ["Channel 9"]), ("nothing", []), ("x", []),
    ],
)
def test_finding_the_app(said, found):
    assert matching(said, APPS) == found


@pytest.mark.parametrize("app", ["Front door camera", "Doorbell", "App Store", "Shopping", "Photos", "Settings", "My Bank", "FaceTime"])
def test_what_a_room_never_opens(app):
    assert not allowed_from_a_room(app)


@pytest.mark.parametrize("app", APPS)
def test_what_it_may(app):
    assert allowed_from_a_room(app)


@pytest.mark.parametrize(
    "said, found",
    [
        ("the tin robot", ["The Tin Robot (2011)"]),
        ("tin robot", ["The Tin Robot (2011)"]),
        ("robot summer", ["Robot Summer"]),
        ("tin", ["The Tin Robot (2011)"]),
        ("the", []),
        ("something else", []),
    ],
)
def test_finding_a_film(said, found):
    assert films_like(said, ["The Tin Robot (2011)", "Robot Summer", "Up There"]) == found


@pytest.mark.parametrize(
    "said, chosen",
    [
        ("the second one", "Robot Summer"), ("the last one please", "Up There"), ("Up There", "Up There"),
        ("play the tin robot", "The Tin Robot (2011)"), ("let's watch up there then", "Up There"),
        # Two could be meant, or none
        ("robot", None), ("the fifth one", None), ("what's the weather", None), ("yes", None), ("", None),
    ],
)
def test_choosing_from_what_was_offered(said, chosen):
    assert picked(said, ["The Tin Robot (2011)", "Robot Summer", "Up There"]) == chosen


@pytest.mark.parametrize(
    "said, wanted",
    [("play some jazz in the lounge", ("jazz", "lounge")), ("play the wheels song", ("the wheels song", None)), ("stop", None)],
)
def test_music(said, wanted):
    assert music_to_play(said, PLACES) == wanted


def test_lists():
    assert spoken_list(["A"]) == "A"
    assert spoken_list(["A", "B", "C"], joiner="or") == "A, B or C"
    assert spoken_list(list("ABCDEFGH")) == "A, B, C, D, E, F and 2 more"


def test_no_service_is_named_in_the_code():
    """It works from what a home's TVs report, so there's nothing here to go out of
    date or to suit only one family."""
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    named = re.compile(r"netflix|iplayer|itvx|disney|prime ?video|spotify|plex|jellyfin|kodi|roku|channel 4|youtube", re.I)
    for file in [*folder.glob("*.py"), folder / "translations/en.json"]:
        if file.name != "permission.py":  # words for sorting questions
            assert not named.search(file.read_text()), file.name
