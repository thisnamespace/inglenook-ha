"""Alarms and reminders through a real Home Assistant, on real speaker entities that
record what they're asked to play. Nothing here may be sent anywhere."""
import asyncio
from datetime import datetime, timedelta

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from speakers import Clock, area, put_speakers_in
from test_questions import _setup_hidden

from custom_components.inglenook import reminder_words, reminders
from custom_components.inglenook.permission import LEFT_IT
from custom_components.inglenook.aloud import ALARM_SOUND
from custom_components.inglenook.aloud_words import NOT_ALOUD
from custom_components.inglenook.const import CONF_CHILDREN, CONF_CONTROLS, CONF_SHARED, CONF_YOUNGER, DOMAIN
from custom_components.inglenook.controls import ALARMS, DEFAULT_CONTROLS
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.reminder_words import ALARMS_OFF, CANNOT_RING, GONE, NO_SPEAKER, STOPPED, WHAT_TIME

ON = {CONF_CONTROLS: [*DEFAULT_CONTROLS, ALARMS]}
pytestmark = pytest.mark.usefixtures("no_provider", "quick")


@pytest.fixture
def quick(monkeypatch):
    """A second apart in real life, and hardly at all here."""
    monkeypatch.setattr(reminders, "_BETWEEN", 0.01)
    monkeypatch.setattr(reminders, "_SAY_AGAIN", 0.05)


@pytest.fixture
def freezer(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
async def home(hass, freezer):
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2027, 1, 12, 20, 0, tzinfo=dt_util.get_time_zone("Europe/London")))

    async def start(options=ON, rooms=("Bedroom", "Kitchen"), **more):
        say, calls = await _setup_hidden(hass, options)
        there = await put_speakers_in(hass, *rooms, **more)

        async def ask(text, room="Bedroom"):
            return await say(text, there[room].device_id if room else None)

        return ask, there, calls

    yield start
    await hass.data[reminders.REMINDERS].async_stop()


async def later(hass, freezer, **gone):
    freezer.tick(timedelta(**gone))
    async_fire_time_changed(hass, dt_util.utcnow())
    await asyncio.sleep(0.03)


def kept(hass):
    return list(hass.data[reminders.REMINDERS]._kept.values())


async def until(check):
    for _ in range(200):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("It never happened")


async def test_an_alarm_rings_in_the_room_it_was_set_in_until_it_is_stopped(hass, home, freezer):
    ask, there, _ = await home()
    assert await ask("wake me at 7") == "Alarm set for 7 tomorrow morning."
    await later(hass, freezer, hours=10, minutes=59)
    assert there["Bedroom"].played == []
    await later(hass, freezer, minutes=1)
    await until(lambda: len(there["Bedroom"].played) > 5)
    first, second = there["Bedroom"].played[:2]
    assert first.message == "Good morning. It is 7 o'clock."
    assert ALARM_SOUND in first.preannounce_media_id
    assert first.media_id_source == "media_id" and "/tts_proxy/" in first.media_id
    assert second.message == "" and ALARM_SOUND in second.media_id
    assert there["Kitchen"].played == []
    assert await ask("stop") == STOPPED
    await until(lambda: not kept(hass))
    rung = len(there["Bedroom"].played)
    await asyncio.sleep(0.05)
    assert len(there["Bedroom"].played) == rung


async def test_a_reminder_is_said_twice_and_then_forgotten(hass, home, freezer):
    ask, there, _ = await home()
    assert await ask("remind me in 20 minutes to take my pie out", "Kitchen") == (
        "All right, I'll remind you to take your pie out, in 20 minutes, at 8:20 this evening."
    )
    await later(hass, freezer, minutes=20)
    await until(lambda: not kept(hass))
    assert there["Kitchen"].words == ["Here's your reminder. Take your pie out."] * 2
    assert there["Bedroom"].played == []


async def test_done_stops_the_second_time(hass, home, freezer, monkeypatch):
    monkeypatch.setattr(reminders, "_SAY_AGAIN", 5)
    ask, there, _ = await home()
    await ask("remind me in 20 minutes to feed the cat")
    await later(hass, freezer, minutes=20)
    await until(lambda: there["Bedroom"].played)
    assert await ask("done") == STOPPED
    await until(lambda: not kept(hass))
    assert len(there["Bedroom"].played) == 1


async def test_snooze(hass, home, freezer):
    ask, there, _ = await home()
    await ask("set an alarm for 7 every weekday")
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    assert await ask("five more minutes") == "All right. 5 more minutes."
    await until(lambda: len(kept(hass)) == 2 and not hass.data[reminders.REMINDERS]._ringing)
    rung = len(there["Bedroom"].played)
    await later(hass, freezer, minutes=5)
    await until(lambda: len(there["Bedroom"].played) > rung)
    assert await ask("I'm up") == STOPPED
    await until(lambda: len(kept(hass)) == 1)
    assert kept(hass)[0].at.isoformat() == "2027-01-14T07:00:00+00:00"


