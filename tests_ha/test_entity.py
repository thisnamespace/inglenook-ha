"""The place rule through a real Home Assistant: real sentences in, real service
calls out. Invented devices only."""
import pytest
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.inglenook.const import (
    CONF_API_KEY,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    DOMAIN,
)
from custom_components.inglenook.place_rule import ROOM_REFUSAL

DEVICES = {
    "light.kitchen_lamp": ("Kitchen lamp", "off", {}),
    "lock.front_door": ("Front door", "locked", {}),
    "cover.garage": ("Garage door", "closed", {"device_class": "garage", "supported_features": 3}),
    "switch.siren": ("Siren", "off", {}),
    "climate.kitchen": (
        "Kitchen heating",
        "heat",
        {"supported_features": 1, "min_temp": 5, "max_temp": 35, "temperature": 19},
    ),
}


async def _setup(hass, options=None):
    for domain in ("homeassistant", "conversation", "intent", "light", "lock", "cover", "switch", "climate"):
        assert await async_setup_component(hass, domain, {})
    for entity_id, (name, state, attrs) in DEVICES.items():
        hass.states.async_set(entity_id, state, {"friendly_name": name, **attrs})
        # Worst case: everything has been exposed by mistake.
        async_expose_entity(hass, conversation.DOMAIN, entity_id, True)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_KEY: "test"}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    calls = {
        "light": async_mock_service(hass, "light", "turn_on"),
        "unlock": async_mock_service(hass, "lock", "unlock"),
        "lock": async_mock_service(hass, "lock", "lock"),
        "open": async_mock_service(hass, "cover", "open_cover"),
        "switch": async_mock_service(hass, "switch", "turn_on"),
        "heat": async_mock_service(hass, "climate", "set_temperature"),
    }
    agent = hass.states.async_entity_ids("conversation")
    agent = next(a for a in agent if "inglenook" in a)

    async def say(text):
        result = await conversation.async_converse(
            hass, text, None, Context(), language="en", agent_id=agent
        )
        await hass.async_block_till_done()
        return result.response.speech.get("plain", {}).get("speech", "")

    return say, calls


def _none_called(calls):
    return {k: len(v) for k, v in calls.items() if v} == {}


async def test_a_light_works(hass):
    say, calls = await _setup(hass)
    await say("turn on the kitchen lamp")
    assert len(calls["light"]) == 1


@pytest.mark.parametrize(
    "text",
    ["unlock the front door", "lock the front door", "open the garage door", "turn on the siren"],
)
async def test_forbidden_is_refused_and_nothing_moves(hass, text):
    say, calls = await _setup(hass)
    assert await say(text) == ROOM_REFUSAL
    assert _none_called(calls)


async def test_heating_is_refused_without_a_band(hass):
    say, calls = await _setup(hass)
    assert await say("set the kitchen heating to 20 degrees") == ROOM_REFUSAL
    assert _none_called(calls)


BAND = {CONF_CLIMATE_MIN: 16, CONF_CLIMATE_MAX: 21}


async def test_heating_is_refused_even_with_a_band_for_now(hass):
    # Climate by voice is descoped until the clamp handler exists.
    say, calls = await _setup(hass, BAND)
    assert await say("set the kitchen heating to 20 degrees") == ROOM_REFUSAL
    assert _none_called(calls)


async def test_a_light_and_a_lock_with_the_same_name(hass):
    say, calls = await _setup(hass)
    hass.states.async_set("lock.lamp_two", "locked", {"friendly_name": "Porch"})
    hass.states.async_set("light.lamp_two", "off", {"friendly_name": "Porch"})
    for e in ("lock.lamp_two", "light.lamp_two"):
        async_expose_entity(hass, conversation.DOMAIN, e, True)
    await say("turn on the porch")
    assert not calls["unlock"] and not calls["lock"]


async def test_a_general_question_does_nothing(hass):
    say, calls = await _setup(hass)
    assert await say("how tall is a giraffe") != ROOM_REFUSAL
    assert _none_called(calls)
