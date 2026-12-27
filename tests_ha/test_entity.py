"""The place rule through a real Home Assistant: real sentences in, real service
calls out. Invented devices only."""
import asyncio
from unittest.mock import patch

import pytest
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.inglenook.const import (
    CONF_API_KEY,
    CONF_CLIMATE_MAX,
    CONF_CLIMATE_MIN,
    CONF_DAILY_LIMIT,
    DEFAULT_DAILY_LIMIT,
    DOMAIN,
)
from custom_components.inglenook.place_rule import ROOM_REFUSAL

# Every test here must work with no internet, so any call out fails the test.
pytestmark = pytest.mark.usefixtures("no_provider")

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
    for domain in ("homeassistant", "conversation", "intent", "light", "lock", "cover", "switch", "climate", "media_player"):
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
        "light_off": async_mock_service(hass, "light", "turn_off"),
        "unlock": async_mock_service(hass, "lock", "unlock"),
        "lock": async_mock_service(hass, "lock", "lock"),
        "open": async_mock_service(hass, "cover", "open_cover"),
        "switch": async_mock_service(hass, "switch", "turn_on"),
        "heat": async_mock_service(hass, "climate", "set_temperature"),
    }
    agent = hass.states.async_entity_ids("conversation")
    agent = next(a for a in agent if "inglenook" in a)

    async def say(text, device_id=None):
        result = await conversation.async_converse(
            hass, text, None, Context(), language="en", agent_id=agent, device_id=device_id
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


@pytest.mark.parametrize("asked, applied", [("20", 20), ("30", 21), ("100", 21), ("5", 16), ("0", 16)])
async def test_heating_is_held_to_the_band(hass, asked, applied):
    say, calls = await _setup(hass, BAND)
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    # Twice, because Home Assistant caches what it recognised.
    for _ in range(2):
        reply = await say(f"set the hall radiator to {asked} degrees")
        assert reply == f"Temperature set to {applied} degrees"
    assert [c.data["temperature"] for c in calls["heat"]] == [applied, applied]
    assert calls["heat"][0].data["entity_id"] == "climate.hall"


async def test_heating_for_a_whole_area_and_for_here(hass):
    say, calls = await _setup(hass, BAND)
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    _heating(hass, "climate.den", "Den radiator", "Den")
    await say("set the temperature in the den to 30 degrees")
    await say("set the temperature to 30 degrees", _speaker_in(hass, "Hall"))
    assert [(c.data["entity_id"], c.data["temperature"]) for c in calls["heat"]] == [
        ("climate.den", 21),
        ("climate.hall", 21),
    ]


async def test_two_radiators_with_one_name_uses_the_speakers_area(hass):
    say, calls = await _setup(hass, BAND)
    _heating(hass, "climate.hall", "Radiator", "Hall")
    _heating(hass, "climate.den", "Radiator", "Den")
    await say("set the radiator to 30 degrees", _speaker_in(hass, "Den"))
    assert [(c.data["entity_id"], c.data["temperature"]) for c in calls["heat"]] == [
        ("climate.den", 21)
    ]


async def test_delayed_heating_is_held_to_the_band_too(hass):
    say, calls = await _setup(hass, BAND)
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    await say("set the hall radiator to 30 degrees in 1 second", _speaker_in(hass, "Hall"))
    await asyncio.sleep(1.5)
    await hass.async_block_till_done()
    assert [c.data["temperature"] for c in calls["heat"]] == [21]


async def test_an_area_with_no_heating_moves_nothing(hass):
    say, calls = await _setup(hass, BAND)
    ar.async_get(hass).async_get_or_create("Den")
    await say("set the temperature in the den to 20 degrees")
    assert _none_called(calls)


@pytest.mark.parametrize(
    "options",
    [{CONF_CLIMATE_MIN: 21, CONF_CLIMATE_MAX: 16}, {CONF_CLIMATE_MAX: 21}],
)
async def test_a_bad_band_keeps_heating_off_voice(hass, options):
    say, calls = await _setup(hass, options)
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    assert await say("set the hall radiator to 20 degrees") == ROOM_REFUSAL
    assert _none_called(calls)


async def test_heating_stays_off_voice_in_fahrenheit(hass):
    # The band is in Celsius. Applied to Fahrenheit it would ask for 21F.
    hass.config.units = US_CUSTOMARY_SYSTEM
    say, calls = await _setup(hass, BAND)
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    assert await say("set the hall radiator to 70 degrees") == ROOM_REFUSAL
    assert _none_called(calls)


async def test_options_reject_a_band_the_wrong_way_round(hass):
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_CLIMATE_MIN: 25, CONF_CLIMATE_MAX: 15}
    )
    assert flow["errors"] == {"base": "bad_band"}
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_CLIMATE_MIN: 15, CONF_CLIMATE_MAX: 25}
    )
    assert flow["type"] == "create_entry"
    assert entry.options[CONF_CLIMATE_MIN] == 15.0
    assert entry.options[CONF_CLIMATE_MAX] == 25.0
    assert entry.options[CONF_DAILY_LIMIT] == DEFAULT_DAILY_LIMIT


