"""The family's own questions. Invented people and events."""
import ast
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from custom_components.inglenook import family
from custom_components.inglenook.day import Event
from custom_components.inglenook.family import COUNT, DAYS, LIST, MEALS, PRIVATE, WHEN, asked, days_in, plain
from custom_components.inglenook.little_things import little_thing

MONDAY = date(2027, 1, 11)
NOW = datetime(2027, 1, 11, 9)
NAMES, LISTS = ("Ella", "Pip"), ("Chores", "Shopping list", "Packing")


def _ask(said, **more):
    return asked(said, MONDAY, names=NAMES, lists=LISTS, **more)


def _at(title, day=0, hour=17, minute=0):
    start = datetime(2027, 1, 11, hour, minute) + timedelta(days=day)
    return Event(title, start, start + timedelta(hours=1))


def _all_day(title, day=0, days=1):
    return Event(title, MONDAY + timedelta(days=day), MONDAY + timedelta(days=day + days))


@pytest.mark.parametrize("said, first, last", [
    ("today", 0, 0), ("tonight", 0, 0), ("tomorrow morning", 1, 1), ("the day after tomorrow", 2, 2),
    ("Thursday", 3, 3), ("on friday night", 4, 4), ("monday", 0, 0), ("next monday", 7, 7),
    ("this weekend", 5, 6), ("the weekend", 5, 6), ("next weekend", 12, 13), ("this week", 0, 6), ("next week", 7, 13),
    ("the week ahead", 0, 6), ("the 14th", 3, 3), ("the 5th", 25, 25), ("20 january", 9, 9), ("march the 1st", 49, 49),
])
def test_the_days_meant(said, first, last):
    found = days_in(plain(said), MONDAY)
    assert (found.first, found.last) == (MONDAY + timedelta(first), MONDAY + timedelta(last))


def test_on_a_sunday():
    sunday = MONDAY + timedelta(6)
    assert days_in("this weekend", sunday).first == sunday
    assert days_in("next week", sunday).first == sunday + timedelta(1)


@pytest.mark.parametrize("said, what", [
    ("what's for dinner", MEALS), ("What are we having for tea tomorrow?", MEALS), ("what's for lunch on Thursday", MEALS),
    ("what's on the meal plan", MEALS), ("what are we eating tonight", MEALS), ("read me the menu", MEALS),
    ("what chores are there", LIST), ("are there any jobs left", LIST), ("what are the chores", LIST), ("what needs doing", LIST),
    ("what's on the shopping list", LIST), ("what do we need from the shop", LIST), ("read out the packing list", LIST),
    ("is milk on the shopping list", LIST), ("what's on the Christmas list", LIST),
    ("what's happening on Thursday", DAYS), ("what's on this weekend", DAYS), ("anything on Friday", DAYS), ("are we free on Saturday", DAYS),
    ("what are we doing next week", DAYS), ("what's in the diary", DAYS), ("what's in the calendar for tomorrow", DAYS),
    ("what has Ella got on Thursday", DAYS), ("what's Pip doing tomorrow", DAYS), ("what's Ella's calendar like", DAYS),
    ("when is Ella's swimming", WHEN), ("what time is Pip's dentist", WHEN), ("is it bin day tomorrow", WHEN),
    ("when are the bins", WHEN), ("has Ella got swimming today", WHEN), ("do we have football on Saturday", WHEN),
    ("how many sleeps until Ella's birthday", COUNT), ("how many days until Christmas", COUNT),
    ("where is Mum", PRIVATE), ("where's Ella", PRIVATE), ("is Pip home", PRIVATE), ("when are we on holiday", PRIVATE),
    ("are we away next week", PRIVATE), ("what's the wifi password", PRIVATE), ("what did Ella ask you earlier", PRIVATE),
    ("what time is our flight", PRIVATE), ("are the neighbours away next week", PRIVATE), ("is anyone home", PRIVATE),
])
def test_what_each_asks(said, what):
    found = _ask(said)
    assert found and found.what == what and (found.sure or "Christmas" in said)


@pytest.mark.parametrize("said", [
    "how tall is a giraffe", "what is tea", "what's tea made of", "what should we have for dinner", "what can I cook for tea",
    "where is Paris", "what's on Netflix", "find me a recipe for fish pie", "what does Thursday mean", "tell me a joke",
    "add milk to the shopping list", "what's the capital of France", "turn on the lamp", "what's on the back of a pound coin",
    "why is the sky blue", "who is the king", "set a timer for the pasta", "what's the weather on Thursday", "play some music",
    "what's the best book for Ella", "what's a menu",
])
def test_the_wide_world_is_left_alone(said):
    assert _ask(said) is None


