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


TUESDAY_EVENING, MONDAY_MORNING = NOW, datetime(2026, 12, 28, 10, 0, tzinfo=LONDON)
JUST_AFTER_MIDNIGHT, LATE_ON_THURSDAY = datetime(2027, 1, 13, 0, 10, tzinfo=LONDON), datetime(2027, 1, 14, 23, 30, tzinfo=LONDON)


@pytest.mark.parametrize("now, text, means", [
    (TUESDAY_EVENING, "for midday", "at midday tomorrow"), (TUESDAY_EVENING, "for 12 noon", "at midday tomorrow"),
    (TUESDAY_EVENING, "for midnight", "at midnight tonight"), (TUESDAY_EVENING, "for a quarter to eight", "at 7:45 tomorrow morning"),
    (TUESDAY_EVENING, "for ten to midnight", "at 11:50 tonight"), (TUESDAY_EVENING, "for five to midnight", "at 11:55 tonight"),
    (TUESDAY_EVENING, "for quarter past noon", "at 12:15 tomorrow afternoon"), (TUESDAY_EVENING, "for the 1st of February at 9", "at 9 on Monday the 1st of February, in the morning"),
    (TUESDAY_EVENING, "half-past seven", "at 7:30 tomorrow morning"), (TUESDAY_EVENING, "in twenty-five minutes", "at 8:25 this evening"),
    (TUESDAY_EVENING, "for 730", "at 7:30 tomorrow morning"), (TUESDAY_EVENING, "for 0615", "at 6:15 tomorrow morning"),
    (TUESDAY_EVENING, "for today at 9", "at 9 this evening"), (TUESDAY_EVENING, "for 2 am tonight", "at 2 tomorrow morning"),
    (TUESDAY_EVENING, "in one and a half hours", "at 9:30 this evening"), (TUESDAY_EVENING, "10 minutes from now", "at 8:10 this evening"),
    (TUESDAY_EVENING, "for weekdays at 6", "at 6 in the morning, every weekday"), (TUESDAY_EVENING, "for every morning at 6", "at 6 in the morning, every day"),
    (TUESDAY_EVENING, "the day after tomorrow at 7", "at 7 on Thursday morning"), (TUESDAY_EVENING, "Seven, please", "at 7 tomorrow morning"),
    (TUESDAY_EVENING, "a week on Monday at 9", "at 9 on Monday the 25th of January, in the morning"),
    (TUESDAY_EVENING, "Monday week at 9", "at 9 on Monday the 25th of January, in the morning"), (TUESDAY_EVENING, "a week tomorrow at 9", "at 9 on Wednesday the 20th of January, in the morning"),
    (MONDAY_MORNING, "for 1 tonight", "at 1 tomorrow morning"), (MONDAY_MORNING, "for today at 9", "at 9 this evening"),
    (MONDAY_MORNING, "for today at 11", "at 11 this morning"), (MONDAY_MORNING, "on Monday at 9", "at 9 on Monday the 4th of January, in the morning"),
    (JUST_AFTER_MIDNIGHT, "for tomorrow at 7", "at 7 on Thursday morning"), (JUST_AFTER_MIDNIGHT, "for 2 tonight", "at 2 this morning"),
    (JUST_AFTER_MIDNIGHT, "at 7", "at 7 this morning"),
    (LATE_ON_THURSDAY, "for 11 tonight", None), (LATE_ON_THURSDAY, "for midnight tonight", "at midnight tonight"),
])
def test_other_times_of_day(now, text, means):
    """The first set of tests all ran at one moment, and that's where the mistakes hid."""
    assert _said(text, alarm=True, now=now) == means


def test_how_long_until():
    from custom_components.inglenook.clock_words import say_how_long, time_of_day

    assert say_how_long(time_of_day("9", NOW), NOW) == "1 hour, until 9 this evening."
    assert say_how_long(time_of_day("half past ten", NOW), NOW) == "2 hours and 30 minutes, until 10:30 tonight."
    assert time_of_day("the 5th of march", NOW) is None and time_of_day("christmas", NOW) is None
