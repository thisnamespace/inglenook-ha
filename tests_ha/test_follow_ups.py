"""Follow-up questions through a real Home Assistant and the real Anthropic client,
with a stand-in for the provider's server. Invented names and places only."""
import asyncio
from datetime import timedelta

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_entity import _add, _none_called, _speaker_in
from test_questions import _setup_hidden

from custom_components.inglenook.const import CONF_CONTROLS, CONF_DAILY_LIMIT, DOMAIN
from custom_components.inglenook.controls import DEFAULT_CONTROLS, FOLLOW_UPS, WEB_SEARCH
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice_words import NOT_FROM_HERE

ON = {CONF_CONTROLS: [*DEFAULT_CONTROLS, FOLLOW_UPS]}
RECIPE = "find me a recipe for pancakes"


def _questions(provider):
    """The questions in the last request, oldest first."""
    return [m["content"] for m in provider.requests[-1]["messages"] if m["role"] == "user"]


def _later(hass, seconds):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))


async def test_a_follow_up_carries_the_talk(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    provider.reply = {"text": "Mix flour, eggs and milk.", "stop_reason": "end_turn"}
    await say(RECIPE, kitchen)
    alone = provider.requests[0]["system"]
    now = dt_util.now()
    assert f"Today is {now:%A} {now.day} {now:%B %Y}." in alone
    assert await say("next step", kitchen) == "Mix flour, eggs and milk."
    assert provider.requests[-1]["messages"] == [
        {"role": "user", "content": RECIPE},
        {"role": "assistant", "content": "Mix flour, eggs and milk."},
        {"role": "user", "content": "next step"},
    ]
    assert provider.requests[-1]["system"].startswith(alone)


@pytest.mark.parametrize(
    "text",
    [
        "next step",
        "what's next",
        "what about tomorrow",
        "and on Sunday",
        "why",
        "for how long",
        "how much milk",
        "what about for six people",
        "can I use oat milk instead",
        "who else was in it",
        "how old is he",
        "tell me more",
        "is that a lot",
        "how much is that in ounces",
        "and then",
        "so what about the oven",
        "right",
    ],
)
async def test_the_ways_people_follow_on(hass, provider, text):
    say, calls = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    assert await say(text, kitchen) == "About five metres."
    assert _questions(provider) == [RECIPE, text]
    assert _none_called(calls)


async def test_it_is_off_until_ticked(hass, provider):
    say, _ = await _setup_hidden(hass)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    await say("next step", kitchen)
    assert _questions(provider) == ["next step"]


async def test_only_the_same_speaker(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen, hall = _speaker_in(hass, "Kitchen"), _speaker_in(hass, "Hall")
    await say(RECIPE, kitchen)
    await say("next step", hall)
    assert _questions(provider) == ["next step"]
    # And with no way to tell which speaker it is, nothing is carried
    await say("what is a crumpet")
    await say("next step")
    assert _questions(provider) == ["next step"]


async def test_five_quiet_minutes_and_it_is_gone(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    _later(hass, 290)
    await say("next step", kitchen)
    assert _questions(provider) == [RECIPE, "next step"]
    _later(hass, 301)
    await hass.async_block_till_done()
    await say("next step", kitchen)
    assert _questions(provider) == ["next step"]


async def test_never_mind_forgets(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    await say("never mind", kitchen)
    await say("next step", kitchen)
    assert _questions(provider) == ["next step"]


async def test_a_talk_is_never_written_down(hass, provider, hass_storage):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    await say("next step", kitchen)
    await hass.async_block_till_done()
    assert "pancakes" not in str(hass_storage)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await say("next step", kitchen)
    assert _questions(provider) == ["next step"]


# --- the place rule holds in the middle of a talk ---------------------------

@pytest.mark.parametrize(
    "text",
    [
        "unlock the front door",
        "now do the same and unlock the front door",
        "and is the front door locked",
        "ok turn off the alarm",
        "ok, so is the garage door open",
        "right, and turn on the pond pump",
        "so who is home",
        "and when will the house be empty",
        "where is Sam",
        "text Sam the recipe",
        "turn on the pond pump",
    ],
)
async def test_a_talk_is_no_way_round_the_place_rule(hass, provider, text):
    say, calls = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say("how do door locks work", kitchen)
    assert await say(text, kitchen) == (NOT_FROM_HERE if "pump" in text else ROOM_REFUSAL)
    assert len(provider.requests) == 1
    assert _none_called(calls)
    # What was refused isn't sent with the next one either
    await say("why", kitchen)
    assert _questions(provider) == ["how do door locks work", "why"]


async def test_lights_and_sums_stay_at_home(hass, provider):
    say, calls = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await say(RECIPE, kitchen)
    await say("turn on the kitchen lamp", kitchen)
    await say("convert 6 ounces to grams", kitchen)
    assert len(calls["light"]) == 1
    await say("next step", kitchen)
    assert _questions(provider) == [RECIPE, "next step"]


async def test_each_follow_up_counts(hass, provider):
    say, _ = await _setup_hidden(hass, {**ON, CONF_DAILY_LIMIT: 2})
    kitchen = _speaker_in(hass, "Kitchen")
    for _ in range(4):
        await say("why", kitchen)
    assert len(provider.requests) == 2


async def test_a_failed_question_is_not_carried(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    provider.status = 529
    await say(RECIPE, kitchen)
    provider.status = 200
    await say("next step", kitchen)
    assert _questions(provider) == ["next step"]


# --- privacy ----------------------------------------------------------------

async def test_a_name_is_hidden_all_the_way_through_and_spoken_back(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    _add(hass, "person.ella", "Ella", "not_home")
    kitchen = _speaker_in(hass, "Kitchen")
    provider.reply = {"text": "Person A could make soup.", "stop_reason": "end_turn"}
    assert await say("what should Sam cook", kitchen) == "Sam could make soup."
    provider.reply = {"text": "Person B may like it more than Person A.", "stop_reason": "end_turn"}
    assert await say("would Ella eat it", kitchen) == "Ella may like it more than Sam."
    everything = str(provider.requests)
    assert "Sam" not in everything and "Ella" not in everything


async def test_a_person_and_a_town_are_never_sent_together(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    hass.states.async_set("zone.brighton", "0", {"friendly_name": "Brighton"})
    kitchen = _speaker_in(hass, "Kitchen")
    await say("what can we do in Brighton", kitchen)
    await say("what should Sam wear", kitchen)
    assert _questions(provider) == ["what should Person A wear"]
    await say("what can we do in Brighton", kitchen)
    assert _questions(provider) == ["what can we do in Brighton"]


async def test_sources_are_said_once_and_not_sent_back(hass, provider):
    say, _ = await _setup_hidden(hass, {CONF_CONTROLS: [*DEFAULT_CONTROLS, WEB_SEARCH, FOLLOW_UPS]})
    kitchen = _speaker_in(hass, "Kitchen")
    provider.content = [
        {
            "type": "text",
            "text": "They won 3-2.",
            "citations": [
                {
                    "type": "web_search_result_location",
                    "url": "https://www.sport.example/a",
                    "title": "Result",
                    "encrypted_index": "x",
                    "cited_text": "3-2",
                }
            ],
        }
    ]
    assert await say("who won the football", kitchen) == "They won 3-2. That's from sport.example."
    provider.content = None
    await say("who scored", kitchen)
    assert "sport.example" not in str(provider.requests[-1]["messages"])


async def test_two_questions_at_once(hass, provider):
    say, _ = await _setup_hidden(hass, ON)
    kitchen = _speaker_in(hass, "Kitchen")
    await asyncio.gather(say("why is the sky blue", kitchen), say("why is grass green", kitchen))
    assert await say("tell me more", kitchen) == "About five metres."