def _add(hass, entity_id, name, state, area=None, aliases=(), **attrs):
    """Register an exposed device, with an area and aliases if given."""
    domain, object_id = entity_id.split(".")
    registry = er.async_get(hass)
    registry.async_get_or_create(
        domain, "test", object_id, suggested_object_id=object_id, original_name=name
    )
    if area:
        area_id = ar.async_get(hass).async_get_or_create(area).id
        registry.async_update_entity(entity_id, area_id=area_id)
    if aliases:
        registry.async_update_entity(entity_id, aliases=[er.COMPUTED_NAME, *aliases])
    hass.states.async_set(entity_id, state, {"friendly_name": name, **attrs})
    async_expose_entity(hass, conversation.DOMAIN, entity_id, True)


def _heating(hass, entity_id, name, area):
    _add(hass, entity_id, name, "heat", area, min_temp=5, max_temp=35, supported_features=1)
    er.async_get(hass).async_update_entity(entity_id, supported_features=1)


def _speaker_in(hass, area):
    """A room speaker in the given area. Home Assistant uses its area to choose
    between two devices with the same name."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "speaker")}
    )
    area_id = ar.async_get(hass).async_get_or_create(area).id
    devices.async_update_device(device.id, area_id=area_id)
    return device.id


@pytest.mark.parametrize("light_first", [True, False])
@pytest.mark.parametrize("text", ["turn on the side", "turn off the side"])
async def test_a_light_and_a_lock_with_the_same_name(hass, text, light_first):
    say, calls = await _setup(hass)
    pair = [("light.side", "off", "Hall"), ("lock.side", "locked", "Kitchen")]
    for entity_id, state, area in pair if light_first else reversed(pair):
        _add(hass, entity_id, "Side", state, area)
    speaker = _speaker_in(hass, "Kitchen")
    assert await say(text, speaker) == ROOM_REFUSAL
    assert _none_called(calls)


async def test_a_lock_whose_alias_is_a_lights_name(hass):
    say, calls = await _setup(hass)
    _add(hass, "light.side", "Side", "off", "Hall")
    _add(hass, "lock.back", "Back door", "locked", "Kitchen", aliases=["Side"])
    speaker = _speaker_in(hass, "Kitchen")
    assert await say("turn off the side", speaker) == ROOM_REFUSAL
    assert _none_called(calls)


@pytest.mark.parametrize("text", ["open the workshop", "turn on the workshop"])
async def test_a_light_and_a_garage_door_with_the_same_name(hass, text):
    say, calls = await _setup(hass)
    _add(hass, "light.workshop", "Workshop", "off", "Hall")
    _add(hass, "cover.workshop", "Workshop", "closed", "Kitchen", device_class="garage")
    speaker = _speaker_in(hass, "Kitchen")
    assert await say(text, speaker) == ROOM_REFUSAL
    assert _none_called(calls)


async def test_a_light_answers_to_its_alias(hass):
    say, calls = await _setup(hass)
    _add(hass, "light.side", "Side", "off", aliases=["Reading light"])
    await say("turn on the reading light")
    assert len(calls["light"]) == 1


async def test_a_delayed_command_meets_the_guard_when_it_runs(hass):
    # "Unlock it in one second" is a timer to Home Assistant, which later runs
    # the words again through this same agent.
    say, calls = await _setup(hass)
    speaker = _speaker_in(hass, "Kitchen")
    real, replies = conversation.async_converse, []

    async def spy(*args, **kwargs):
        result = await real(*args, **kwargs)
        replies.append(result.response.speech["plain"]["speech"])
        return result

    with patch.object(conversation, "async_converse", spy):
        await say("unlock the front door in 1 second", speaker)
        await asyncio.sleep(1.5)
        await hass.async_block_till_done()
    assert replies[-1] == ROOM_REFUSAL and len(replies) == 2
    assert _none_called(calls)


async def test_pause_without_naming_a_player(hass):
    say, calls = await _setup(hass)
    _add(hass, "media_player.speaker", "Speaker", "playing", "Kitchen", supported_features=1)
    er.async_get(hass).async_update_entity("media_player.speaker", supported_features=1)
    paused = async_mock_service(hass, "media_player", "media_pause")
    assert await say("pause the music", _speaker_in(hass, "Kitchen")) != ROOM_REFUSAL
    assert len(paused) == 1


@pytest.mark.parametrize("text", ["what time is it", "what's the date", "never mind"])
async def test_harmless_built_ins_are_not_refused(hass, text):
    say, calls = await _setup(hass)
    assert await say(text) != ROOM_REFUSAL
    assert _none_called(calls)
