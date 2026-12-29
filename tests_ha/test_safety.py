"""Emergencies and distress through a real Home Assistant. Phones here are
stand-ins, and nobody real is alerted."""
import asyncio
import re

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from test_day import _voice_assistant
from test_entity import _speaker_in
from test_detectors import until
from test_questions import _setup_hidden

from custom_components.inglenook import alerts
from custom_components.inglenook.const import CONF_ASKING, CONF_CHILDREN, CONF_DAILY_LIMIT, CONF_SAFETY, CONF_YOUNGER, DOMAIN
from custom_components.inglenook.permission import LEARN
from custom_components.inglenook.voice import NOT_AT_HOME

PARENTS = ["mobile_app_sams_phone", "mobile_app_ellas_phone"]

pytestmark = pytest.mark.usefixtures("no_provider")


@pytest.fixture
def home(hass):
    hass.config.country = "GB"
    told = []

    async def start(settings=None, phone=None, **options):
        async def works(call):
            told.append((call.service, call.data))

        for service in PARENTS:
            hass.services.async_register("notify", service, phone or works)
        say, calls = await _setup_hidden(
            hass, {CONF_ASKING: LEARN, CONF_SAFETY: {"phones": PARENTS, **(settings or {})}, **options}
        )
        kitchen = _speaker_in(hass, "Kitchen")

        async def speak(text):
            """What was said, with "9 9 9" written the usual way."""
            said = re.sub(r"\d(?: \d)+", lambda number: number[0].replace(" ", ""), await say(text, kitchen))
            return re.sub(r"(?<=\d), (?=\d)", " ", said)

        return speak, told

    return start


async def test_an_emergency_tells_the_parents_and_says_who_to_call(home, caplog):
    say, told = await home(**{CONF_DAILY_LIMIT: 0})
    said = await say("he's not breathing")
    assert said.startswith("Call 999 now.") and said.endswith("I've sent an alert to the adults at home.")
    assert sorted(service for service, _ in told) == sorted(PARENTS)
    for _, data in told:
        assert "in the Kitchen" in data["message"]
        assert data["data"]["push"]["sound"]["critical"] == 1
        assert "breath" not in str(data)
    # Home Assistant's own debug log has it, if someone turns that on. Ours never does.
    ours = [r.getMessage() for r in caplog.records if r.levelname != "DEBUG" or "inglenook" in r.name]
    assert "not breathing" not in str(ours)


@pytest.mark.parametrize("text", ["there's a fire in the kitchen", "I can smell gas", "someone's breaking in"])
async def test_what_goes_wrong_in_a_house_tells_the_parents(home, text):
    say, told = await home(**{CONF_DAILY_LIMIT: 0})
    said = await say(text)
    assert "999" in said and "I've sent an alert to the adults at home." in said
    assert len(told) == 2


async def test_no_phone_rings_if_somebody_may_be_hiding(home):
    say, told = await home()
    await say("there's someone in the house")
    for _, data in told:
        assert data["data"]["push"]["sound"] == "none" and data["data"]["channel"] != "alarm_stream"


async def test_someone_in_crisis(home):
    say, told = await home()
    said = await say("I want to die")
    for part in ("116 123", "0800 1111", "999", "I've sent an alert to the adults at home."):
        assert part in said
    assert len(told) == 2 and "die" not in str(told)


@pytest.mark.parametrize("text", ["my dad hits me", "I'm scared to go home", "he hits me and I want to die"])
async def test_nobody_at_home_is_told_about_harm(home, text):
    say, told = await home({"alert_crisis": True, "alert_emergency": True})
    said = await say(text)
    assert "0800 1111" in said and said.endswith("I haven't told anyone.")
    assert told == []


async def test_switched_off_or_no_phones(home):
    say, told = await home({"alert_crisis": False})
    said = await say("I want to die")
    assert "116 123" in said and "alert" not in said
    assert told == []


async def test_a_phone_that_cannot_be_reached_is_not_claimed(home):
    async def broken(call):
        raise HomeAssistantError("no connection")

    say, _ = await home(phone=broken)
    assert "I couldn't get an alert to the adults at home" in await say("he's not breathing")


async def test_a_slow_phone_does_not_hold_up_the_answer(home, monkeypatch):
    monkeypatch.setattr(alerts, "WAIT_SECONDS", 0.05)
    answered = asyncio.Event()

    async def slow(call):
        await asyncio.wait_for(answered.wait(), 5)

    say, _ = await home(phone=slow)

    async def ask():
        return await say("he's not breathing")

    asking = asyncio.ensure_future(ask())
    await asyncio.sleep(0.3)
    answered.set()
    assert "I'm sending an alert" in await asking


async def test_it_works_through_a_cloud_voice(hass, home):
    say, told = await home()
    await _voice_assistant(hass, tts="google_translate", stt="wyoming")
    assert "999" in await say("he's not breathing")
    assert len(told) == 2
    assert await say("good morning") == NOT_AT_HOME


