"""The hooks under the framed board. Everyone here is invented."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.inglenook.day import Event
from custom_components.inglenook.planner import coming_up, week
from custom_components.inglenook.whos_home import Person, hooks

NOW = datetime(2027, 1, 11, 19, 30, tzinfo=timezone.utc)
TODAY = NOW.date()
FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"


def _at(hour, minute=0, day=TODAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def _person(name, at, signs_in=True, quiet=0):
    return Person(name, at, signs_in, NOW - timedelta(hours=quiet))


def _events(*events, name="Sam"):
    return week(TODAY, {name: list(events)}, [])[0]["events"]


@pytest.mark.parametrize("people", [
    [],
    [("Sam", "not_home", True), ("Jo", "Work", True)],
    [("Sam", "not_home", True), ("Ella", "home", False)],  # a child by themselves
    [("Sam", "unknown", True), ("Jo", "unavailable", True)],
    [("Sam", "", True)],
])
def test_an_empty_house_or_children_alone_is_never_shown(people):
    assert hooks([_person(*each) for each in people], [], NOW) == []


def test_home_out_and_not_sure():
    people = [_person("Jo", "home"), _person("Ella", "home", False), _person("Sam", "not_home"), _person("Pip", "School", False), _person("Gran", "unknown", False), _person("Max", "not_home", quiet=25)]
    assert [(each["name"], each["home"], each["where"], each["until"]) for each in hooks(people, [], NOW)] == [
        ("Jo", True, "Home", None), ("Ella", True, "Home", None), ("Sam", False, "Out", None), ("Pip", False, "School", None), ("Gran", None, "Not sure", None), ("Max", None, "Not sure", None),
    ]


@pytest.mark.parametrize("at, event, said", [
    ("not_home", Event("Book club", _at(19), _at(21)), ("Book club", "until about 21:00")),
    ("Village hall", Event("Book club", _at(19), _at(21)), ("Village hall", "until about 21:00")),
    ("not_home", Event("Book club", _at(20), _at(21)), ("Out", None)),  # it hasn't begun
    ("not_home", Event("Book club", _at(18), _at(19)), ("Out", None)),  # it's over
    ("not_home", Event("Bin day", TODAY, TODAY + timedelta(days=1)), ("Out", None)),
    ("not_home", Event("Night shift", _at(22, day=TODAY - timedelta(days=1)), _at(20)), ("Night shift", "until about 20:00")),
    ("home", Event("Book club", _at(19), _at(21)), ("Home", None)),  # a calendar is a plan, and not where they are
])
def test_the_calendar_only_says_why_and_until_when(at, event, said):
    kept = hooks([_person("Jo", "home"), _person("Sam", at)], _events(event), NOW)
    assert (kept[1]["where"], kept[1]["until"]) == said


def test_somebody_elses_calendar_says_nothing_about_them():
    kept = hooks([_person("Jo", "home"), _person("Sam", "not_home")], _events(Event("Book club", _at(19), _at(21)), name="Jo"), NOW)
    assert kept[1]["where"] == "Out"


def test_a_trip_is_never_the_reason():
    kept = hooks([_person("Jo", "home"), _person("Sam", "not_home")], _events(Event("Flight to Rome", _at(19), _at(22))), NOW)
    assert kept[1]["where"] == "Out"


def test_coming_up_is_after_this_week_and_only_what_happens_once():
    weekly = [Event("Swimming", _at(16, day=TODAY + timedelta(days=7 * n)), _at(17, day=TODAY + timedelta(days=7 * n))) for n in range(5)]
    def on(title, days):
        return Event(title, TODAY + timedelta(days=days), TODAY + timedelta(days=days + 1))
    found = coming_up(TODAY, {"Family": [*weekly, on("Half term", 30), on("Science fair", 7), on("Dentist", 6), on("Flight to Rome", 12)], "Pip": [on("Science fair", 7), on("Theatre", 9)]})
    assert found == [
        {"date": (TODAY + timedelta(days=days)).isoformat(), "title": title} for days, title in ((7, "Science fair"), (9, "Theatre"), (30, "Half term"))
    ]
    assert len(coming_up(TODAY, {"Family": [on(f"Thing {n}", 8 + n) for n in range(9)]})) == 5
    assert date.fromisoformat(found[0]["date"]) == TODAY + timedelta(days=7)


def test_no_ai_is_ever_told_whos_home():
    """Only the board has the hooks. Nothing that asks a model reads the board."""
    for file in FOLDER.glob("*.py"):
        if file.name not in ("board.py", "whos_home.py"):
            assert "whos_home" not in file.read_text(), file.name
    for name in ("brain.py", "conversation.py", "shield.py", "family.py", "pages.py"):
        assert "async_board" not in (FOLDER / name).read_text()
    for name in ("framed_picture.py", "season_picture.py", "picture.py", "image.py"):
        assert '"hooks"' not in (FOLDER / name).read_text(), "a picture stays up after somebody has gone out"


def test_the_framed_board_has_every_picture_it_asks_for():
    made = {each.stem for each in (FOLDER / "screen/framed").glob("*.webp")}
    assert made == {"rail", "post", "plank", "hook", "flower", "hibiscus", "heart", "star", *(f"bag-{n}" for n in range(5))}
    assert sum(each.stat().st_size for each in (FOLDER / "screen/framed").glob("*.webp")) < 150_000
