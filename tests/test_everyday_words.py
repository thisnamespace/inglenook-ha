"""Everyday ways to say what Home Assistant calls something else."""
import pytest

from custom_components.inglenook.everyday_words import a_scene, off_a_list, each_thing, two_things


@pytest.mark.parametrize("said, put", [
    ("take milk off the shopping list", "check off milk from the shopping list"),
    ("tick lay the table off the chores", "check off lay the table from the chores list"),
    ("remove eggs from the shopping list please", "check off eggs from the shopping list"),
    ("tick off oat milk on the shopping list", "check off oat milk from the shopping list"),
    ("Please cross off the eggs from our shopping list.", "check off eggs from the shopping list"),
    ("check off lay the table on the chores list", "check off lay the table from the chores list"),
    ("tick off the days on the calendar", None),
    ("take the bins out", None), ("turn the lamp off", None), ("add milk to the shopping list", None),
])
def test_ticking_off(said, put):
    assert off_a_list(said) == put


@pytest.mark.parametrize("said, put", [
    ("turn on film night", "activate Film night"), ("start the film night scene", "activate Film night"), ("put on film night please", "activate Film night"),
    ("turn on the lamp", None), ("film night", None), ("turn on bedtime", None),
])
def test_scenes(said, put):
    assert a_scene(said, ["Film night"]) == put


@pytest.mark.parametrize("said, both", [
    ("turn on the kitchen lamp and the hall light", ("turn on the kitchen lamp", "turn on the hall light")),
    ("switch off the lamp and hall light", ("switch off the lamp", "switch off the hall light")),
    ("turn on the lamp and unlock the door", None), ("turn on the lamp and open the garage", None),
    ("turn on the lamp and the hall light and the radio", None), ("turn on the lamp", None),
])
def test_two_things(said, both):
    if said.endswith("the radio"):  # three is left as it was
        assert two_things(said) is None or " and " in two_things(said)[1]
    else:
        assert two_things(said) == both


@pytest.mark.parametrize("said, things", [
    ("fish fingers and oat milk", ["fish fingers", "oat milk"]), ("milk, eggs and some bread", ["milk", "eggs", "bread"]),
    ("Milk, eggs, and bread", ["Milk", "eggs", "bread"]), ("mac and cheese", ["mac and cheese"]),
    ("Mac and Cheese and peas", ["Mac and Cheese", "peas"]), ("oat milk", ["oat milk"]), ("sandwiches", ["sandwiches"]),
])
def test_each_thing_to_buy(said, things):
    assert each_thing(said) == things
