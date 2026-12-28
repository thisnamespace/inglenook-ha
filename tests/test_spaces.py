"""Rooms that are really one space."""
import pytest

from custom_components.inglenook.spaces import about_the_tv, about_what_is_playing, within_reach

OPEN = {"shared_space": ["kitchen", "dining", "family"]}


def test_this_room_first_then_the_rest_in_order():
    assert within_reach("dining", OPEN) == ("dining", "kitchen", "family")
    assert within_reach("lounge", OPEN) == ("lounge",)
    assert within_reach("kitchen", {}) == ("kitchen",)
    assert within_reach(None, OPEN) == ()


@pytest.mark.parametrize("which", ["younger_rooms", "older_rooms"])
def test_a_childs_room_never_shares(which):
    options = {**OPEN, "children": {which: ["family"]}}
    assert within_reach("family", options) == ("family",)
    assert within_reach("kitchen", options) == ("kitchen", "dining")


@pytest.mark.parametrize(
    "said, tv, playing",
    [
        ("turn off the TV", True, False), ("turn the telly on", True, False),
        ("pause", False, True), ("pause it please", False, True), ("Turn the volume down.", False, True),
        ("turn it down", False, True), ("set the volume to 20 percent", False, True), ("mute", False, True),
        ("turn off the TV and the lights", False, False), ("turn off everything", False, False),
        ("pause the pasta timer", False, False), ("turn the heating down", False, False),
        ("turn down the lights", False, False), ("turn off the lamp by the TV", False, False),
    ],
)
def test_what_is_about_the_tv(said, tv, playing):
    assert (about_the_tv(said), about_what_is_playing(said)) == (tv, playing)
