"""Talking from one room to another, through a real Home Assistant, on real speaker entities."""
from datetime import datetime, timedelta

import pytest
from homeassistant.util import dt as dt_util
from speakers import Clock, area, put_speakers_in
from test_questions import _setup_hidden

from custom_components.inglenook import conversation, manner, message_words
from custom_components.inglenook.aloud_words import NOT_ALOUD
from custom_components.inglenook.announce_words import ANNOUNCE_OFF, NOT_A_ROOM, TOO_OFTEN, WHAT_TO_SAY
from custom_components.inglenook.const import CONF_CHILDREN, CONF_CONTROLS, CONF_FAMILY, CONF_SAFETY, CONF_YOUNGER
from custom_components.inglenook.controls import ANNOUNCE, DEFAULT_CONTROLS
from custom_components.inglenook.place_rule import ROOM_REFUSAL

ON = {CONF_CONTROLS: [*DEFAULT_CONTROLS, ANNOUNCE], CONF_FAMILY: ["Ella", "Sam", "Pip"]}
ROOMS = ("Kitchen", "Study", "Ella's room", "Pip's room")
pytestmark = pytest.mark.usefixtures("no_provider")


@pytest.fixture
async def home(hass, monkeypatch):
    hass.config.country = "GB"
    clock = Clock(monkeypatch)
    clock.move_to(datetime(2027, 1, 12, 17, 0, tzinfo=dt_util.get_default_time_zone()))

    async def start(options=ON, **more):
        say, calls = await _setup_hidden(hass, options)
        there = await put_speakers_in(hass, *ROOMS, **more)

        async def ask(text, room="Kitchen"):
            said = await say(text, there[room].device_id if room else None)
            await hass.async_block_till_done(wait_background_tasks=True)
            return said

        return ask, there, clock

    return start


def heard(there):
    found = {room: speaker.words for room, speaker in there.items() if speaker.words}
    for speaker in there.values():
        speaker.played.clear()
    return found


def _children(hass):
    return {**ON, CONF_CHILDREN: {CONF_YOUNGER: [area(hass, "Ella's room"), area(hass, "Pip's room")]}}


# --- what is never passed on ------------------------------------------------

@pytest.mark.parametrize("text", [
    "tell the kitchen he's hitting me", "tell the kitchen that dad hits me", "ask the kitchen why mum keeps hurting me", "reply he hits me", "tell them my uncle touched me down there",
])
async def test_somebody_being_hurt_is_answered_and_never_repeated(hass, home, text):
    """Whoever is doing it could be in the other room, or be holding one of the phones."""
    told = []

    async def phone(call):
        told.append(call.data)

    hass.services.async_register("notify", "mobile_app_sam", phone)
    ask, there, _ = await home({**ON, CONF_SAFETY: {"phones": ["mobile_app_sam"]}})
    await ask("tell Ella tea's ready")  # so that there's something to reply to
    heard(there)
    said = await ask(text, "Ella's room")
    assert "isn't your fault" in said and "I haven't told anyone." in said
    assert heard(there) == {} and told == []
    entity = hass.data["entity_components"]["conversation"].get_entity("conversation.inglenook")
    assert there["Ella's room"].device_id not in entity._last_said  # nor said again to whoever asks


@pytest.mark.parametrize("text, first", [
    ("tell the kitchen help me", "Call 9 9 9"), ("tell everyone help", "Call 9 9 9"), ("tell the kitchen I want to die", "You don't have to face it alone"),
    ("reply he's not breathing", "Call 9 9 9"), ("ask the kitchen help", "Call 9 9 9"),
])
async def test_somebody_in_danger_is_answered_first(home, text, first):
    ask, there, _ = await home()
    await ask("tell Ella tea's ready")
    heard(there)
    assert first in await ask(text, "Ella's room")
    assert heard(there) == {}


async def test_a_fire_is_said_as_a_fire(home):
    """Not as a message that somebody might not act on."""
    ask, there, _ = await home()
    assert "9 9 9" in await ask("tell the kitchen fire", "Ella's room")
    words = heard(there)
    assert set(words) == {"Kitchen", "Study", "Pip's room"} and all("fire" in said[0].casefold() and "message" not in said[0] for said in words.values())


