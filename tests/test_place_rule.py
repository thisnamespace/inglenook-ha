"""The heating limits, and the one answer a room gives. What a room may do is tested in
test_routing.py, and through a real Home Assistant in tests_ha."""
import pytest

from custom_components.inglenook.place_rule import Config, clamp_temperature, valid_band


def test_temperature_is_clamped_to_the_band():
    cfg = Config(climate_band=(16.0, 21.0))
    assert clamp_temperature(30.0, cfg) == 21.0
    assert clamp_temperature(5.0, cfg) == 16.0
    assert clamp_temperature(19.0, cfg) == 19.0


def test_clamp_refuses_when_no_band():
    with pytest.raises(ValueError):
        clamp_temperature(20.0, Config())


@pytest.mark.parametrize(
    "low, high",
    [(None, None), (15, None), (None, 25), (25, 15), (20, 20), (float("nan"), 25), (15, float("inf")), ("x", 25)],
)
def test_a_band_that_makes_no_sense_is_no_band(low, high):
    assert valid_band(low, high) is None


def test_a_good_band():
    assert valid_band(15, 25) == (15.0, 25.0)