@pytest.mark.parametrize("said", ["when is the next Olympics", "is it going to rain tomorrow", "what time is sunset", "when is Diwali", "is there football on tonight"])
def test_not_sure_so_it_looks_first_and_then_lets_go(said):
    found = _ask(said)
    assert found.what == WHEN and not found.sure
    assert family.say_when(found, [("Ella", _at("Swimming"))], NOW) is None


def test_after_the_day_another_day_carries_on():
    assert _ask("and Friday?") is None
    assert _ask("and Friday?", just_asked=True).days.first == MONDAY + timedelta(4)
    assert _ask("what about the weekend", just_asked=True).what == DAYS


def test_meals():
    meals = [_all_day("Fish pie"), _all_day("Pasta", 1), _all_day("Holiday snacks", 2)]
    assert family.say_meals(_ask("what's for dinner"), meals) == "Today it's Fish pie."
    assert family.say_meals(_ask("what's for tea tomorrow"), meals) == "Tomorrow it's Pasta."
    assert family.say_meals(_ask("what's for tea on Friday"), meals) == "There's no meal planned on Friday the 15th."
    assert family.say_meals(_ask("what's on the meal plan"), meals) == "Monday: Fish pie. Tuesday: Pasta."
    assert family.say_meals(_ask("what's for dinner"), None) == "I couldn't check the meal plan."


def test_lists():
    lists = {"Chores": ["Feed the cat"], "Shopping list": ["Oat milk", "Bread", "Travel adaptor"], "Packing": []}
    none = {"chores": [], "shopping": []}
    assert family.say_list(_ask("what chores are there"), lists, none) == "Chores: Feed the cat."
    assert family.say_list(_ask("what's on the shopping list"), lists, none) == "Shopping list: Oat milk and Bread."
    assert family.say_list(_ask("is milk on the shopping list"), lists, none) == "Yes, Oat milk is on there."
    assert family.say_list(_ask("are eggs on the shopping list"), lists, none) == "No, I can't see eggs on there."
    assert family.say_list(_ask("what's on the packing list"), lists, none) == "There's nothing on Packing."
    assert "can't see a christmas list" in family.say_list(_ask("what's on the Christmas list"), lists, none)
    # A list the home said holds the chores, whatever it's called
    assert family.say_list(_ask("what chores are there"), {"Jobs jar": ["Hoover"]}, {"chores": ["Jobs jar"], "shopping": []}) == "Jobs jar: Hoover."
    assert "couldn't check" in family.say_list(_ask("what chores are there"), {"Chores": None}, none)


EVENTS = [
    ("Ella", _at("Swimming", 3)), ("Pip", _at("Swimming", 3)), ("Pip", _at("Dentist, with Dad", 1, 15, 45)),
    ("Everyone", _all_day("Bins: recycling", 2)), ("Everyone", _at("Flight to Rome", 5)), ("Everyone", _all_day("Ella's birthday", 20)),
    ("Ella", _at("Old lesson", 0, 7)),
]


@pytest.mark.parametrize("said, answer", [
    ("what's on Thursday", "On Thursday the 14th: Swimming at 5 pm."),
    ("what's on this week", "Monday: Old lesson at 7 am. Tuesday: Dentist, with Dad at 3:45 pm. Wednesday: Bins recycling all day. Thursday: Swimming at 5 pm."),
    ("what's on Friday", "There's nothing in the calendar on Friday the 15th."),
    ("what's Pip doing tomorrow", "Tomorrow for Pip: Dentist, with Dad at 3:45 pm."),
    ("what's Ella doing tomorrow", "There's nothing in the calendar for Ella tomorrow."),
    ("what's on Saturday", "I have nothing on Saturday the 16th."),  # a flight, and it doesn't say so
])
def test_days(said, answer):
    assert family.say_days(_ask(said), EVENTS) == answer


@pytest.mark.parametrize("said, answer", [
    ("when is Ella's swimming", "Swimming is on Thursday the 14th, at 5 pm."),
    ("what time is Pip's dentist", "Dentist, with Dad is tomorrow, at 3:45 pm."),
    ("is it bin day tomorrow", "I can't see bin day in the calendar tomorrow."),
    ("is it bin day on Wednesday", "Bins recycling is on Wednesday the 13th."),
    ("when's Ella's football", "I can't see ella's football in the calendar."),
    ("how many sleeps until Ella's birthday", "It's 20 days until Ella's birthday."),
    ("when is swimming", "Swimming is on Thursday the 14th, at 5 pm."),
    ("when is the old lesson", None),  # it's over
])
def test_when(said, answer):
    said = family.say_when(_ask(said), EVENTS, NOW)
    assert (said.casefold() if said else said) == (answer.casefold() if answer else answer)