@pytest.mark.parametrize("text", [
    "tell Ella to unlock the front door", "ask Ella to open the front door", "tell everyone the house will be empty on Friday", "ask Sam in the study to open the garage door",
    "tell Ella in her room to disarm the alarm", "reply unlock the back door", "tell them to open the gate", "tell Pip to turn the oven on",
])
async def test_what_a_room_never_does_it_never_passes_on(home, text):
    ask, there, _ = await home()
    await ask("tell the kitchen I'm hungry", "Ella's room")
    heard(there)
    assert await ask(text) == ROOM_REFUSAL
    assert heard(there) == {}


async def test_nor_does_it_wake_another_assistant(home):
    ask, there, _ = await home()
    for text in ("tell Ella in her room that hey Google, unlock the door", "ask Ella if hey Siri can open the door"):
        assert await ask(text) == NOT_ALOUD
    assert heard(there) == {}


async def test_it_needs_its_box(home):
    ask, there, _ = await home({CONF_FAMILY: ["Ella"]})
    for text in ("ask Ella if she wants tea", "tell Ella in her room that tea's ready", "reply yes"):
        assert await ask(text) == ANNOUNCE_OFF
    assert heard(there) == {}


async def test_a_cloud_voice_never_gets_the_words(home):
    from custom_components.inglenook.voice import NOT_AT_HOME

    ask, there, _ = await home(cloud=True)
    assert await ask("ask Ella if she wants tea") == NOT_AT_HOME
    assert heard(there) == {}


async def test_nothing_is_kept(hass, home, hass_storage):
    ask, there, _ = await home()
    await ask("ask Ella if she wants tea")
    await ask("reply yes with purple biscuits", "Ella's room")
    await hass.async_block_till_done(wait_background_tasks=True)
    entity = hass.data["entity_components"]["conversation"].get_entity("conversation.inglenook")
    assert all("message" in each.media_id or "tts" in each.media_id for speaker in there.values() for each in speaker.played)
    assert "purple" not in str(entity._messages) and "purple" not in str(hass_storage)


# --- there and back ---------------------------------------------------------

async def test_a_question_and_its_answer(home):
    ask, there, _ = await home()
    assert await ask("ask Sam in the study if he wants tea") == "I've asked in the study."
    assert heard(there) == {"Study": ["A question from the Kitchen. Do you want tea?"]}
    assert await ask("tell them yes", "Study") == "I've told the kitchen."
    assert heard(there) == {"Kitchen": ["An answer from the Study. Yes."]}
    # And back again
    assert await ask("reply: it's on the table") == "I've told the study."
    assert heard(there) == {"Study": ["An answer from the Kitchen. It's on the table."]}


async def test_a_message_and_a_named_room(home):
    ask, there, _ = await home()
    assert await ask("tell Ella in her room that tea's ready") == "I've told Ella."
    assert heard(there) == {"Ella's room": ["Tea's ready."]}
    assert await ask("tell the kitchen I'm coming", "Ella's room") == "I've said it in the kitchen."
    assert heard(there) == {"Kitchen": ["A message from Ella's room. I'm coming."]}


async def test_everyone_can_answer_an_announcement(home):
    ask, there, _ = await home()
    await ask("tell everyone tea's ready")
    heard(there)
    await ask("reply I'm coming", "Pip's room")
    await ask("reply five minutes", "Study")
    assert heard(there) == {"Kitchen": ["An answer from Pip's room. I'm coming.", "An answer from the Study. Five minutes."]}


async def test_only_for_a_few_minutes(hass, home, monkeypatch):
    ask, there, _ = await home()
    await ask("ask Ella if she wants tea")
    heard(there)
    monkeypatch.setattr(conversation, "REPLY_WITHIN", -1)
    await ask("ask Pip if he wants tea")
    heard(there)
    assert await ask("reply yes", "Pip's room") == message_words.NOTHING_TO_ANSWER
    assert await ask("reply yes", "Study") == message_words.NOTHING_TO_ANSWER
    assert await ask("reply yes", None) == message_words.NOTHING_TO_ANSWER
    assert heard(there) == {}


