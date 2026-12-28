"""What the owner ticks, through a real Home Assistant. Invented devices only."""
import pytest
from homeassistant.components import conversation
from homeassistant.core import Context, SupportsResponse
from homeassistant.data_entry_flow import InvalidData
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service
from test_entity import _add, _heating, _none_called, _setup, _speaker_in

from custom_components.inglenook.brain import OFF
from custom_components.inglenook.const import (
    CONF_API_KEY,
    CONF_CONTROLS,
    CONF_DAILY_LIMIT,
    CONF_SCENES,
    DOMAIN,
)
from custom_components.inglenook.controls import CONTROLS, DEFAULT_CONTROLS
from custom_components.inglenook.place_rule import ROOM_REFUSAL

EVERYTHING = {CONF_CONTROLS: [*CONTROLS, "questions", "web_search"]}


async def test_unticking_lights_refuses_them(hass, no_provider):
    say, calls = await _setup(hass, {CONF_CONTROLS: ["timers"]})
    assert await say("turn on the kitchen lamp") == ROOM_REFUSAL
    assert _none_called(calls)


@pytest.mark.parametrize(
    "text",
    ["unlock the front door", "open the garage door", "turn on the siren", "is the front door locked"],
)
async def test_ticking_everything_still_leaves_out_the_forbidden(hass, no_provider, text):
    say, calls = await _setup(hass, EVERYTHING)
    assert await say(text) == ROOM_REFUSAL
    assert _none_called(calls)


async def test_play_by_name(hass, no_provider):
    for ticked, expected in (("music", 0), ("play_by_name", 1)):
        say, _ = await _setup(hass, {CONF_CONTROLS: [ticked]})
        # play_media, search_media
        features = 512 | 4194304
        _add(hass, "media_player.speaker", "Speaker", "idle", "Kitchen", supported_features=features)
        er.async_get(hass).async_update_entity("media_player.speaker", supported_features=features)
        searched = async_mock_service(
            hass,
            "media_player",
            "search_media",
            response={"media_player.speaker": {"result": []}},
            supports_response=SupportsResponse.ONLY,
        )
        reply = await say("play some jazz", _speaker_in(hass, "Kitchen"))
        assert (reply == ROOM_REFUSAL) is (expected == 0)
        assert len(searched) == expected
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        await hass.config_entries.async_remove(entry.entry_id)


@pytest.mark.parametrize("ticked", [True, False])
async def test_how_warm_a_room_is(hass, no_provider, ticked):
    say, _ = await _setup(hass, {CONF_CONTROLS: ["room_temperature"] if ticked else []})
    _heating(hass, "climate.hall", "Hall radiator", "Hall")
    hass.states.async_set(
        "climate.hall", "heat", {"friendly_name": "Hall radiator", "current_temperature": 18}
    )
    reply = await say("what is the temperature in the hall")
    assert ("18" in reply) if ticked else (reply == ROOM_REFUSAL)


async def test_questions_unticked(hass, no_provider):
    say, _ = await _setup(hass, {CONF_CONTROLS: ["lights"]})
    assert await say("how tall is a giraffe") == OFF


# --- scenes -----------------------------------------------------------------

def _scene(hass, entity_id, name, members):
    _add(hass, entity_id, name, "2030-01-01T00:00:00")
    if members is not None:
        attributes = {"friendly_name": name, "entity_id": members}
        hass.states.async_set(entity_id, "2030-01-01T00:00:00", attributes)


async def test_only_picked_scenes_run(hass, no_provider):
    say, _ = await _setup(hass, {CONF_SCENES: ["scene.film"]})
    _scene(hass, "scene.film", "Film night", ["light.kitchen_lamp"])
    _scene(hass, "scene.dinner", "Dinner", ["light.kitchen_lamp"])
    ran = async_mock_service(hass, "scene", "turn_on")
    await say("activate film night")
    assert [call.data["entity_id"] for call in ran] == [["scene.film"]]
    assert await say("activate dinner") == ROOM_REFUSAL
    assert len(ran) == 1


