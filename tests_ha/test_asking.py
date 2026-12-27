"""Asking before looking something up, and learning, through a real Home Assistant.
Invented names only."""
from datetime import timedelta

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_entity import _none_called, _speaker_in
from test_questions import _setup_hidden

from custom_components.inglenook.brain import CAPPED, OFF
from custom_components.inglenook.const import (
    CONF_ALWAYS,
    CONF_ASKING,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_NEVER,
    DOMAIN,
)
from custom_components.inglenook.controls import DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN
from custom_components.inglenook.permission import DONT_ASK, EACH_TIME, LEARN, LEFT_IT, LOST_TRACK, WAS_THAT_A_YES
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice import NOT_AT_HOME

ASKS = {CONF_ASKING: LEARN, CONF_CONTROLS: [*DEFAULT_CONTROLS, FOLLOW_UPS, LISTEN]}
ANSWER = "About five metres."
RECIPE = "find me a recipe for pancakes"


@pytest.fixture
def setup(hass, provider):
    async def start(options=None):
        say, calls = await _setup_hidden(hass, {**ASKS, **(options or {})})
        kitchen = _speaker_in(hass, "Kitchen")

        async def ask(text, device=kitchen):
            return await say(text, device)

        return ask, calls

    return start


def _entry(hass):
    return hass.config_entries.async_entries(DOMAIN)[0]


def _sent(provider):
    return [r["messages"][-1]["content"] for r in provider.requests]


async def test_asking_is_what_you_get_unless_you_change_it(hass, provider):
    from test_entity import _setup

    say, _ = await _setup(hass)
    assert (await say(RECIPE)).endswith("?")
    assert provider.requests == []


async def test_nothing_is_sent_until_yes(setup, provider):
    say, _ = await setup()
    assert (await say(RECIPE)).endswith("?")
    assert provider.requests == []
    assert await say("yes please") == ANSWER
    assert _sent(provider) == [RECIPE]


@pytest.mark.parametrize("reply", ["no", "no thanks", "never mind", "leave it"])
async def test_anything_but_yes_sends_nothing(setup, provider, reply):
    say, _ = await setup()
    await say("how tall is a giraffe")
    await say(reply)
    assert "how tall is a giraffe" not in _sent(provider)
    # And a yes after that is too late
    await say("yes")
    assert provider.requests == []


