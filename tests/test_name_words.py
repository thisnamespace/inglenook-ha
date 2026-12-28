"""Finding names in what rooms and calendars are called."""
import pytest

from custom_components.inglenook.name_words import from_a_calendar, from_a_room


@pytest.mark.parametrize("room, name", [
    ("Pip's bedroom", "Pip"), ("Pips room", "Pip"), ("Ella\u2019s Room", "Ella"), ("James' room", "Jame"),
    ("Kids room", None), ("Kid's room", None), ("Living room", None), ("Kitchen", None), ("Guest's bedroom", None), ("Boys room", None),
])
def test_rooms(room, name):
    assert from_a_room(room) == name


@pytest.mark.parametrize("calendar, name", [
    ("Ella", "Ella"), ("Pip's clubs", "Pip"), ("Everyone", None), ("Dinners", None), ("Dinner", None), ("Holidays in United Kingdom", None),
    ("Birthdays", None), ("2027", None),
])
def test_calendars(calendar, name):
    assert from_a_calendar(calendar) == name
