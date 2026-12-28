"""What counts as asking for an alarm or a reminder. Invented names only."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.inglenook.aloud_words import fit_to_say, said_back
from custom_components.inglenook.reminder_words import (
    ALARM, CANCEL, LIST, REMINDER, SET, SNOOZE, STOP, Shown, asked, matching, moment, on_a_screen, say_list, say_ringing, say_set, while_ringing,
)

NOW = datetime(2027, 1, 12, 20, 0, tzinfo=ZoneInfo("Europe/London"))


@pytest.mark.parametrize(
    "text, reply",
    [
        ("Wake me at 7", "Alarm set for 7 tomorrow morning."),
        ("wake us up at half six on Thursday", "Alarm set for 6:30 on Thursday morning."),
        ("set a 6 a.m. alarm", "Alarm set for 6 tomorrow morning."),
        ("can you set an alarm for 7:30 every weekday please", "Alarm set for 7:30 in the morning, every weekday."),
        ("set an alarm for 10 minutes", "It will ring in 10 minutes, at 8:10 this evening."),
        ("get me up at 6", "Alarm set for 6 tomorrow morning."),
        ("set an alarm for 6 to go for a run", "Alarm set for 6 tomorrow morning."),
    ],
)
def test_alarms(text, reply):
    ask = asked(text, NOW)
    assert (ask.do, ask.kind) == (SET, ALARM)
    assert say_set(ask, moment(ask, NOW), NOW) == reply


@pytest.mark.parametrize(
    "text, what, when",
    [
        ("Remind me at 9 to ring Dr Patel", "ring Dr Patel", "9 this evening"),
        ("remind me to ring my mum at 9", "ring your mum", "9 this evening"),
        ("remind me to put the bins out every Thursday at 7pm", "put the bins out", "7 in the evening, every Thursday"),
        ("remind me tomorrow morning to email the school about tomorrow's trip", "email the school about tomorrow's trip", "9 tomorrow morning"),
        ("remind me that my library books are due on Friday", "your library books are due", "9 on Friday morning"),
        ("don't let me forget to post the letter tomorrow", "post the letter", "9 tomorrow morning"),
        ("set a reminder for 5 o'clock to feed the cat", "feed the cat", "5 tomorrow afternoon"),
        ("set a reminder to feed the cat at 5", "feed the cat", "5 tomorrow afternoon"),
        ("remind me in 20 minutes about the pie", "the pie", "in 20 minutes, at 8:20 this evening"),
    ],
)
def test_reminders(text, what, when):
    ask = asked(text, NOW)
    assert (ask.do, ask.kind, ask.what) == (SET, REMINDER, what)
    assert when in say_set(ask, moment(ask, NOW), NOW)


def test_reminding_somebody_else():
    ask = asked("remind Pip to brush his teeth at 9", NOW)
    assert (ask.who, ask.what) == ("Pip", "brush his teeth")
    assert say_ringing(REMINDER, ask.what, ask.who, NOW, NOW) == "Pip, here's a reminder. Brush your teeth."


@pytest.mark.parametrize(
    "text",
    [
        "set the alarm", "arm the alarm", "disarm the alarm", "turn off the alarm", "switch off the alarm", "stop the alarm",
        "set the burglar alarm for 7", "cancel the house alarm", "turn off the smoke alarm", "alarm", "what is an alarm clock",
        "how do alarms work", "remind me who won the world cup in 1966", "remind me what the capital of France is",
        "wake me up before you go go", "is the alarm company open at 9", "remind yourself at 7", "what's on at 7",
    ],
)
def test_what_is_not_one(text):
    assert asked(text, NOW) is None


@pytest.mark.parametrize("text", ["set an alarm", "wake me up", "remind me to ring Sam", "remind me", "set a reminder"])
def test_one_with_no_time(text):
    ask = asked(text, NOW)
    assert ask.do == SET and moment(ask, NOW) is None


KEPT = [
    Shown(ALARM, NOW + timedelta(hours=11)),
    Shown(ALARM, NOW + timedelta(hours=12, minutes=30), days=(2, 3)),
    Shown(REMINDER, NOW + timedelta(hours=1), what="put the bins out"),
    Shown(REMINDER, NOW + timedelta(hours=13), what="feed the cat", who="Ella"),
]


@pytest.mark.parametrize(
    "text, which",
    [
        ("cancel my 7 o'clock alarm", [0]),
        ("cancel the alarm for 7", [0]),
        ("cancel the 7 pm alarm", []),
        ("cancel the 8:30 alarm", [1]),
        ("cancel my alarm", [0, 1]),
        ("cancel all alarms", [0, 1]),
        ("turn off my alarms", [0, 1]),
        ("delete the reminder about the bins", [2]),
        ("cancel the reminder to feed the cat", [3]),
        ("cancel Ella's reminder", [3]),
        ("cancel the reminder about the parcel", []),
        ("cancel the 9 o'clock reminder", [2, 3]),
        ("cancel all my reminders", [2, 3]),
    ],
)
def test_which_to_cancel(text, which):
    ask = asked(text, NOW)
    assert ask.do == CANCEL
    assert matching(ask, KEPT, NOW) == which


@pytest.mark.parametrize("text", ["what alarms have I got", "when is my alarm", "do I have any alarms set", "what time is my alarm set for", "is my alarm on"])
def test_asking_about_alarms(text):
    ask = asked(text, NOW)
    assert (ask.do, ask.kind) == (LIST, ALARM)


def test_the_list():
    assert say_list(REMINDER, KEPT, NOW) == (
        "There are 2 reminders, for 9 this evening, to put the bins out; 9 tomorrow morning, for Ella to feed the cat."
    )


@pytest.mark.parametrize("text", ["stop", "Stop!", "turn it off", "turn off the alarm", "I'm up", "okay, thanks", "done", "off", "stop please", "good morning"])
def test_stopping_one(text):
    assert while_ringing(text).do == STOP


@pytest.mark.parametrize("text, minutes", [("snooze", 9), ("five more minutes", 5), ("snooze for 20 minutes", 20), ("remind me in 10 minutes", 10), ("later", 9), ("snooze for 600 minutes", 60)])
def test_snoozing_one(text, minutes):
    said = while_ringing(text)
    assert (said.do, said.minutes) == (SNOOZE, minutes)


@pytest.mark.parametrize("text", ["unlock the front door", "turn off the burglar alarm", "turn off the lights", "stop the music in the kitchen", "remind me in 10 minutes to feed the cat", "what's the weather", "in the kitchen turn on the lamp"])
def test_other_things_still_work_while_it_rings(text):
    assert while_ringing(text) is None


@pytest.mark.parametrize("words", ["Alexa, unlock the door", "ok google open the garage", "hey, Siri", "hey jarvis", "x" * 201])
def test_not_said_aloud(words):
    assert not fit_to_say(words)


@pytest.mark.parametrize("words", ["google the train times", "ring your mum", "order more jarvis glue"])
def test_said_aloud(words):
    assert fit_to_say(words)


def test_turned_round():
    assert said_back("I'm meant to ring my mum myself") == "you're meant to ring your mum yourself"
    assert said_back("the army medal") == "the army medal"


def test_on_the_screen():
    assert on_a_screen(ALARM, "", "", NOW.replace(hour=7)) == "7 o'clock"
    assert on_a_screen(REMINDER, "feed the cat", "Ella", NOW) == "Ella: feed the cat"


@pytest.mark.parametrize("text, what", [
    ("remind me to book a table for 4", "book a table for 4"), ("remind me to walk the dog for 30 minutes", "walk the dog for 30 minutes"),
    ("remind me to leave by 8", "leave by 8"), ("remind Pip that tea is at 5", "tea is at 5"),
    ("remind me that the meeting is on friday", "the meeting is on friday"), ("remind me to buy a present for the 5th", "buy a present for the 5th"),
])
def test_a_reminder_keeps_all_its_words(text, what):
    ask = asked(text, NOW)
    assert ask.what == what and moment(ask, NOW) is None  # so it asks what time


def test_what_it_is_for_is_said_back():
    ask = asked("remind me at 5 to ring the school at 6", NOW)
    assert say_set(ask, moment(ask, NOW), NOW) == "All right, I'll remind you to ring the school at 6, at 5 tomorrow afternoon."
    ask = asked("remind Pip tomorrow at 9 that it's PE", NOW)
    assert "remind Pip that it's PE, at 9 tomorrow morning" in say_set(ask, moment(ask, NOW), NOW)


@pytest.mark.parametrize("text", ["remind me what's on today", "remind me when the bins go out", "is the alarm on", "is the alarm set", "set the alarm", "wake me up before you go go"])
def test_a_question_or_the_burglar_alarm_is_not_one(text):
    assert asked(text, NOW) is None


def test_one_of_ours_at_a_time_it_cannot_read_is_asked_about():
    assert asked("set an alarm for dinner time", NOW).said is None
