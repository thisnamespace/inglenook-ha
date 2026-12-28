"""The day ahead in words. Invented events only."""
import ast
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from custom_components.inglenook.day import Event, Household, Weather, day_report, parse_events

NOW = datetime(2030, 1, 7, 7, 30)  # a Monday


def at(title, hour, minute=0, hours=1, day=7):
    start = datetime(2030, 1, day, hour, minute)
    return Event(title, start, start + timedelta(hours=hours))


def all_day(title, days=1):
    return Event(title, date(2030, 1, 7), date(2030, 1, 7) + timedelta(days=days))


def report(*events, **kwargs):
    return day_report(Household(events=list(events), has_calendars=True), NOW, **kwargs)


def test_a_whole_morning():
    household = Household(
        weather=Weather("cloudy", 4.2, "rainy", 8, 1, 70),
        events=[at("Football practice", 16, 15), at("Dentist", 10), all_day("Pip's birthday")],
        has_calendars=True,
        lists={"Shopping list": ["Milk", "Eggs"], "Chores": []},
    )
    said = day_report(household, NOW, greeting=True)
    assert "orning" in said.split(".")[0]
    assert said.endswith(
        "It's Monday the 7th of January. It's 4 degrees outside and cloudy. Today looks rainy, "
        "with a high of 8. Rain is likely, so take a coat. 3 things today: Pip's birthday all day, "
        "Dentist at 10 am and Football practice at 4:15 pm. Shopping list: Milk and Eggs."
    )


def test_tomorrow():
    household = Household(
        weather=Weather("cloudy", 4, "sunny", 9, 2, 10), events=[at("Dentist", 12, day=8)], has_calendars=True
    )
    assert day_report(household, NOW, tomorrow=True) == (
        "Tomorrow looks sunny, with a high of 9 and a low of 2. One thing tomorrow: Dentist at midday."
    )


def test_a_free_day_and_one_that_could_not_be_read_sound_different():
    assert report() == "There's nothing in the calendar today."
    failed = day_report(Household(events=None, has_calendars=True), NOW)
    assert failed == "I couldn't check the calendar."
    assert day_report(Household(lists={"Chores": None}), NOW) == "I couldn't check Chores."


@pytest.mark.parametrize(
    "event",
    [
        at("Flight to Rome", 9),
        at("Drop keys with house sitter", 9),
        at("Dog to kennels", 9),
        all_day("Holiday"),
        all_day("Lake District", days=4),
        all_day("Camping with Ella"),
        at("Hotel check-in", 15),
    ],
)
def test_what_says_the_house_is_empty_is_never_read_out(event):
    # And "nothing on" isn't said either, because it isn't true
    assert report(event) == "I have nothing for today."
    assert report(event, at("Dentist", 10)) == "One thing today: Dentist at 10 am."


def test_what_is_over_is_not_read_out():
    assert report(at("Early run", 5), at("Dentist", 10)) == "One thing today: Dentist at 10 am."


def test_the_same_event_in_two_calendars_is_said_once():
    assert report(at("Dentist", 10), at("dentist", 10)) == "One thing today: Dentist at 10 am."


def test_a_busy_day_is_cut_short():
    assert report(*(at(f"Lesson {n}", 8 + n) for n in range(9))).endswith("Lesson 5 at 1 pm and 3 more.")


def test_only_the_title_and_times_are_taken_from_an_event():
    (event,) = parse_events(
        [{"start": "2030-01-07", "end": "2030-01-08", "summary": "🎂 Party!", "location": "12 Larkfield", "description": "x"}],
        as_local=lambda when: when,
    )
    assert event == all_day("🎂 Party!")
    assert report(event) == "One thing today: Party all day."


def test_what_goes_to_a_model_cannot_reach_the_household():
    """Rule: calendars, lists and weather are never sent. The code that talks to
    the model must not import the code that reads or words them."""
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    for sender in ("brain.py", "follow_ups.py", "shield.py"):
        tree = ast.parse((folder / sender).read_text())
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not imported & {"day", "household", "conversation"}, sender


def test_last_nights_party_is_not_tomorrows():
    from datetime import datetime, timedelta

    from custom_components.inglenook.day import Event, Household, day_report

    now = datetime(2027, 1, 12, 20, 0)
    party = Event("Party", now.replace(hour=22), now.replace(hour=1) + timedelta(1))
    school = Event("School", now.replace(hour=9) + timedelta(1), now.replace(hour=15) + timedelta(1))
    home = Household(events=[party, school], has_calendars=True)
    assert "One thing tomorrow: School at 9 am." in day_report(home, now, tomorrow=True)
    late = now.replace(hour=0, minute=30) + timedelta(1)
    assert "2 things today: Party until 1 am and School at 9 am." in day_report(home, late)


@pytest.mark.parametrize("title, away", [
    ("Take away night", False), ("Takeaway", False), ("Bank holiday", False), ("Trip to the dentist", False), ("Holiday club", False),
    ("Put the washing away", False), ("Holiday", True), ("Trip to Spain", True), ("Weekend away", True), ("Holiday club then flight to Rome", True),
])
def test_what_says_the_house_is_empty(title, away):
    from custom_components.inglenook.day import says_the_house_is_empty

    assert says_the_house_is_empty(title) is away