def test_a_trip_is_found_and_not_told():
    assert family.say_when(_ask("when is the flight to Rome"), EVENTS, NOW) is family.GIVES_AWAY


def test_a_calendar_that_cannot_be_read_is_said():
    assert "couldn't check" in family.say_days(_ask("what's on Thursday"), None)
    assert "couldn't check" in family.say_when(_ask("when is Ella's swimming"), None, NOW)


def test_counting_to_a_day_everyone_knows():
    day = family.fixed_day("christmas", MONDAY)
    assert family.say_count(day, MONDAY, "christmas", False) == "It's 348 days until Christmas."
    assert family.say_count(day, MONDAY, "christmas", True) == "It's 49 weeks and 5 days until Christmas."
    assert family.fixed_day("the 5th of march", MONDAY) == date(2027, 3, 5)
    assert family.fixed_day("the olympics", MONDAY) is None


@pytest.mark.parametrize("said, answer", [
    ("what day is it", "It's Monday the 11th of January."), ("what's the date today", "It's Monday the 11th of January."),
    ("what's 15 percent of 60", "That's 9."), ("what's 15% of 60", "That's 9."), ("what is 7 times 8", "That's 56."),
    ("what's seven times eight", "That's 56."), ("what's 10 divided by 4", "That's 2.5."), ("what's 10 divided by 3", "That's about 3.33."),
    ("what's 5 minus 8", "That's -3."), ("what's 1200 plus 34", "That's 1,234."), ("what's 6 divided by 0", "You can't divide by nothing."),
    ("what day is Christmas", None), ("what's 5", None), ("times tables", None), ("what is love plus one", None),
])
def test_little_things(said, answer):
    assert little_thing(said, MONDAY) == answer


def test_a_coin_and_a_dice():
    assert {little_thing("flip a coin", MONDAY) for _ in range(60)} == {"It's heads.", "It's tails."}
    assert {little_thing("roll a dice", MONDAY) for _ in range(200)} == {f"It's a {n}." for n in range(1, 7)}


def test_what_sends_questions_cannot_reach_the_calendar():
    folder = Path(__file__).parents[1] / "custom_components/inglenook"
    for file in ("brain.py", "follow_ups.py", "shield.py", "permission.py", "recipes.py"):
        tree = ast.parse((folder / file).read_text())
        assert not {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} & {"family", "day", "household"}, file


@pytest.mark.parametrize("said", ["what's on the 31st of June", "what's for dinner on the 30th of February", "what's on the 45th"])
def test_a_date_that_never_comes(said):
    assert _ask(said).what == "no_such_day"


@pytest.mark.parametrize("said, what", [
    ("is there anything on the calendar", "days"), ("do we have anything on the 1st of January", "days"), ("is football on the TV", None),
    ("are the lights on the tree", None), ("is milk on the shopping list", "list"), ("is milk on the shopping", "list"),
])
def test_only_a_list_the_home_has_is_a_list(said, what):
    found = _ask(said)
    assert (found and found.what) == what or what is None and found.what != "list"


def test_who_has_swimming():
    from custom_components.inglenook.family import say_who

    events = [("Ella", _at("Swimming lesson")), ("Family", _at("Swimming lesson")), ("Pip", _at("Football", 1)), ("Pip", _at("Swimming trip", 2))]
    assert say_who(_ask("who has swimming today"), events, ["ella", "pip"]) == "Today: Swimming lesson at 5 pm, on Ella's and the Family calendars."
    assert say_who(_ask("who's got football on Tuesday"), events, ["ella", "pip"]).endswith("Football at 5 pm, on Pip's calendar.")
    assert say_who(_ask("who has swimming on Wednesday"), events) is None  # that would say who's away
    assert say_who(_ask("who has won today"), events) is None  # not ours, so it carries on
    assert _ask("who is the prime minister") is None


def test_what_day_is_christmas():
    from custom_components.inglenook.family import fixed_day, say_which_day

    today = date(2026, 12, 1)
    assert say_which_day(fixed_day("christmas", today), today, "christmas") == "Christmas is on Friday the 25th of December."