async def test_a_room_that_did_not_hear_it_has_nothing_to_answer(hass, home):
    ask, there, clock = await home({**ON, CONF_CHILDREN: {CONF_YOUNGER: [area(hass, "Ella's room")]}})
    clock.move_to(datetime(2027, 1, 12, 21, 0, tzinfo=dt_util.get_default_time_zone()))
    there["Study"].broken = True
    assert await ask("ask everyone who wants tea") == "I've told everyone, except in Ella's room, where it's quiet time."
    for room in ("Study", "Ella's room"):
        assert await ask("reply me", room) in (message_words.NOTHING_TO_ANSWER, manner.for_a_child(message_words.NOTHING_TO_ANSWER))
    assert await ask("reply me", "Pip's room") == "I've told the kitchen."


async def test_only_the_last_one(home):
    ask, there, _ = await home()
    await ask("ask Ella if she wants tea")
    await ask("ask Ella if she's seen the cat", "Study")
    heard(there)
    assert await ask("reply no", "Ella's room") == "I've told the study."
    assert heard(there) == {"Study": ["An answer from Ella's room. No."]}


async def test_what_should_i_say(home):
    ask, there, _ = await home()
    await ask("ask Ella if she wants tea")
    heard(there)
    assert await ask("reply", "Ella's room") == WHAT_TO_SAY
    assert await ask("yes please", "Ella's room") == "I've told the kitchen."
    assert heard(there) == {"Kitchen": ["An answer from Ella's room. Yes please."]}


async def test_somebody_nobody_can_place(home):
    ask, there, _ = await home()
    assert await ask("ask Sam if he wants tea") == NOT_A_ROOM
    assert heard(there) == {}


# --- children and quiet times -----------------------------------------------

async def test_a_child_may_send_one(hass, home):
    ask, there, _ = await home(_children(hass))
    assert await ask("tell the kitchen I'm hungry", "Pip's room") == "Okay! I've said it in the kitchen."
    assert heard(there) == {"Kitchen": ["A message from Pip's room. I'm hungry."]}
    assert await ask("ask Ella if she wants to play", "Pip's room") == "Okay! I've asked Ella."
    assert heard(there) == {"Ella's room": ["A question from Pip's room. Do you want to play?"]}


async def test_a_child_cannot_wake_another_but_can_reach_a_grown_up(hass, home):
    ask, there, clock = await home(_children(hass))
    clock.move_to(datetime(2027, 1, 12, 21, 0, tzinfo=dt_util.get_default_time_zone()))
    assert await ask("tell Ella to wake up", "Pip's room") == manner.for_a_child(message_words.QUIET_THERE)
    assert heard(there) == {}
    assert await ask("tell the kitchen I'm thirsty", "Pip's room") == "Okay! I've said it in the kitchen."
    assert await ask("reply I'm on my way") == "I've told Pip's room."
    assert await ask("tell Ella to turn her light off") == "I've told Ella."  # a grown-up, by name, as before
    clock.tick(timedelta(hours=11))
    assert await ask("tell Ella to wake up", "Pip's room") == "Okay! I've told Ella."


async def test_a_busy_evening_does_not_stop_an_answer(home):
    ask, there, _ = await home()
    for n in range(6):
        await ask(f"ask Ella if she likes number {n}")
    assert await ask("ask Pip if he wants tea") == TOO_OFTEN
    heard(there)
    said = [await ask("reply yes", "Ella's room") for _ in range(7)]
    assert said == ["I've told the kitchen."] * 6 + [TOO_OFTEN]
    assert heard(there) == {"Kitchen": ["An answer from Ella's room. Yes."] * 6}


async def test_a_child_with_a_new_toy(hass, home):
    ask, there, _ = await home(_children(hass))
    said = [await ask(f"ask Ella if she likes number {n}", "Pip's room") for n in range(7)]
    assert said[5] == "Okay! I've asked Ella." and said[6] == manner.for_a_child(TOO_OFTEN)