@pytest.mark.parametrize("members", [["light.kitchen_lamp", "lock.front_door"], None])
async def test_a_picked_scene_edited_later_is_refused(hass, no_provider, members):
    say, _ = await _setup(hass, {CONF_SCENES: ["scene.film"]})
    _scene(hass, "scene.film", "Film night", members)
    ran = async_mock_service(hass, "scene", "turn_on")
    assert await say("activate film night") == ROOM_REFUSAL
    assert ran == []


# --- the settings form ------------------------------------------------------

async def _form(hass):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return entry, await hass.config_entries.options.async_init(entry.entry_id)


async def test_the_form_starts_with_todays_defaults(hass, no_provider):
    await _setup(hass)
    entry, form = await _form(hass)
    done = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert done["type"] == "create_entry"
    assert set(entry.options[CONF_CONTROLS]) == DEFAULT_CONTROLS
    assert entry.options[CONF_SCENES] == []


async def test_the_form_has_no_box_for_a_lock(hass, no_provider):
    await _setup(hass)
    _, form = await _form(hass)
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            form["flow_id"], {CONF_CONTROLS: ["locks"], CONF_DAILY_LIMIT: 5}
        )


async def test_the_form_refuses_a_scene_that_locks_up(hass, no_provider):
    await _setup(hass)
    _scene(hass, "scene.bed", "Bedtime", ["light.kitchen_lamp", "lock.front_door"])
    _, form = await _form(hass)
    form = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_SCENES: ["scene.bed"]}
    )
    assert form["errors"] == {CONF_SCENES: "bad_scene"}
    assert form["description_placeholders"] == {"scenes": "scene.bed"}


async def test_saving_the_form_takes_effect_at_once(hass, no_provider):
    say, calls = await _setup(hass)
    _, form = await _form(hass)
    await hass.config_entries.options.async_configure(form["flow_id"], {CONF_CONTROLS: ["timers"]})
    await hass.async_block_till_done()
    assert await say("turn on the kitchen lamp") == ROOM_REFUSAL
    assert _none_called(calls)


# --- the API key ------------------------------------------------------------

async def _key_form(hass, source, **extra):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": source, **extra}
    )


def _key_box(form):
    return next(box for key, box in form["data_schema"].schema.items() if key == CONF_API_KEY)


async def test_the_key_is_hidden_as_it_is_typed(hass, no_provider):
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    change = await _key_form(hass, "reconfigure", entry_id=entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    first = await _key_form(hass, "user")
    for form in (first, change):
        assert _key_box(form).config["type"] == "password"


async def test_the_key_can_be_changed_and_keeps_the_settings(hass, no_provider):
    await _setup(hass, {CONF_CONTROLS: ["timers"]})
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await _key_form(hass, "reconfigure", entry_id=entry.entry_id)
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_API_KEY: " new-key "}
    )
    assert (done["type"], done["reason"]) == ("abort", "reconfigure_successful")
    assert entry.data == {CONF_API_KEY: "new-key"}  # stray spaces from pasting go
    assert entry.options[CONF_CONTROLS] == ["timers"]


async def test_the_old_key_is_not_shown_when_changing_it(hass, no_provider):
    await _setup(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await _key_form(hass, "reconfigure", entry_id=entry.entry_id)
    (field,) = form["data_schema"].schema
    assert field.description is None
    assert entry.data[CONF_API_KEY] not in str(form)


async def test_only_one_inglenook(hass, no_provider):
    # Two would each have their own daily limit.
    await _setup(hass)
    form = await _key_form(hass, "user")
    assert (form["type"], form["reason"]) == ("abort", "single_instance_allowed")


async def test_it_can_be_set_up_with_no_key_and_then_sends_nothing(hass, no_provider):
    for domain in ("homeassistant", "conversation", "intent", "light"):
        assert await async_setup_component(hass, domain, {})
    form = await _key_form(hass, "user")
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {"name": "Nook", "level": "open"})
    await hass.async_block_till_done()
    assert done["type"] == "create_entry" and done["data"] == {CONF_API_KEY: ""}
    said = await conversation.async_converse(
        hass, "how tall is a giraffe", None, Context(), language="en", agent_id="conversation.inglenook"
    )
    assert said.response.speech["plain"]["speech"] == OFF