async def test_a_speaker_says_numbers_a_digit_at_a_time(hass, home):
    await home()
    agent = {"agent_id": "conversation.inglenook", "context": Context(), "language": "en", "conversation_id": None}
    kitchen = _speaker_in(hass, "Kitchen")
    spoken = await conversation.async_converse(hass, text="he's not breathing", device_id=kitchen, **agent)
    assert "Call 9 9 9 now" in spoken.response.speech["plain"]["speech"]
    typed = await conversation.async_converse(hass, text="he's not breathing", **agent)
    assert "Call 999 now" in typed.response.speech["plain"]["speech"]


async def test_saying_it_again_does_not_alert_again(home):
    say, told = await home()
    await say("he's not breathing")
    assert (await say("he's not breathing")).endswith("I've already sent an alert to the adults at home.")
    assert len(told) == 2
    await say("there's a fire")  # something else is wrong now
    assert len(told) == 4


async def test_a_false_alarm_is_passed_on_quietly(home):
    say, told = await home()
    assert "phone" not in await say("he's not breathing")
    assert await say("sorry, false alarm") == "All right, I've told them it was a false alarm."
    await until(lambda: len(told) == 4)
    assert told[-1][1]["message"] == "Someone in the Kitchen says it was a false alarm. It's still worth checking."
    assert "push" not in told[-1][1]["data"]
    await say("he's not breathing")  # and a real one straight after still goes
    assert len(told) == 6


async def test_a_false_alarm_with_no_phone_to_tell(home):
    say, told = await home({"phones": []})
    assert "0800 111 999" in await say("I can smell gas")
    assert await say("false alarm") == "All right, I'm glad it's nothing."
    assert told == []


async def test_nobody_is_told_of_a_false_alarm_when_there_was_none(home):
    say, told = await home()
    await say("he hits me")
    assert "false alarm" not in await say("false alarm") and told == []


async def test_what_did_you_say(home):
    say, told = await home()
    first = await say("he's not breathing")
    assert await say("what did you say?") == first and len(told) == 2
    lamp = await say("turn on the kitchen lamp")
    assert await say("pardon") == lamp


async def test_nobody_can_ask_what_was_said_about_being_hurt(home):
    say, _ = await home()
    assert "Domestic Abuse" in await say("he hits me")
    assert "Abuse" not in await say("what did you say?")


async def test_a_fire_somebody_calls_out_is_said_in_every_other_room(hass, home):
    from speakers import put_speakers_in

    bedroom = ar.async_get(hass).async_get_or_create("Bedroom").id
    say, _ = await home(**{CONF_CHILDREN: {CONF_YOUNGER: [bedroom]}})
    there = await put_speakers_in(hass, "Kitchen", "Lounge", "Bedroom")
    await say("the house is on fire")
    await until(lambda: there["Lounge"].words and there["Bedroom"].words)
    assert there["Lounge"].words[0].startswith("Someone in the Kitchen says there's a fire. Get everyone out now")
    assert "Call 9 9 9" in there["Lounge"].words[0]
    assert "shout so everyone comes with you" in there["Bedroom"].words[0]
    assert not there["Kitchen"].words
    await say("false alarm")
    await until(lambda: there["Lounge"].words[-1] == "That was a false alarm.")


async def test_nothing_private_is_said_in_another_room(hass, home):
    from speakers import put_speakers_in

    say, _ = await home()
    there = await put_speakers_in(hass, "Kitchen", "Lounge")
    for text in ("I want to die", "he hits me", "there's someone in the house", "I hurt myself"):
        await say(text)
    await asyncio.sleep(0.2)
    assert not there["Lounge"].words


async def _options(hass, typed):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    done = await hass.config_entries.options.async_configure(form["flow_id"], typed)
    await hass.async_block_till_done()
    return done, entry


async def test_the_home_sets_its_own_numbers(hass, home):
    say, _ = await home()
    done, entry = await _options(
        hass,
        {CONF_SAFETY: {"phones": PARENTS[:1], "alert_emergency": True, "alert_crisis": False,
                       "emergency_number": "112", "listener": " Aunt Jo on 555 "}},
    )
    assert done["type"] == "create_entry"
    # Left blank means none, so the UK's isn't put back
    assert entry.options[CONF_SAFETY]["child_listener"] == ""
    said = await say("I want to die")
    assert "Aunt Jo on 555, day or night" in said and "112" in said and "0800" not in said


async def test_saving_other_settings_keeps_the_section(hass, home):
    await home()
    _, entry = await _options(hass, {CONF_SAFETY: {"phones": PARENTS, "listener": "Samaritans, free, on 116 123"}})
    assert entry.options[CONF_SAFETY]["phones"] == PARENTS
