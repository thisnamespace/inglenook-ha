"""What a phone may ask to be pinned to a screen, before any picture is opened."""
from datetime import date, timedelta
from uuid import UUID

import pytest

from custom_components.inglenook import pin_rules as rules

TODAY = date(2027, 1, 5)
ITS = "pin-0f9d2c4b-7a61-4d3e-8b5c-1e2f3a4b5c6d"
SCREENS = ("kitchen", "hall")
FLAG_AND_FAMILY = "\U0001f468\u200d\U0001f469\u200d\U0001f467"


def _put(**more):
    body = {"id": ITS, "title": "Swimming gala", "until": "2027-01-14", "screens": ["kitchen"], **more}
    return rules.a_put({key: value for key, value in body.items() if value is not ...}, SCREENS, TODAY)


def _why(**more):
    with pytest.raises(rules.CannotPin) as found:
        _put(**more)
    return found.value.why


def test_what_it_asks_for():
    its = _put()
    assert (its.id, its.title, its.until, its.screens) == (ITS, "Swimming gala", "2027-01-14", ("kitchen",))
    bare = _put(title=..., until=...)
    assert bare.title == "" and bare.until is None
    assert _put(screens=["hall", "kitchen"]) and _put(title="  Tidy \n me\x07 ").title == "Tidy me"


@pytest.mark.parametrize("its", [None, 7, "", "pin-", ITS.upper(), ITS[4:], f"{ITS} ", f"{ITS}\n", "pin-../../secrets", "pin-0f9d2c4b7a614d3e8b5c1e2f3a4b5c6d"])
def test_an_id_that_is_not_one(its):
    assert not rules.is_an_id(its) and _why(id=its) == "not_clear"


def test_a_title_is_as_long_as_it_looks():
    assert _put(title="x" * 40).title == "x" * 40
    assert _why(title="x" * 41) == _why(title=7) == "not_clear"
    # The phone counts what somebody sees, and one of these is made of five
    assert _put(title=FLAG_AND_FAMILY * 40)
    assert _why(title=FLAG_AND_FAMILY * 41) == "not_clear"
    assert _why(title="e" + "\u0301" * 5000) == "not_clear"


@pytest.mark.parametrize("until, fine", [
    ("2027-01-05", True), ("2027-01-04", False), ((TODAY + timedelta(366)).isoformat(), True), ((TODAY + timedelta(367)).isoformat(), False),
    ("20270114", False), ("2027-W02-4", False), ("2027-02-30", False), ("2027-01-14T10:00:00Z", False), ("", False), (20270114, False), (True, False),
])
def test_the_last_day(until, fine):
    assert _put(until=until).until == until if fine else _why(until=until) == "not_clear"


def test_only_screens_that_are_there():
    assert _why(screens=["attic"]) == _why(screens=[]) == _why(screens="kitchen") == _why(screens=[["kitchen"]]) == _why(screens=["kitchen", "kitchen"]) == "not_clear"
    # On one of them and not the other isn't what was asked for, and the phone would say it was up
    assert _why(screens=["kitchen", "attic"]) == "not_allowed"


def test_with_none_named():
    assert rules.a_put({"id": ITS}, ("kitchen",), TODAY).screens == ("kitchen",)
    for there in (SCREENS, ()):  # it can't be told which, or there are none
        with pytest.raises(rules.CannotPin) as found:
            rules.a_put({"id": ITS}, there, TODAY)
        assert found.value.why == "not_clear"


def test_it_is_over_the_day_after():
    assert not rules.is_over("2027-01-05", TODAY) and rules.is_over("2027-01-04", TODAY) and not rules.is_over(None, TODAY)


def test_the_next_to_come_down():
    assert rules.next_down(["2027-01-14", None, "2027-01-09"]) == date(2027, 1, 10)
    assert rules.next_down([None]) is None and rules.next_down([]) is None


def test_the_id_in_the_messages_both_sides_agreed_on():
    assert rules.is_an_id(ITS) and UUID(ITS.removeprefix("pin-"))
