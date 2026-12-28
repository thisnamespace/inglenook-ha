"""Times as people say them. It's 8 on a Tuesday evening in January."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.inglenook.clock_words import next_time, settle, spoken, spoken_repeat, the_whole, tidy

LONDON = ZoneInfo("Europe/London")
NOW = datetime(2027, 1, 12, 20, 0, tzinfo=LONDON)


def _said(text, *, alarm=False, waking=False, now=NOW):
    said = the_whole(tidy(text), now)
    at = said and settle(said, now, waking=waking, alarm=alarm)
    return at and (spoken_repeat(at, said.days) if said.days else spoken(at, now))


@pytest.mark.parametrize(
    "text, means",
    [
        ("at 9", "at 9 this evening"),
        ("at 7", "at 7 tomorrow morning"),
        ("at 3", "at 3 tomorrow afternoon"),
        ("at half nine", "at 9:30 this evening"),
        ("at half past 9", "at 9:30 this evening"),
        ("at quarter to ten", "at 9:45 this evening"),
        ("at ten past nine", "at 9:10 this evening"),
        ("at twenty five to one", "at 12:35 tomorrow afternoon"),
        ("at 9.15", "at 9:15 this evening"),
        ("at 9:15 p.m.", "at 9:15 this evening"),
        ("at nine thirty", "at 9:30 this evening"),
        ("at 7 a.m.", "at 7 tomorrow morning"),
        ("at 21:30", "at 9:30 this evening"),
        ("at 07:15", "at 7:15 tomorrow morning"),
        ("tomorrow at 3", "at 3 tomorrow afternoon"),
        ("tomorrow morning", "at 9 tomorrow morning"),
        ("on Thursday at 10", "at 10 on Thursday morning"),
        ("on Tuesday", "at 9 on Tuesday the 19th of January, in the morning"),
        ("on the 5th of February at 10", "at 10 on Friday the 5th of February, in the morning"),
        ("on February 5th at 10", "at 10 on Friday the 5th of February, in the morning"),
        ("on the 5th at 10", "at 10 on Friday the 5th of February, in the morning"),
        ("at midnight", "at midnight tonight"),
        ("at midday", "at midday tomorrow"),
        ("tonight at 11", "at 11 tonight"),
        ("in 20 minutes", "at 8:20 this evening"),
        ("in half an hour", "at 8:30 this evening"),
        ("in an hour and a half", "at 9:30 this evening"),
        ("in two hours and 10 minutes", "at 10:10 tonight"),
        ("in 3 days at 4", "at 4 on Friday afternoon"),
        ("in an hour's time", "at 9 this evening"),
        ("every weekday at 7", "at 7 in the morning, every weekday"),
        ("every Monday and Thursday at 6pm", "at 6 in the evening, every Monday and Thursday"),
        ("every morning at 6:45", "at 6:45 in the morning, every day"),
        ("on Saturdays at 9", "at 9 in the morning, every Saturday"),
        ("every weekend at 9", "at 9 in the morning, every weekend, Saturday and Sunday"),
    ],
)
def test_what_a_time_means(text, means):
    assert _said(text) == means


@pytest.mark.parametrize("text", ["at 25:00", "at 7:75", "at 13 pm", "on the 31st of February", "today at 3pm", "soon", "", "in 0 minutes", "at 7 tomorrow with Sam", "in 500 days"])
def test_what_is_not_a_time(text):
    assert _said(text) is None


def test_waking_is_always_the_morning():
    three = NOW.replace(hour=15)
    assert _said("at 7", alarm=True, now=three) == "at 7 this evening"
    assert _said("at 7", alarm=True, waking=True, now=three) == "at 7 tomorrow morning"
    assert _said("tomorrow", alarm=True) is None  # an alarm needs an hour


def test_every_minute_of_the_day_is_said_back_as_it_was_meant():
    for hour in range(24):
        for minute in (0, 5, 30, 59):
            said = the_whole(f"tomorrow at {hour:02}:{minute:02}", NOW)
            at = settle(said, NOW, waking=False, alarm=False)
            assert (at.hour, at.minute, at.day) == (hour, minute, 13)
            again = spoken(at, NOW).replace("midnight tonight", "00:00 tomorrow").replace("midday", "12 pm")
            back = the_whole(tidy(again), NOW)
            assert settle(back, NOW, waking=False, alarm=False) == at, again


def test_the_clocks_changing():
    before = datetime(2027, 3, 27, 22, 0, tzinfo=LONDON)
    assert next_time(before.replace(hour=7).time(), tuple(range(7)), before).utcoffset().total_seconds() == 3600
    # Real time, so 8 hours across the change is 8 hours
    said = the_whole("in 8 hours", before)
    assert settle(said, before, waking=False, alarm=False).hour == 7
