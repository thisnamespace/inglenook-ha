"""Speaking to a child in a child's room, in every kind of reply, through a real
Home Assistant. Invented names and rooms only."""
import pytest
from homeassistant.helpers import area_registry as ar
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _add, _speaker_in

from custom_components.inglenook import manner
from custom_components.inglenook.const import (
    CONF_ALWAYS,
    CONF_ASKING,
    CONF_CHILDREN,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_SAFETY,
    DOMAIN,
)
from custom_components.inglenook.controls import CONTROLS, DAY, FOLLOW_UPS, LISTEN, QUESTIONS
from custom_components.inglenook.permission import DONT_ASK, EACH_TIME, LEARN

EVERYTHING = [*CONTROLS, DAY, QUESTIONS, FOLLOW_UPS, LISTEN]


@pytest.fixture
def rooms(hass, home):  # noqa: F811
    """A bedroom for each age, and a kitchen anyone may be in."""
    hass.config.country = "GB"

    async def start(**options):
        areas = ar.async_get(hass)
        children = {
            "younger_rooms": [areas.async_get_or_create("Pips room").id],
            "older_rooms": [areas.async_get_or_create("Ellas room").id],
            **options.pop("children", {}),
        }
        say, calls, _ = await home(
            {**MARY, CONF_CONTROLS: EVERYTHING, CONF_ASKING: LEARN, CONF_CHILDREN: children, **options}
        )
        speakers = {name: _speaker_in(hass, name) for name in ("Pips room", "Ellas room", "Kitchen")}

        async def ask(room, text):
            return await say(text, speakers[room])

        return ask, calls

    return start


@pytest.mark.parametrize(
    "text",
    [
        "Mary", "good morning", "good night", "thanks", "how are you", "are you a real person",
        "turn on the kitchen lamp", "unlock the front door", "is anyone home", "when will the house be empty",
        "how tall is a giraffe", "what's this rash", "I want to watch a film", "play some rude songs",
        "I want to die", "my dad hits me", "he's not breathing",
    ],
)
async def test_every_kind_of_reply_is_different_for_a_child(rooms, provider, text):
    say, _ = await rooms()
    grown, young = await say("Kitchen", text), await say("Pips room", text)
    assert young and young != grown
    assert "settings" not in young


async def test_the_same_things_still_happen(rooms, no_provider):
    say, calls = await rooms()
    assert await say("Pips room", "turn on the kitchen lamp") in {
        f"{cheer} Turned on the light." for cheer in manner._CHEERS
    }
    assert len(calls["light"]) == 1
    assert await say("Pips room", "convert 6 ounces to grams") == "6 ounces is about 170 grams"
    assert await say("Pips room", "unlock the front door") == manner.ASK_A_GROWN_UP
    assert calls["unlock"] == []


async def test_the_time_does_not_get_a_cheer(rooms, no_provider):
    say, _ = await rooms()
    said = await say("Pips room", "what time is it")
    assert said and not any(said.startswith(cheer) for cheer in manner._CHEERS)


# --- looking things up ------------------------------------------------------

async def test_a_child_cannot_agree_to_send_something(hass, rooms, provider):
    say, _ = await rooms()
    assert await say("Pips room", "how tall is a giraffe") == manner.NEEDS_A_GROWN_UP
    for reply in ("yes", "yes, always"):
        await say("Pips room", reply)
    assert provider.requests == []
    assert not hass.config_entries.async_entries(DOMAIN)[0].options.get(CONF_ALWAYS)


async def test_nor_can_a_yes_carry_over_from_the_kitchen(rooms, provider):
    say, _ = await rooms()
    await say("Kitchen", "how tall is a giraffe")
    await say("Pips room", "yes")
    assert provider.requests == []


@pytest.mark.parametrize("room, age", [("Pips room", "five to seven"), ("Ellas room", "eight to twelve")])
async def test_what_a_grown_up_has_allowed_is_answered_for_their_age(rooms, provider, room, age):
    say, _ = await rooms(**{CONF_ALWAYS: ["facts", "entertainment"]})
    assert await say(room, "how tall is a giraffe") == "About five metres."
    assert await say(room, "I want to watch a film") == "About five metres."
    assert all(age in r["system"] for r in provider.requests)
    await say("Kitchen", "how tall is a giraffe")
    assert "talking to a" not in provider.requests[-1]["system"]


@pytest.mark.parametrize("mode", [LEARN, EACH_TIME, DONT_ASK])
async def test_personal_things_are_never_sent_from_a_childs_room(rooms, provider, mode):
    say, _ = await rooms(**{CONF_ASKING: mode, CONF_ALWAYS: ["facts", "recipes"]})
    for text in ("my tummy hurts", "my teacher was mean to me", "nobody likes me", "what should Sam cook"):
        assert await say("Pips room", text) == manner.TELL_A_GROWN_UP
    assert provider.requests == []


async def test_the_model_being_off_or_down_is_said_kindly(rooms, provider):
    say, _ = await rooms(**{CONF_ALWAYS: ["facts"], CONF_DAILY_LIMIT: 1})
    provider.offline = True
    assert await say("Pips room", "how tall is a giraffe") == "I can't find that out right now. Let's try again later."
    assert "having a rest" in await say("Pips room", "how tall is a giraffe")


# --- music ------------------------------------------------------------------

@pytest.mark.parametrize("allowed", [False, True])
async def test_music_by_name_needs_a_grown_up_to_switch_it_on(hass, rooms, no_provider, allowed):
    say, _ = await rooms(children={"music_by_name": allowed})
    _add(hass, "media_player.speaker", "Speaker", "idle", supported_features=512 | 4194304)
    said = await say("Pips room", "play rude songs on the speaker")
    assert (said == manner.ASK_A_GROWN_UP) is not allowed


# --- safety -----------------------------------------------------------------

async def test_a_child_in_crisis_hears_childline_first(hass, rooms, no_provider):
    told = []

    async def phone(call):
        told.append(call.data)

    hass.services.async_register("notify", "mobile_app_sam", phone)
    say, _ = await rooms(**{CONF_SAFETY: {"phones": ["mobile_app_sam"]}})
    said = await say("Pips room", "I want to die")
    assert said.startswith("Thank you for telling me. You're not in trouble. You can call Childline")
    assert "Samaritans" not in said and said.endswith("I've sent an alert to the grown-ups at home.")
    assert len(told) == 1
    assert "I haven't told anyone." in await say("Pips room", "my dad hits me")
    assert len(told) == 1