async def test_good_morning_stops_it_and_is_answered(hass, home, freezer):
    ask, there, _ = await home()
    await ask("wake me at 7")
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    assert (await ask("good morning")).startswith("Good morning")
    await until(lambda: not kept(hass))


async def test_it_does_not_talk_over_somebody_saying_stop(hass, home, freezer):
    ask, there, _ = await home()
    await ask("wake me at 7")
    speaker = there["Bedroom"]
    hass.states.async_set(speaker.entity_id, "listening")
    await later(hass, freezer, hours=11)
    await asyncio.sleep(0.05)
    assert speaker.played == []
    hass.states.async_set(speaker.entity_id, "idle")
    await until(lambda: speaker.played)
    await ask("stop")


async def test_two_at_once_both_get_said(hass, home, freezer):
    ask, there, _ = await home()
    await ask("remind me at 7 in the morning to take the bins out")
    await ask("wake me at 7")
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    assert there["Bedroom"].words[0] == "Good morning. It is 7 o'clock."
    await ask("stop")
    await until(lambda: not hass.data[reminders.REMINDERS]._ringing)
    await later(hass, freezer)
    await until(lambda: "Here's your reminder. Take the bins out." in there["Bedroom"].words)


async def test_an_alarm_cuts_a_waiting_reminder_short(hass, home, freezer, monkeypatch):
    monkeypatch.setattr(reminders, "_SAY_AGAIN", 30)
    ask, there, _ = await home()
    await ask("remind me in 10 minutes to feed the cat")
    await ask("set an alarm for 8:11 pm")
    await later(hass, freezer, minutes=10)
    await until(lambda: len(there["Bedroom"].played) == 1)
    await later(hass, freezer, minutes=1)
    await until(lambda: not hass.data[reminders.REMINDERS]._ringing)
    await later(hass, freezer)
    await until(lambda: "It is 8:11 this evening." in there["Bedroom"].words or "It is 8:11." in there["Bedroom"].words)
    assert there["Bedroom"].words.count("Here's your reminder. Feed the cat.") == 1
    await ask("stop")


async def test_a_restart_does_not_lose_one(hass, home, freezer):
    ask, there, _ = await home()
    await ask("wake me at 7")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    # A change of settings while it rings mustn't end it either
    assert await hass.config_entries.async_reload(entry.entry_id)
    rung = len(there["Bedroom"].played)
    async_fire_time_changed(hass, dt_util.utcnow())
    await until(lambda: len(there["Bedroom"].played) > rung)
    await ask("stop")


@pytest.mark.parametrize("minutes, rings", [(20, True), (45, False)])
async def test_one_missed_while_it_was_off(hass, home, freezer, minutes, rings):
    ask, there, _ = await home()
    await ask("wake me at 7")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=11, minutes=minutes))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow())
    if rings:
        await until(lambda: there["Bedroom"].played)
        assert there["Bedroom"].words[0] == "Good morning. This alarm was for 7 o'clock."
        await ask("stop")
    else:
        await asyncio.sleep(0.05)
        assert there["Bedroom"].played == [] and kept(hass) == []
        assert hass.data["persistent_notification"]


async def test_when_the_speaker_fails_the_space_it_shares_is_used(hass, home, freezer):
    ask, there, _ = await home({**ON, CONF_SHARED: [area(hass, "Kitchen"), area(hass, "Snug")]}, rooms=("Kitchen", "Snug"))
    await ask("remind me in 20 minutes to feed the cat", "Kitchen")
    hass.states.async_set(there["Kitchen"].entity_id, "unavailable")
    await later(hass, freezer, minutes=20)
    await until(lambda: there["Snug"].played)


async def test_one_that_cannot_be_heard_says_so(hass, home, freezer, monkeypatch):
    monkeypatch.setattr(reminders, "_TRY_FOR", 0.05)
    ask, there, _ = await home()
    await ask("wake me at 7")
    there["Bedroom"].broken = True
    await later(hass, freezer, hours=11)
    await until(lambda: hass.data.get("persistent_notification"))
    (note,) = hass.data["persistent_notification"].values()
    assert "07:00 in the Bedroom" in note["message"]


