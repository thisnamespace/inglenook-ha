"""Everyday ways to ask for a timer."""
import pytest

from custom_components.inglenook.timer_words import reworded


@pytest.mark.parametrize(
    "said, put",
    [
        ("Set a pasta timer for 5 minutes", "set a timer named pasta for 5 minutes"),
        ("start an egg timer for four mins please", "set a timer named egg for four minutes"),
        ("set a timer for the fish pie for 1 hour and 10 minutes", "set a timer named fish pie for 1 hour and 10 minutes"),
        ("can you set a timer for ten minutes for the potatoes", "set a timer named potatoes for ten minutes"),
        # Ones it knows already, and ones that aren't a timer at all
        ("set a timer for 5 minutes", None), ("set a 5 minute timer for pasta", None),
        ("set a five minute timer for 5 minutes", None), ("cancel the pasta timer", None),
        ("set the heating for 5 minutes", None),
        ("set a pasta timer for 5 minutes and unlock the front door", None),
    ],
)
def test_reworded(said, put):
    assert reworded(said) == put
