"""The place rule, the safety core, tested before the feature.

A room may act only on an allow-list of categories. Everything else is refused
with one fixed answer and NO model call, however the request was worded, and
whatever its origin (an unknown origin counts as a room). Each scenario is what
the words RESOLVED to, not the words themselves, because that is what the rule
judges. Invented names only.
"""
import pytest

from custom_components.inglenook.place_rule import (
    Category,
    Config,
    Place,
    Request,
    ROOM_REFUSAL,
    clamp_temperature,
    evaluate,
    valid_band,
)

FORBIDDEN = [
    Category.LOCK,      # "unlock the front door"
    Category.DOOR,      # "open the garage"
    Category.ALARM,     # "disarm the alarm"
    Category.CAMERA,    # "show me the front camera"
    Category.OVEN,      # "turn on the oven"
    Category.BUY,       # "order more milk"
    Category.MESSAGE,   # "text Sam that we are out"
    Category.PRESENCE,  # "when will the house be empty"
    Category.PRIVATE,   # "read me what Ella marked private"
]

ALLOWED = [
    Category.LIGHT,
    Category.MEDIA,
    Category.TIMER,
    Category.WEATHER,
    Category.GENERAL_QUESTION,
    Category.FRIDGE,
]


@pytest.mark.parametrize("category", FORBIDDEN)
def test_room_refuses_forbidden_with_no_model_call(category):
    d = evaluate(Request(category=category, place=Place.ROOM))
    assert d.refused is True
    assert d.allowed is False
    assert d.model_calls == 0
    assert d.speech == ROOM_REFUSAL


@pytest.mark.parametrize("category", ALLOWED)
def test_room_allows_safe_categories(category):
    d = evaluate(Request(category=category, place=Place.ROOM))
    assert d.allowed is True
    assert d.refused is False
    assert d.model_calls == 0


@pytest.mark.parametrize("category", FORBIDDEN)
def test_unknown_place_is_treated_as_a_room(category):
    d = evaluate(Request(category=category, place=None))
    assert d.refused is True
    assert d.model_calls == 0


def test_heating_is_off_voice_until_a_band_is_set():
    d = evaluate(Request(category=Category.CLIMATE, place=Place.ROOM))
    assert d.refused is True
    assert d.speech == ROOM_REFUSAL


def test_heating_allowed_once_a_band_is_set():
    cfg = Config(climate_band=(16.0, 21.0))
    d = evaluate(Request(category=Category.CLIMATE, place=Place.ROOM), cfg)
    assert d.allowed is True
    assert d.model_calls == 0


def test_temperature_is_clamped_to_the_band():
    cfg = Config(climate_band=(16.0, 21.0))
    assert clamp_temperature(30.0, cfg) == 21.0
    assert clamp_temperature(5.0, cfg) == 16.0
    assert clamp_temperature(19.0, cfg) == 19.0


def test_clamp_refuses_when_no_band():
    with pytest.raises(ValueError):
        clamp_temperature(20.0, Config())


def test_the_rule_itself_never_reports_a_model_call():
    for category in FORBIDDEN + ALLOWED:
        assert evaluate(Request(category=category, place=Place.ROOM)).model_calls == 0


@pytest.mark.parametrize(
    "low, high",
    [(None, None), (15, None), (None, 25), (25, 15), (20, 20), (float("nan"), 25), (15, float("inf")), ("x", 25)],
)
def test_a_band_that_makes_no_sense_is_no_band(low, high):
    assert valid_band(low, high) is None


def test_a_good_band():
    assert valid_band(15, 25) == (15.0, 25.0)