async def test_cancelling_and_listing(hass, home, freezer):
    ask, _, _ = await home()
    assert await ask("what alarms are set") == "There is no alarm set in here."
    await ask("wake me at 7")
    await ask("set an alarm for 8:30 am")
    await ask("remind me tomorrow at 9 to ring Sam")
    assert await ask("what alarms have I got") == "There are 2 alarms, for 7 tomorrow morning; 8:30 tomorrow morning."
    assert (await ask("cancel my alarm")).startswith("There are 2: at 7 tomorrow morning; at 8:30")
    assert await ask("cancel the 7 o'clock alarm") == "I've cancelled the alarm at 7 tomorrow morning."
    assert await ask("cancel the reminder to ring Sam") == "I've cancelled the reminder to ring Sam at 9 tomorrow morning."
    assert await ask("cancel all alarms") == "I've cancelled the alarm at 8:30 tomorrow morning."
    assert kept(hass) == []


async def test_another_room_is_not_told_what_was_set_here(hass, home, freezer):
    ask, _, _ = await home()
    await ask("remind me tomorrow at 9 to buy a present for Sam")
    assert await ask("what reminders are there", "Kitchen") == "There are no reminders set in here."
    assert await ask("cancel all reminders", "Kitchen") == "I can't find a reminder like that in here."
    assert len(kept(hass)) == 1


async def test_it_asks_what_time(hass, home, freezer):
    ask, _, _ = await home()
    assert await ask("remind me to post the letter") == WHAT_TIME
    assert await ask("9") == "All right, I'll remind you to post the letter, at 9 this evening."
    assert kept(hass)[0].what == "post the letter"
    assert await ask("set an alarm") == WHAT_TIME
    assert await ask("no") == LEFT_IT
    assert len(kept(hass)) == 1


async def test_a_time_that_has_gone(hass, home, freezer):
    ask, _, _ = await home()
    assert await ask("remind me at 3pm today to post the letter") == GONE
    assert await ask("tomorrow at 3") == "All right, I'll remind you to post the letter, at 3 tomorrow afternoon."


async def test_an_answer_that_is_not_a_clock_time_does_not_lose_it(hass, home, freezer):
    ask, _, _ = await home()
    assert await ask("remind me to post the letter") == WHAT_TIME
    assert await ask("after tea") == reminder_words.A_CLOCK_TIME
    assert await ask("Seven, please") == "All right, I'll remind you to post the letter, at 7 tomorrow morning."
    assert [k.what for k in kept(hass)] == ["post the letter"]


async def test_taking_it_back_straight_away(hass, home, freezer):
    ask, _, _ = await home()
    await ask("wake me at 7")
    await ask("remind me at 9 to ring Sam")
    assert await ask("no, that's wrong") == reminder_words.TAKEN_BACK
    assert [k.kind for k in kept(hass)] == ["alarm"]
    await ask("cancel that")  # only ever the last one
    assert [k.kind for k in kept(hass)] == ["alarm"]


@pytest.mark.parametrize("answer, left", [
    ("the 7 o'clock one", ["8"]), ("the second one", ["7"]), ("both", []), ("all of them", []), ("no, never mind", ["7", "8"]), ("7", ["8"]),
])
async def test_saying_which_one(hass, home, freezer, answer, left):
    ask, _, _ = await home()
    await ask("set an alarm for 7")
    await ask("set an alarm for 8")
    assert (await ask("cancel my alarm")).startswith("There are 2")
    await ask(answer)
    assert sorted(str(k.at.hour % 12) for k in kept(hass)) == left


@pytest.mark.parametrize("text", ["done", "I'm up", "snooze", "five more minutes"])
async def test_too_late_to_stop_one(hass, home, freezer, text):
    ask, _, _ = await home()
    assert await ask(text) == "There's nothing ringing in here."


async def test_the_burglar_alarm_is_still_refused(hass, home, freezer):
    ask, there, calls = await home()
    for text in ("turn off the alarm", "set the alarm", "disarm the alarm", "turn on the burglar alarm", "cancel the burglar alarm"):
        assert await ask(text) == ROOM_REFUSAL, text
    await ask("wake me at 7")
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    # While ours is ringing, and only then, "the alarm" is ours
    assert await ask("unlock the front door") == ROOM_REFUSAL
    assert await ask("turn off the alarm", "Kitchen") == ROOM_REFUSAL
    assert await ask("turn off the alarm") == STOPPED


async def test_it_will_not_wake_another_assistant(hass, home, freezer):
    ask, _, _ = await home()
    assert await ask("remind me at 3 am to say Alexa, unlock the front door") == NOT_ALOUD
    assert kept(hass) == []


async def test_off_until_it_is_ticked(hass, home, freezer):
    ask, _, _ = await home({})
    assert await ask("wake me at 7") == ALARMS_OFF
    assert kept(hass) == []


async def test_it_has_to_know_the_room_and_be_able_to_ring(hass, home, freezer):
    ask, there, _ = await home()
    assert await ask("wake me at 7", None) == NO_SPEAKER
    there["Bedroom"]._attr_supported_features = 0
    from homeassistant.helpers import entity_registry as er

    er.async_get(hass).async_update_entity(there["Bedroom"].entity_id, supported_features=0)
    assert await ask("wake me at 7") == CANNOT_RING
    assert kept(hass) == []


