"""What's special about the week. Every name here is invented."""
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from custom_components.inglenook.day import Event
from custom_components.inglenook.season import KINDS, easter, season, theme, whose_birthday

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
MONDAY = date(2027, 1, 11)


def _all_day(title, day):
    return Event(title, day, day + timedelta(days=1), all_day=True) if "all_day" in Event.__dataclass_fields__ else Event(title, day, day + timedelta(days=1))


@pytest.mark.parametrize("day", [date(2024, 3, 31), date(2025, 4, 20), date(2026, 4, 5), date(2027, 3, 28), date(2038, 4, 25), date(2285, 3, 22)])
def test_easter(day):
    assert easter(day.year) == day


def test_seasons_and_the_other_half_of_the_world():
    names = [season(date(2027, month, 1)) for month in range(1, 13)]
    assert names == ["winter"] * 2 + ["spring"] * 3 + ["summer"] * 3 + ["autumn"] * 3 + ["winter"]
    assert season(date(2027, 1, 1), south=True) == "summer" and season(date(2027, 4, 1), south=True) == "autumn"


@pytest.mark.parametrize("title, name", [
    ("Pip's birthday", "Pip"), ("Pip\u2019s 5th Birthday", "Pip"), ("Pip birthday!", "Pip"), ("Birthday: Pip", "Pip"), ("Happy birthday Pip", "Pip"), ("Gran's 70th bday", "Gran"), ("James' birthday", "James"),
    ("Birthday - Pip 5", "Pip"), ("Somebody with a very long name indeed's birthday", ""),
    ("Nell's birthday party", None), ("Buy a birthday card", None), ("Birthday", None), ("Pip's surprise birthday", None), ("Pip's birthday (don't tell him)", None), ("Pip's birthday present", None), ("Swimming", None),
])
def test_whose_birthday(title, name):
    assert whose_birthday(title) == name


def test_no_age_is_ever_shown():
    found = theme(MONDAY, {"Family": [_all_day("Pip's 5th birthday", date(2027, 1, 14))]})
    assert found == {"scene": "winter", "party": True, "title": "Pip\u2019s birthday week", "days": {"2027-01-14": {"kind": "birthday", "name": "Pip\u2019s birthday"}}}
    assert "5th" not in str(found)


def test_the_week_looks_ahead_and_not_back():
    birthday = {"Family": [_all_day("Pip's birthday", date(2027, 1, 14))]}
    assert [theme(date(2027, 1, day), birthday)["party"] for day in (7, 8, 14, 15)] == [False, True, True, False]


def test_a_birthday_comes_before_christmas_and_both_days_are_marked():
    found = theme(date(2027, 12, 20), {"Family": [_all_day("Sam's birthday", date(2027, 12, 22))]}, country="GB")
    assert (found["scene"], found["party"], found["title"]) == ("winter", True, "Sam\u2019s birthday week")
    assert [each["name"] for _, each in sorted(found["days"].items())] == ["Sam\u2019s birthday", "Christmas Eve", "Christmas Day", "Boxing Day"]


def test_two_birthdays():
    both = [_all_day("Sam's birthday", date(2027, 1, 12)), _all_day("Ella's birthday", date(2027, 1, 14))]
    assert theme(MONDAY, {"Family": both})["title"] == "A week of birthdays"
    twins = [_all_day("Sam's birthday", MONDAY), _all_day("Ella's birthday", MONDAY)]
    assert theme(MONDAY, {"Family": twins})["days"]["2027-01-11"]["name"] == "Birthdays"
    # The same one in two calendars is one
    assert theme(MONDAY, {"Mum": both[:1], "Dad": both[:1]})["title"] == "Sam\u2019s birthday week"


@pytest.mark.parametrize("first, country, scene, title, days", [
    (date(2027, 12, 20), "GB", "christmas", "Christmas week", ["Christmas Eve", "Christmas Day", "Boxing Day"]),
    (date(2027, 12, 20), "US", "christmas", "Christmas week", ["Christmas Eve", "Christmas Day"]),
    (date(2027, 3, 22), "GB", "easter", "Easter week", ["Good Friday", "Easter Sunday"]),
    (date(2027, 12, 27), "GB", "winter", "This week", ["New Year\u2019s Eve", "New Year\u2019s Day"]),
    (date(2027, 10, 30), "GB", "autumn", "This week", ["Halloween", "Bonfire Night"]), (date(2027, 10, 30), "FR", "autumn", "This week", ["Halloween"]),
    (date(2027, 6, 7), "GB", "summer", "This week", []),
])
def test_days_everybody_knows(first, country, scene, title, days):
    found = theme(first, {}, country=country)
    assert (found["scene"], found["title"], [each["name"] for _, each in sorted(found["days"].items())]) == (scene, title, days)


def test_each_home_picks_what_it_marks():
    birthday = {"Family": [_all_day("Sam's birthday", date(2027, 12, 22))]}
    assert theme(date(2027, 12, 20), birthday, ()) == {"scene": "winter", "party": False, "title": "This week", "days": {}}
    assert theme(date(2027, 12, 20), birthday, ("birthday",))["days"].keys() == {"2027-12-22"}


def test_an_appointment_isnt_a_birthday_and_a_trip_gives_nothing_away():
    at_two = Event("Pip's birthday", datetime(2027, 1, 14, 14), datetime(2027, 1, 14, 16))
    away = Event("Pip's holiday birthday", date(2027, 1, 14), date(2027, 1, 20))
    assert theme(MONDAY, {"Family": [at_two, away]})["days"] == {}


def test_there_is_a_picture_for_every_week_and_no_model_sees_it():
    made = {each.stem for each in (FOLDER / "screen/seasons").iterdir()}
    assert made == {"winter", "spring", "summer", "autumn", "christmas", "easter", "birthday"}
    for name in ("brain.py", "follow_ups.py"):
        assert "season" not in (FOLDER / name).read_text().replace("seasoning", "")
    assert len(KINDS) == 7


@pytest.mark.parametrize("title", ["Eid al-Fitr", "Diwali", "Hanukkah", "Lunar New Year", "Mothering Sunday", "Orthodox Easter", "St David\u2019s Day", "Pancake Day"])
def test_other_festivals_are_the_familys_to_put_in(title):
    """Their dates go by the moon or the country, so they're never guessed at."""
    on = {"Family": [_all_day(title, date(2027, 6, 9))]}
    found = theme(date(2027, 6, 7), on)
    assert found["days"] == {"2027-06-09": {"kind": "festival", "name": title}} and found["title"] == "This week"
    assert theme(date(2027, 6, 7), {})["days"] == {} == theme(date(2027, 6, 7), on, ("birthday",))["days"]
    assert theme(date(2027, 6, 7), {"Family": [_all_day(f"Buy food for {title}", date(2027, 6, 9))]})["days"] == {}
