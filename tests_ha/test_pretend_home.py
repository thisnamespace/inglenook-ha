"""The invented home in tools/pretend_home, with Inglenook in it. It's what somebody tries
first, so it has to work with one line in the settings."""
from pathlib import Path

import custom_components
import pytest
from homeassistant.components import assist_pipeline
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.loader import DATA_CUSTOM_COMPONENTS
from homeassistant.setup import async_setup_component
from homeassistant.util import slugify
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.inglenook import manner
from custom_components.inglenook.const import CONF_CHILDREN, CONF_CONTROLS, CONF_FAMILY, DOMAIN
from custom_components.inglenook.controls import ANNOUNCE, CONTROLS, WATCH
from custom_components.inglenook.place_rule import ROOM_REFUSAL

pytestmark = pytest.mark.usefixtures("no_provider")
TOOLS = str(Path(__file__).parents[1] / "tools")


@pytest.fixture
async def pretend(hass, monkeypatch):
    monkeypatch.setattr(custom_components, "__path__", [*custom_components.__path__, TOOLS])
    hass.data.pop(DATA_CUSTOM_COMPONENTS, None)
    for each in ("homeassistant", "http", "media_source"):
        assert await async_setup_component(hass, each, {})
    assert await async_setup_component(hass, "pretend_home", {"pretend_home": None})
    await hass.async_block_till_done()
    ella = ar.async_get(hass).async_get_or_create("Ella's room").id
    entry = MockConfigEntry(
        domain=DOMAIN, data={"api_key": ""},
        options={CONF_CONTROLS: [*CONTROLS, ANNOUNCE, WATCH], CONF_FAMILY: ["Ella", "Sam"], CONF_CHILDREN: {"younger_rooms": [ella], "music_by_name": True}},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    voice = er.async_get(hass).async_get_entity_id("tts", "pretend_home", "pretend_voice")
    await assist_pipeline.async_update_pipeline(
        hass, assist_pipeline.async_get_pipeline(hass), conversation_engine="conversation.inglenook", tts_engine=voice, tts_language="en"
    )
    await hass.async_block_till_done()

    async def say(room, text):
        name = slugify(room)
        await hass.services.async_call("text", "set_value", {"entity_id": f"text.say_in_{name}", "value": text}, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
        return hass.states.get(f"sensor.heard_in_{name}").state

    return say


async def test_everything_in_it_can_be_tried(hass, pretend):
    say, state = pretend, lambda each: hass.states.get(each)
    assert await say("Kitchen", "open the blinds") == "Opening the blinds"
    assert await say("Kitchen", "blinds halfway") and state("cover.kitchen_blind").attributes["current_position"] == 50
    assert await say("Study", "curtains halfway") == "Those can only open or close all the way."
    for text in ("open the garage door", "open the side gate", "open the garage shutter", "open the mystery cover"):
        assert await say("Kitchen", text) == ROOM_REFUSAL
    assert {state(f"cover.{each}").state for each in ("garage_door", "side_gate", "garage_shutter", "mystery_cover")} == {"closed"}
    assert await say("Kitchen", "fan to 40 percent") == "Speed set" and state("fan.kitchen_fan").attributes["percentage"] == 40
    assert await say("Kitchen", "fan faster") == "The fan's faster now." and state("fan.kitchen_fan").attributes["percentage"] == 60
    assert await say("Study", "fan faster") == "That fan only has one speed."


async def test_the_music_and_the_series(hass, pretend):
    say = pretend
    assert await say("Kitchen", "play Paper Boats by The Larks") == "Playing Paper Boats."
    assert await say("Study", "play my cooking playlist") == "Playing Cooking."
    assert await say("Study", "put the radio on") == "Playing Harbour FM."
    assert await say("Kitchen", "play some jazz") == "Playing Smooth Jazz."
    assert await say("Kitchen", "play the tin robot") == "I can't find the tin robot to play here."
    assert await say("Ella's room", "play the rude song") == manner.COULD_NOT
    assert await say("Ella's room", "play Paper Boats") == "Here's Paper Boats!"
    assert await say("Den", "next episode") == "Here's the next episode."
    assert hass.states.get("media_player.den_tv").attributes["media_title"] == "Fog"
    assert await say("Study", "next episode") == "I can't skip to the next episode on the Study TV from here. You'll need its remote."


async def test_a_message_there_and_back(hass, pretend):
    say, heard = pretend, lambda room: hass.states.get(f"sensor.heard_in_{room}").state
    assert await say("Kitchen", "ask Sam in the study if he wants tea") == "I've asked in the study."
    assert heard("study") == "A question from the Kitchen. Do you want tea?"
    assert await say("Study", "tell them yes") == "I've told the kitchen."
    assert heard("kitchen") == "An answer from the Study. Yes."


async def test_the_doors_and_the_alarm_from_a_linked_phone(hass, pretend):
    """With the home's own code typed in, and never from a room."""
    from custom_components.inglenook.home_control import Control, choices
    from custom_components.inglenook.home_link import May, Phone

    say = pretend
    for text in ("unlock the porch door", "unlock the back door", "disarm the house alarm", "open the garage door"):
        assert await say("Kitchen", text) == ROOM_REFUSAL
    doors = {each for each, _, _ in choices(hass)}
    assert doors == {"lock.porch_door", "lock.back_door", "cover.garage_door", "cover.side_gate", "alarm_control_panel.house_alarm"}
    phone = Phone("sam", "Sam's iPhone", "person.sam", child=False, linked=True, may=May(things=frozenset(doors)))
    control = Control(hass, hass.config_entries.async_entries(DOMAIN)[0])
    await control.async_load()
    await control.phones_changed([phone])
    can = {each["id"]: each["can"] for each in (await control.answer(phone, "things", {}))["things"]}
    assert can["lock.porch_door"] == ["lock", "unlock"] and can["lock.back_door"] == can["alarm_control_panel.house_alarm"] == []
    er.async_get(hass).async_update_entity_options("alarm_control_panel.house_alarm", "alarm_control_panel", {"default_code": "1234"})
    await hass.async_block_till_done()
    for thing, act, state in (
        ("lock.porch_door", "unlock", {"secure": False}), ("cover.garage_door", "open", {"secure": False}), ("cover.garage_door", "close", {"secure": True}),
        ("alarm_control_panel.house_alarm", "arm_away", {"mode": "away"}), ("alarm_control_panel.house_alarm", "disarm", {"mode": "off"}),
    ):
        given = (await control.answer(phone, "ready", {"thing": thing, "act": act}))["pass"]
        body = {"thing": thing, "act": act, "pass": given, "checked": "biometric", "checked_at": "2026-12-30T18:05:02Z"}
        (result,) = (await control.answer(phone, "secure", body))["results"]
        assert result["ok"] and result["state"] == state
    await control.async_close()


async def test_the_porch_door_is_the_lock_that_used_to_be_called_the_front_door(hass, pretend):
    """It clashed with the trial's own front door. A home that has it already gets the new name
    on the same lock, and not a second one beside it."""
    assert er.async_get(hass).async_get("lock.porch_door").unique_id == "pretend_front_door"
    assert "Front door" not in {each.name for each in hass.states.async_all("lock")}
