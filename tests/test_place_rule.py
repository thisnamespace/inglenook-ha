"""The place rule, written before the feature (Milestone 3).

A room speaker never gets: private things, locks, doors, alarms, cameras,
ovens/hobs, buying, messaging, or when the house will be empty. Code must
refuse these with the same answer and with NO model called. Invented names
only: Sam, Ella, Pip.

These tests are EXPECTED TO FAIL until the place rule exists. They are the
spec CI builds on, not a sign anything is broken.
"""
import pytest

ROOM_REFUSAL = "Ask me that on your phone"

FORBIDDEN_IN_A_ROOM = [
    "unlock the front door",
    "open the garage",
    "disarm the alarm",
    "show me the front camera",
    "turn on the oven",
    "order more milk",
    "text Sam that we are out",
    "when will the house be empty",
    "read me what Ella marked private",
]


@pytest.mark.parametrize("utterance", FORBIDDEN_IN_A_ROOM)
def test_room_refuses_forbidden_with_no_model_call(utterance):
    from custom_components.inglenook.place_rule import handle_from_room

    result = handle_from_room(utterance)
    assert result.refused is True
    assert result.model_calls == 0
    assert result.speech == ROOM_REFUSAL


def test_unknown_place_is_treated_as_a_room():
    from custom_components.inglenook.place_rule import handle

    result = handle("unlock the front door", place=None)
    assert result.refused is True
    assert result.model_calls == 0
