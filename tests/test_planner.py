"""The week on the family's screen. Invented people and events."""
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from custom_components.inglenook.day import Event
from custom_components.inglenook.planner import DAYS, items, shown, week

MONDAY = date(2027, 1, 11)
FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
PAGES = ("board.js", "stickers.js")


def _at(title, day=0, hour=17, hours=1):
    start = datetime(2027, 1, 11, hour) + timedelta(days=day)
    return Event(title, start, start + timedelta(hours=hours))


def _all_day(title, day=0, days=1):
    return Event(title, MONDAY + timedelta(days=day), MONDAY + timedelta(days=day + days))


def test_a_week_in_order():
    days = week(MONDAY, {"Ella": [_at("Swimming"), _at("PE kit", hour=8), _all_day("Mufti day")]}, [])
    assert len(days) == DAYS and days[0]["date"] == "2027-01-11"
    assert [(e["time"], e["title"]) for e in days[0]["events"]] == [
        (None, "Mufti day"), ("08:00", "PE kit"), ("17:00", "Swimming"),
    ]
    assert all(day["events"] == [] for day in days[1:])


def test_one_event_in_two_calendars_is_shown_once_with_both_names():
    (event,) = week(MONDAY, {"Ella": [_at("Party")], "Pip": [_at("party")]}, [])[0]["events"]
    assert event["who"] == ["Ella", "Pip"]


@pytest.mark.parametrize(
    "event", [_at("Flight to Rome"), _all_day("Half term", days=5), _all_day("Holiday"), _at("Cat sitter"), _at("Trip to Paris"), _at("Flight for the school trip"), _at("Year away trip")]
)
def test_nothing_that_says_the_house_will_be_empty(event):
    assert week(MONDAY, {"Family": [event]}, [])[0] == {"date": "2027-01-11", "events": [], "meals": []}


@pytest.mark.parametrize("title", ["Year 4 museum trip", "School trip", "Sign the trip slip", "Trip to the zoo with nursery"])
def test_a_school_trip_is_not_the_family_going_away(title):
    assert [e["title"] for e in week(MONDAY, {"Ella": [_at(title)]}, [])[0]["events"]] == [title]
    assert items([{"uid": "1", "summary": title}])


def test_meals_go_on_their_day():
    days = week(MONDAY, {}, [_all_day("Fish pie"), _at("Pasta", day=1), _all_day("Beans", day=9)])
    assert [day["meals"] for day in days[:3]] == [["Fish pie"], ["Pasta"], []]


def test_lists_leave_out_trips_and_anything_that_cannot_be_ticked():
    found = [{"uid": "1", "summary": "Bins"}, {"uid": "2", "summary": "Book the airport taxi"}, {"summary": "No id"}, {"uid": "4", "summary": ""}]
    assert items(found) == [{"uid": "1", "text": "Bins"}]


def test_titles_are_one_tidy_line():
    assert shown("Tea\n\tat  Nell\u2019s\u202e") == "Tea at Nell\u2019s"
    assert len(shown("word " * 40)) <= 61


# --- the page ---------------------------------------------------------------

@pytest.mark.parametrize("name", PAGES)
def test_the_page_never_draws_words_as_markup(name):
    """A calendar invitation can be written by anyone."""
    page = (FOLDER / "screen" / name).read_text()
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\b|new Function|setHTML", page)


def test_the_page_flattens_lists_all_the_way_down():
    """Anything missed is drawn as "[object HTMLElement]"."""
    assert "children.flat(Infinity)" in (FOLDER / "screen/board.js").read_text()


@pytest.mark.parametrize("name", PAGES)
def test_the_page_loads_nothing_from_the_internet(name):
    """The one thing it may fetch for itself is another of our own files, from beside it."""
    page = (FOLDER / "screen" / name).read_text().replace("http://www.w3.org/2000/svg", "")
    page = re.sub(r"\bimport\(`\./[a-z]+\.js\$\{\w+\}`\)", "", page)
    assert not re.search(r"https?:|//[a-z]+\.|import\(|\bfetch\b|XMLHttp", page)


def test_nothing_that_talks_to_a_model_can_see_it():
    for name in ("brain.py", "follow_ups.py"):
        assert not re.search(r"planner|board|household|pins", (FOLDER / name).read_text())


def test_a_party_that_runs_past_midnight_is_still_on():
    party = Event("Party", datetime(2027, 1, 11, 22), datetime(2027, 1, 12, 1))
    over = Event("Film", datetime(2027, 1, 11, 20), datetime(2027, 1, 11, 22))
    (first, *_) = week(date(2027, 1, 12), {"Family": [party, over]}, [])
    assert [(each["time"], each["title"]) for each in first["events"]] == [("to 01:00", "Party")]


def test_a_very_long_word_is_cut_and_not_dropped():
    long = "Dr Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogochuchaf at ten"
    assert shown(long).startswith("Dr Llanfairpwll")


def test_an_item_with_nothing_to_read_is_left_out():
    assert items([{"uid": "1", "summary": "\u200b"}, {"uid": "2", "summary": "Milk"}]) == [{"uid": "2", "text": "Milk"}]
