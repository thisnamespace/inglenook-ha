"""Asking to see a camera, and the privacy levels. Names are invented."""
import pytest

from custom_components.inglenook.cameras import asked_to_hide, asked_to_see, no_picture, showing
from custom_components.inglenook.controls import CONTROLS, DEFAULT_CONTROLS, QUESTIONS, WEB_SEARCH
from custom_components.inglenook.levels import BALANCED, LEVELS, OPEN, PRIVATE

CAMERAS = {"Baby monitor": "camera.cot", "Front door camera": "camera.front", "Pip's room": "camera.cot", "The nursery": "camera.cot"}


@pytest.mark.parametrize(
    "said, camera",
    [
        ("show me the baby monitor", "camera.cot"),
        ("can you show the baby monitor on the screen please", "camera.cot"),
        ("can I see the baby camera", "camera.cot"),
        ("look in on Pip's room", "camera.cot"),
        ("check on the nursery", "camera.cot"),
        ("show me the front door", "camera.front"),
        ("show me the garden camera", None),
        ("show me a picture of a giraffe", None),
        # The whole sentence, or nothing
        ("show me the baby monitor and unlock the front door", None),
        ("open the front door", None),
        ("unlock the front door camera", None),
        ("turn off the baby monitor", None),
        ("is there anyone at the front door", None),
        ("what can you see on the baby monitor", None),
    ],
)
def test_what_was_asked_for(said, camera):
    assert asked_to_see(said, CAMERAS) == camera


def test_two_that_could_be_meant_is_neither():
    assert asked_to_see("show me the garden", {"Garden camera": "camera.a", "Garden cam": "camera.b"}) is None


@pytest.mark.parametrize("said, yes", [("hide the baby monitor", True), ("close the camera", True), ("stop showing the picture", True), ("close the garage", False), ("stop", False)])
def test_putting_it_away(said, yes):
    assert asked_to_hide(said, CAMERAS) is yes


def test_what_it_says():
    assert showing("Baby monitor", 1) == "Here's the Baby monitor. It'll close in 1 minute."
    assert "check yourself" in no_picture("Baby monitor")


# --- levels -----------------------------------------------------------------

def test_the_private_level_sends_nothing_to_an_ai():
    boxes, _ = LEVELS[PRIVATE]
    assert not boxes & {QUESTIONS, WEB_SEARCH}


def test_each_level_adds_to_the_one_before():
    private, balanced, everything = (LEVELS[level][0] for level in (PRIVATE, BALANCED, OPEN))
    assert private < balanced < everything
    assert DEFAULT_CONTROLS <= balanced and WEB_SEARCH not in balanced
    assert set(CONTROLS) <= everything
