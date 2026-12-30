"""What music somebody asked for. Every song, band and station is invented."""
import pytest

from custom_components.inglenook.music_words import (
    EPISODE, MUSIC, ONE, PLAYLIST, RADIO, SOMETHING, Wanted, asked_for, best, cannot_find, cannot_skip, marked_explicit, next_wanted, playing, reworded,
)

PLACES = ["Kitchen", "Study", "Lounge TV", "Lounge", "Ella's room"]


@pytest.mark.parametrize("said, wanted", [
    ("play Paper Boats by The Larks", Wanted(MUSIC, "paper boats", "the larks")),
    ("Can you play me Paper Boats, please?", Wanted(MUSIC, "paper boats")),
    ("play some jazz", Wanted(MUSIC, "jazz")),
    ("play some jazz in the study", Wanted(MUSIC, "jazz", where="study")),
    ("play songs by The Larks", Wanted(MUSIC, "the larks")),
    ("play some music by The Larks in Ella's room", Wanted(MUSIC, "the larks", where="ella's room")),
    ("play the album Tall Ships", Wanted(MUSIC, "tall ships")),
    ("put on some jazz", Wanted(MUSIC, "jazz")),
    ("play Harbour FM", Wanted(MUSIC, "harbour fm")),
    ("play the radio station Harbour FM", Wanted(MUSIC, "harbour fm")),
    ("play my cooking playlist", Wanted(PLAYLIST, "cooking")),
    ("play the playlist called Sunday lunch in the kitchen", Wanted(PLAYLIST, "sunday lunch", where="kitchen")),
    ("put on my playlist", Wanted(PLAYLIST)),
    ("put the radio on", Wanted(RADIO)),
    ("turn on the radio in the study", Wanted(RADIO, where="study")),
    ("play the radio", Wanted(RADIO)),
    ("play some music", Wanted(SOMETHING)),
    ("put some music on in the kitchen", Wanted(SOMETHING, where="kitchen")),
])
def test_what_was_asked_for(said, wanted):
    assert asked_for(said, PLACES) == wanted


@pytest.mark.parametrize("said", [
    "put on the lights", "put on the heating", "put the kettle on", "play it", "play with me", "let's play a game", "play the next one", "play hide and seek",
    "turn the radio off", "who sang Paper Boats", "what's playing", "stop the music", "turn on the lamp", "play", "",
])
def test_what_is_not_music(said):
    assert asked_for(said, PLACES) is None


def test_a_title_with_by_in_it():
    wanted = asked_for("play Stand by Me", PLACES)
    assert best(wanted, ["Stand Up", "Stand by Me"]) == (1, True)
    assert wanted.ways_to_ask() == ["stand me", "stand"]


@pytest.mark.parametrize("what, titles, found", [
    ("paper boats", ["Paper Boats Remix", "Paper Boats"], (1, True)),
    ("paper boats", ["Paper Boats (Live)"], (0, True)),
    ("cooking", ["Running", "Cooking playlist"], (1, True)),
    ("cooking", ["Sunday cooking"], (0, False)),
    ("harbour", ["Harbour Radio"], (0, True)),
    ("jazz", ["Rock", "Smooth Jazz", "Jazz at night"], (2, False)),
    ("jazz", ["Rock"], None),
    ("", ["Rock"], None),
])
def test_which_one_is_meant(what, titles, found):
    assert best(Wanted(MUSIC, what), titles) == found


@pytest.mark.parametrize("title, marked", [
    ("Rude Song (Explicit)", True), ("Rude Song [E]", True), ("Rude Song - Explicit Version", True), ("Rude Song \U0001F174", True), ("Rude Song [explicit lyrics]", True),
    ("Eleven", False), ("Song (Remastered)", False), ("Explicit Instructions for Bees", False),
])
def test_a_title_that_says_it_is_explicit(title, marked):
    assert marked_explicit(title) is marked


@pytest.mark.parametrize("said, asked", [
    ("next episode", (EPISODE, None)), ("play the next episode please", (EPISODE, None)), ("play the next one", (ONE, None)),
    ("play the next episode on the lounge TV", (EPISODE, "lounge tv")), ("watch the next episode", (EPISODE, None)),
    ("skip to the next episode", (EPISODE, None)), ("next", None), ("next song", None), ("when is the next episode", None), ("next step", None),
])
def test_the_next_episode(said, asked):
    assert next_wanted(said, PLACES) == asked


def test_home_assistants_own_words():
    assert reworded("turn off the radio please") == reworded("stop the radio") == "pause"
    assert reworded("play") == "resume" and reworded("play jazz") is None and reworded("turn off the lamp") is None


def test_what_it_says():
    assert playing("Paper Boats", None) == "Playing Paper Boats."
    assert playing("Paper Boats", "Study") == "Playing Paper Boats in the Study."
    assert playing("Paper Boats", "Ella's room") == "Playing Paper Boats in Ella's room."
    assert cannot_find(Wanted(MUSIC, "paper boats", "the larks")) == "I can't find paper boats by the larks to play here."
    assert cannot_find(Wanted(PLAYLIST, "cooking")) == "I can't find a playlist called cooking here."
    assert cannot_skip("Lounge TV") == "I can't skip to the next episode on the Lounge TV from here. You'll need its remote."
