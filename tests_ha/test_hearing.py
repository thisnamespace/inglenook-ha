"""Hearing a child in any room, from a sensor on the speaker. The sensor is a stand-in:
no real voice is involved. Invented names only."""
import asyncio
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from test_children import EVERYTHING
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _speaker_in

from custom_components.inglenook import hearing, manner
from custom_components.inglenook.const import CONF_ALWAYS, CONF_ASKING, CONF_CHILDREN, CONF_CONTROLS
from custom_components.inglenook.conversation import InglenookConversationEntity
from custom_components.inglenook.permission import LEARN

QUESTION = "how tall is a giraffe"
CHILD_LIGHT = {f"{cheer} Turned on the light." for cheer in manner._CHEERS}


@pytest.fixture
def kitchen(hass, home):  # noqa: F811
    """A shared kitchen, with a sensor that hears who is speaking."""

    async def start(**options):
        children = {
            "voice_sensors": ["sensor.kitchen_speaker"],
            "younger_names": ["Pip"],
            "older_names": ["Ella"],
            **options.pop("children", {}),
        }
        say, calls, _ = await home(
            {**MARY, CONF_CONTROLS: EVERYTHING, CONF_ASKING: LEARN, CONF_CHILDREN: children, **options}
        )
        speaker = _speaker_in(hass, "Kitchen")
        registry = er.async_get(hass)
        registry.async_get_or_create("sensor", "test", "k", suggested_object_id="kitchen_speaker")
        registry.async_update_entity("sensor.kitchen_speaker", device_id=speaker)

        async def ask(text, voice="unknown", device=speaker):
            hass.states.async_set("sensor.kitchen_speaker", voice, force_update=True)
            return await say(text, device)

        return ask, calls

    return start


@pytest.mark.parametrize("voice, age", [("Pip", "five to seven"), ("Ella", "eight to twelve"), ("child", "under thirteen")])
async def test_a_child_is_spoken_to_as_one_in_a_shared_room(kitchen, provider, voice, age):
    say, calls = await kitchen(**{CONF_ALWAYS: ["facts"]})
    assert await say("turn on the kitchen lamp", voice) in CHILD_LIGHT
    assert await say("unlock the front door", voice) == manner.ASK_A_GROWN_UP
    assert await say("nobody likes me", voice) == manner.TELL_A_GROWN_UP
    assert await say(QUESTION, voice) == "About five metres."
    assert age in provider.requests[0]["system"]
    assert calls["unlock"] == []
    # Whose voice it is stays at home
    assert "Pip" not in str(provider.requests) and "Ella" not in str(provider.requests)


@pytest.mark.parametrize("voice", ["Sam", "adult", "unknown", "unavailable"])
async def test_anyone_else_is_spoken_to_as_usual(kitchen, no_provider, voice):
    say, _ = await kitchen()
    assert await say("turn on the kitchen lamp", voice) == "Turned on the light"
    assert (await say(QUESTION, voice)).endswith("?")


async def test_a_short_word_after_a_child_is_still_theirs(hass, kitchen, no_provider):
    say, _ = await kitchen()
    await say("turn on the kitchen lamp", "Pip")
    assert await say("thanks") == "You're welcome!"
    # Until a grown-up is heard
    assert await say("thanks", "Sam") == "You're welcome."
    assert await say("thanks") == "You're welcome."


async def test_and_only_for_a_couple_of_minutes(kitchen, no_provider, monkeypatch):
    say, _ = await kitchen()
    await say("turn on the kitchen lamp", "Pip")
    monkeypatch.setattr(hearing, "STAYS_SECONDS", 0)
    assert await say("thanks") == "You're welcome."


async def test_a_childs_yes_does_not_answer_for_a_grown_up(kitchen, provider):
    say, _ = await kitchen()
    assert (await say(QUESTION, "Sam")).endswith("?")
    assert await say("yes go on please", "Pip") == manner.NEEDS_A_GROWN_UP
    await say("yes", "Sam")
    assert provider.requests == []


async def test_a_child_does_not_join_a_grown_ups_conversation(kitchen, provider):
    say, _ = await kitchen(**{CONF_ALWAYS: ["facts", "recipes"]})
    await say("find me a recipe for mulled wine", "Sam")
    await say("why does it do that", "Pip")
    assert "wine" not in str(provider.requests[1:])
    # And the other way round
    await say("how tall is a giraffe", "Pip")
    before = len(provider.requests)
    await say("how tall is a horse", "Sam")
    assert len(provider.requests) == before + 1
    assert len(provider.requests[-1]["messages"]) == 1