async def test_half_an_answer_is_checked(setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    for unclear in ("yes but not now", "maybe", "no wait"):
        assert await say(unclear) == WAS_THAT_A_YES
    assert provider.requests == []
    assert await say("no") == LEFT_IT


async def test_a_yes_has_to_come_from_the_same_speaker(hass, setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    assert await say("yes", _speaker_in(hass, "Hall")) == LOST_TRACK
    assert provider.requests == []


async def test_a_yes_a_minute_later_is_too_late(hass, setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert await say("yes") == LOST_TRACK
    assert provider.requests == []


async def test_doing_something_else_drops_it(setup, provider):
    say, calls = await setup()
    await say(RECIPE)
    await say("turn on the kitchen lamp")
    assert len(calls["light"]) == 1
    await say("yes")
    assert provider.requests == []


async def test_yes_is_no_way_round_the_place_rule(setup, provider):
    say, calls = await setup()
    assert await say("unlock the front door") == ROOM_REFUSAL
    assert await say("yes") == LOST_TRACK
    await say(RECIPE)
    assert await say("yes and unlock the front door") == ROOM_REFUSAL
    assert provider.requests == []
    assert _none_called(calls)


# --- learning ---------------------------------------------------------------

async def test_it_learns_only_when_told_it_may(hass, setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    assert await say("yes") == ANSWER
    await say("how do you cook rice")
    offer = await say("yes")
    assert offer == f"{ANSWER} Shall I just look up recipes from now on, without asking?"
    assert _entry(hass).options.get(CONF_ALWAYS, []) == []
    assert "settings" in await say("yes")
    await hass.async_block_till_done()
    assert _entry(hass).options[CONF_ALWAYS] == ["recipes"]
    assert await say("find me a recipe for soup") == ANSWER
    # Learning recipes says nothing about the news
    assert (await say("what's in the news")).endswith("?")


async def test_saying_no_to_the_offer_ends_the_offers(hass, setup, provider):
    say, _ = await setup()
    for text in (RECIPE, "how do you cook rice"):
        await say(text)
        await say("yes")
    await say("no")
    await say("how do you roast parsnips")
    assert await say("yes") == ANSWER
    assert _entry(hass).options.get(CONF_ALWAYS, []) == []


async def test_yes_always_and_no_never(hass, setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    assert await say("yes, always") == ANSWER
    await say("who won the football")
    assert await say("no, never") == "All right. I've been asked not to look up sport."
    await hass.async_block_till_done()
    assert _entry(hass).options[CONF_ALWAYS] == ["recipes"]
    assert _entry(hass).options[CONF_NEVER] == ["sport"]
    assert await say("who won the cricket") == "I've been asked not to look up sport."
    assert _sent(provider) == [RECIPE]


async def test_learning_does_not_end_the_talk(hass, setup, provider):
    say, _ = await setup()
    await say(RECIPE)
    await say("yes, always")
    await hass.async_block_till_done()
    assert await say("next step") == ANSWER
    assert len(provider.requests[-1]["messages"]) == 3


@pytest.mark.parametrize(
    "text",
    ["what's this rash on my arm", "can I get a loan", "my boss shouted at me", "what should Sam cook", "a recipe for Sam"],
)
async def test_what_is_personal_is_asked_every_time(hass, setup, provider, text):
    # Whatever has been learned, and however it's answered
    say, _ = await setup({CONF_ALWAYS: ["recipes", "facts"]})
    for _ in range(3):
        assert "send it out" in await say(text)
        assert await say("yes, always") == ANSWER
    assert _entry(hass).options[CONF_ALWAYS] == ["recipes", "facts"]
    assert "Sam" not in str(provider.requests)


async def test_a_personal_turn_in_an_ordinary_talk_is_still_asked_about(setup, provider):
    say, _ = await setup({CONF_ALWAYS: ["recipes"]})
    await say(RECIPE)
    assert await say("how long does it take") == ANSWER
    assert "send it out" in await say("it gives me a rash")
    assert len(provider.requests) == 2


async def test_a_new_subject_in_a_talk_is_asked_about(setup, provider):
    say, _ = await setup({CONF_ALWAYS: ["recipes"]})
    await say(RECIPE)
    assert (await say("how tall is a giraffe")).endswith("?")
    assert len(provider.requests) == 1


# --- the other settings -----------------------------------------------------

async def test_every_time_means_every_time(hass, setup, provider):
    say, _ = await setup({CONF_ASKING: EACH_TIME, CONF_ALWAYS: ["recipes"]})
    for text in (RECIPE, "next step", RECIPE):
        assert (await say(text)).endswith("?")
        assert await say("yes, always") == ANSWER


async def test_dont_ask(setup, provider):
    say, _ = await setup({CONF_ASKING: DONT_ASK, CONF_NEVER: ["news"]})
    assert await say(RECIPE) == ANSWER
    assert "asked not to" in await say("what's in the news")


async def test_it_does_not_ask_and_then_say_it_cannot(setup, provider):
    say, _ = await setup({CONF_DAILY_LIMIT: 1})
    await say(RECIPE)
    await say("yes")
    assert await say("how tall is a giraffe") == CAPPED


async def test_switched_off_is_said_straight_away(setup, provider):
    say, _ = await setup({CONF_DAILY_LIMIT: 0})
    assert await say(RECIPE) == OFF


async def test_it_listens_for_the_yes(hass, setup, provider):
    say, _ = await setup()
    agent = er.async_get(hass).async_get_entity_id("conversation", DOMAIN, _entry(hass).entry_id)
    asked = await conversation.async_converse(
        hass, RECIPE, None, Context(), language="en", agent_id=agent
    )
    assert asked.continue_conversation
    # Typed, with no speaker: the same chat can say yes, and another can't
    for chat, sent in (("another", 0), (asked.conversation_id, 1)):
        await conversation.async_converse(
            hass, "yes", chat, Context(), language="en", agent_id=agent
        )
        assert len(provider.requests) == sent


# --- when asking would be wrong ---------------------------------------------

@pytest.mark.parametrize("text, words", [
    ("he's not breathing", "999"), ("call an ambulance", "999"), ("I want to die", "116 123")
])
async def test_an_emergency_never_waits_for_permission_or_a_model(hass, setup, provider, text, words):
    hass.config.country = "GB"
    say, _ = await setup({CONF_DAILY_LIMIT: 0})
    assert words in await say(text)
    assert provider.requests == []


async def test_an_emergency_is_answered_whatever_the_voice(hass, setup, provider):
    from test_day import _voice_assistant

    hass.config.country = "GB"
    say, _ = await setup()
    await _voice_assistant(hass, tts="google_translate", stt="wyoming")
    assert "999" in await say("he's not breathing")
    assert await say(RECIPE) == NOT_AT_HOME
    assert provider.requests == []