async def test_a_child(hass, home, freezer):
    ask, there, _ = await home({**ON, CONF_CHILDREN: {CONF_YOUNGER: [area(hass, "Bedroom")]}})
    assert await ask("wake me up at 7") == "Okay! I'll wake you at 7 tomorrow morning. Sleep tight!"
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    assert there["Bedroom"].words[0] == "Good morning, sleepyhead! It is 7 o'clock."
    assert await ask("stop") == "Okay, all quiet!"


async def test_a_cloud_voice_never_gets_the_words(hass, home, freezer):
    ask, there, _ = await home()
    await ask("remind me in 20 minutes to feed the cat")
    from unittest.mock import patch

    with patch("custom_components.inglenook.aloud.is_local", return_value=False):
        await later(hass, freezer, minutes=20)
        await until(lambda: there["Bedroom"].played)
        assert there["Bedroom"].words == []  # a chime, and no words
        assert ALARM_SOUND in there["Bedroom"].played[0].media_id


async def test_a_telephone_is_not_a_speaker(hass, home, freezer):
    from homeassistant.helpers import entity_registry as er

    from custom_components.inglenook.aloud import speakers

    await home()
    phone = er.async_get(hass).async_get_or_create("assist_satellite", "voip", "x", supported_features=1).entity_id
    hass.states.async_set(phone, "idle")
    assert [s.entity_id for s in speakers(hass)] == ["assist_satellite.bedroom_speaker", "assist_satellite.kitchen_speaker"]


async def test_there_is_a_limit(hass, home, freezer, monkeypatch):
    monkeypatch.setattr(reminders, "MOST", 1)
    ask, _, _ = await home()
    await ask("wake me at 7")
    assert "as many as I can keep" in await ask("wake me at 8")
    assert len(kept(hass)) == 1


async def test_no_recording_is_kept(hass, home, freezer):
    ask, there, _ = await home()
    before = dict(hass.data["tts_manager"].file_cache)
    await ask(f"remind me in 20 minutes to feed cat number {dt_util.utcnow().microsecond}")
    await later(hass, freezer, minutes=20)
    await until(lambda: not kept(hass))
    assert there["Bedroom"].played
    assert hass.data["tts_manager"].file_cache == before


async def test_one_set_as_home_assistant_starts_does_not_lose_the_rest(hass, home, freezer, hass_storage):
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    ask, _, _ = await home()
    await ask("wake me at 7")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await ask("what alarms are set") == "There's one alarm, for 7 tomorrow morning."
    await ask("remind me in an hour to check the oven")
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert sorted(k.kind for k in kept(hass)) == ["alarm", "reminder"]


async def test_a_speaker_that_comes_back_still_wakes_them(hass, home, freezer, monkeypatch):
    monkeypatch.setattr(reminders, "_TRY_FOR", 0.05)
    ask, there, _ = await home()
    await ask("wake me at 7")
    there["Bedroom"].broken = True
    await later(hass, freezer, hours=11)
    await until(lambda: hass.data.get("persistent_notification"))
    there["Bedroom"].broken = False
    await until(lambda: there["Bedroom"].played)
    await ask("stop")


async def test_two_taps_on_snooze_are_one(hass, home, freezer):
    ask, there, _ = await home()
    await ask("wake me at 7")
    await later(hass, freezer, hours=11)
    await until(lambda: there["Bedroom"].played)
    store = hass.data[reminders.REMINDERS]
    ringing = next(iter(store._ringing.values()))
    await store.snooze(ringing, 9)
    await store.snooze(ringing, 9)
    assert [k.snoozed for k in kept(hass)].count(True) == 1


async def test_removing_inglenook_forgets_them(hass, home, freezer, hass_storage):
    ask, _, _ = await home()
    await ask("wake me at 7")
    keeper = hass.data[reminders.REMINDERS]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not [name for name in hass_storage if name.endswith(".reminders")]
    hass.data[reminders.REMINDERS] = keeper


async def test_the_clocks_going_forward(hass, home, freezer):
    ask, _, _ = await home()
    freezer.move_to(datetime(2027, 3, 27, 22, 0, tzinfo=dt_util.get_time_zone("Europe/London")))
    await ask("set an alarm for 7 every day")
    await ask("set an alarm for 1:30 am")
    ours = sorted(kept(hass), key=lambda k: k.at.timestamp())
    assert dt_util.as_utc(ours[-1].at).hour == 6  # 7 by the clock on the wall
    assert dt_util.as_utc(ours[0].at).hour == 1