async def test_words_nobody_can_place_do_not_make_it_last_for_ever(kitchen, no_provider, monkeypatch):
    say, _ = await kitchen()
    clock = [1000.0]
    monkeypatch.setattr(hearing.Hearing, "listener", (lambda real: lambda self, who, heard, now: real(self, who, heard, clock[0]))(hearing.Hearing.listener))
    await say("hello", "child")
    clock[0] += 100
    assert await say("turn on the kitchen lamp") in CHILD_LIGHT
    clock[0] += 100  # still talking, but nobody has heard a child for over two minutes
    assert await say("turn on the kitchen lamp") == "Turned on the light"


@pytest.mark.parametrize("expected_lingering_timers", [True])  # Home Assistant tidies up its own talk later
async def test_a_command_a_child_puts_off_is_still_a_childs(hass, kitchen, no_provider, monkeypatch):
    say, _ = await kitchen()
    seen = []
    real = InglenookConversationEntity._reply

    async def look(self, user_input, chat_log):
        seen.append((user_input.text, self._listener(user_input)))
        return await real(self, user_input, chat_log)

    monkeypatch.setattr(InglenookConversationEntity, "_reply", look)
    await say("turn on the kitchen lamp in 1 second", "child")
    monkeypatch.setattr(hearing, "STAYS_SECONDS", 0)
    hass.states.async_set("sensor.kitchen_speaker", "unknown")
    for _ in range(300):
        if len(seen) > 1:
            break
        await asyncio.sleep(0.01)
    assert seen[-1] == ("turn on the kitchen lamp", manner.SOME_CHILD)
    await say("turn off the kitchen lamp in 1 second", "Sam")
    for _ in range(300):
        if len(seen) > 3:
            break
        await asyncio.sleep(0.01)
    assert seen[-1] == ("turn off the kitchen lamp", None)


async def test_a_child_cannot_follow_on_to_something_not_allowed(kitchen, provider):
    say, _ = await kitchen(**{CONF_ALWAYS: ["recipes"]})
    await say("find me a recipe for pancakes", "child")
    before = len(provider.requests)
    assert await say("and what's that film about", "child") == manner.NEEDS_A_GROWN_UP
    assert len(provider.requests) == before
    await say("how long does it take", "child")
    assert len(provider.requests) == before + 1


async def test_only_a_sensor_on_that_speaker_counts(hass, kitchen, no_provider):
    say, _ = await kitchen()
    hall = _speaker_in(hass, "Hall")
    assert await say("turn on the kitchen lamp", "Pip", hall) == "Turned on the light"
    assert await say("turn on the kitchen lamp", "Pip", None) == "Turned on the light"


async def test_what_was_heard_a_while_ago_does_not_count(kitchen, no_provider):
    say, _ = await kitchen()
    late = dt_util.utcnow() + timedelta(seconds=hearing.FRESH_SECONDS + 5)
    with patch.object(hearing.dt_util, "utcnow", return_value=late):
        assert await say("turn on the kitchen lamp", "Pip") == "Turned on the light"


async def test_a_grown_up_voice_does_not_open_up_a_childs_room(hass, kitchen, no_provider):
    from homeassistant.helpers import area_registry as ar

    area = ar.async_get(hass).async_get_or_create("Kitchen").id
    say, _ = await kitchen(children={"younger_rooms": [area]})
    assert await say("unlock the front door", "Sam") == manner.ASK_A_GROWN_UP
    assert await say(QUESTION, "Sam") == manner.NEEDS_A_GROWN_UP


async def test_a_voice_opens_nothing(kitchen, no_provider):
    say, calls = await kitchen()
    for voice in ("Sam", "adult", "Pip"):
        await say("unlock the front door", voice)
        await say("what's in my diary", voice)
    assert calls["unlock"] == []


async def test_who_was_heard_is_never_logged(kitchen, no_provider, caplog):
    say, _ = await kitchen()
    await say("turn on the kitchen lamp", "Pip")
    ours = [r.getMessage() for r in caplog.records if "inglenook" in r.name]
    assert "Pip" not in str(ours)
