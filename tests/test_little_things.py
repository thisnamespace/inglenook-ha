"""What day a date falls on is worked out at home, never looked up."""
from datetime import date

import pytest

from custom_components.inglenook.little_things import little_thing

TUESDAY = date(2026, 12, 29)


@pytest.mark.parametrize("said, answer", [
    ("What date is it on Friday?", "It's Friday the 1st of January."),
    ("what's the date on Friday", "It's Friday the 1st of January."),
    ("what's the date tomorrow", "It's Wednesday the 30th of December."),
    ("what day is it tomorrow", "It's Wednesday the 30th of December."),
    ("what date is next Tuesday", "It's Tuesday the 5th of January."),
    ("what day is the 5th of January", "It's Tuesday the 5th of January."),
    ("what day of the week is the 5th of January", "It's Tuesday the 5th of January."),
    ("what's the date", "It's Tuesday the 29th of December."),
    ("what day is swimming", None), ("what date is this weekend", None), ("what day is the 31st of June", None),
    ("what date is the next general election", None),
])
def test_what_day_a_date_is(said, answer):
    assert little_thing(said, TUESDAY) == answer
