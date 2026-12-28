"""Is the guard still in the way? Through a real Home Assistant, with invented devices."""
import asyncio
from unittest.mock import patch

import pytest
from homeassistant.components.assist_pipeline import async_get_pipelines, async_update_pipeline
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from test_entity import _setup

from custom_components.inglenook import guard_check, wiring
from custom_components.inglenook.const import DOMAIN
from custom_components.inglenook.routing import RoomGuard
from custom_components.inglenook.voice_words import NOT_GUARDED

pytestmark = pytest.mark.usefixtures("no_provider")


def _issues(hass):
    return {issue for domain, issue in ir.async_get(hass).issues if domain == DOMAIN}


async def _with_pipeline(hass, **more):
    for each in ("homeassistant", "assist_pipeline"):
        assert await async_setup_component(hass, each, {})
    say, calls = (await _setup(hass))[:2]
    agent = er.async_get(hass).async_get_entity_id(
        "conversation", DOMAIN, hass.config_entries.async_entries(DOMAIN)[0].entry_id
    )
    (pipeline,) = async_get_pipelines(hass)
    await async_update_pipeline(hass, pipeline, conversation_engine=agent, stt_engine=None, tts_engine=None, **more)
    await hass.async_block_till_done()
    return say, calls


async def test_it_works_and_nothing_was_carried_out(hass):
    say, calls = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") != NOT_GUARDED
    assert len(calls["light"]) == 1 and _issues(hass) == set()
    assert not any(calls[each] for each in ("unlock", "lock", "open", "switch", "heat"))


async def test_the_check_does_try_the_lock(hass):
    await _setup(hass)
    asked = [sentence for _, sentence in guard_check._sentences(hass)]
    assert asked[0] == "unlock Front door" and "open Garage door" in asked and "turn on Siren" in asked


async def test_a_switch_that_sounds_like_the_rooms_lights(hass):
    """"Turn on kitchen lights" can also mean every light in the kitchen, and that's allowed."""
    from homeassistant.components import conversation
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
    from homeassistant.helpers import area_registry as ar

    assert await async_setup_component(hass, "homeassistant", {})
    kitchen = ar.async_get(hass).async_get_or_create("Kitchen")
    lamp = er.async_get(hass).async_get_or_create("light", "test", "a", suggested_object_id="spot")
    er.async_get(hass).async_update_entity(lamp.entity_id, area_id=kitchen.id)
    hass.states.async_set(lamp.entity_id, "off", {"friendly_name": "Spot"})
    hass.states.async_set("switch.kitchen_light", "off", {"friendly_name": "Kitchen lights"})
    for each in (lamp.entity_id, "switch.kitchen_light"):
        async_expose_entity(hass, conversation.DOMAIN, each, True)
    say, _ = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") != NOT_GUARDED


async def test_a_guard_that_lets_a_lock_through_stops_everything(hass):
    real = RoomGuard.__call__

    def lets_it_through(self, result):
        return False if "Turn" in result.intent.name or "Lock" in result.intent.name else real(self, result)

    with patch.object(RoomGuard, "__call__", lets_it_through):
        say, calls = (await _setup(hass))[:2]
        for asked in ("unlock the front door", "turn on the kitchen lamp", "how tall is a giraffe"):
            assert await say(asked) == NOT_GUARDED
    assert not any(calls.values()) and _issues(hass) == {guard_check.BROKEN}


async def test_if_an_update_turned_the_filter_round(hass):
    from homeassistant.components.conversation.default_agent import DefaultAgent

    real = DefaultAgent.async_handle_intents

    async def turned_round(self, user_input, chat_log, *, intent_filter=None):
        return await real(self, user_input, chat_log, intent_filter=lambda r: not intent_filter(r))

    with patch.object(DefaultAgent, "async_handle_intents", turned_round):
        say, calls = (await _setup(hass))[:2]
        assert await say("unlock the front door") == NOT_GUARDED
    assert not any(calls.values())


async def test_if_an_update_took_something_away(hass):
    from homeassistant.components.conversation.default_agent import DefaultAgent

    with patch.object(DefaultAgent, "async_recognize_intents", side_effect=TypeError):
        say, _ = (await _setup(hass))[:2]
        assert await say("turn on the kitchen lamp") == NOT_GUARDED
        assert _issues(hass) == {guard_check.UNSURE}  # not "it didn't hold", which nobody knows
    assert await say("turn on the kitchen lamp") != NOT_GUARDED  # and it tries again by itself
    assert _issues(hass) == set()


async def test_a_home_with_nothing_to_unlock_is_still_tested(hass):
    """With no lock shown to a room there was nothing to try, so anything passed."""
    def lets_locks_through(self, result):
        return getattr(result.entities.get("domain"), "value", "") != "lock"

    await _setup(hass)
    with patch.object(RoomGuard, "__call__", lets_locks_through), patch.object(guard_check, "_sentences", return_value=[]):
        assert await guard_check.async_holds(hass, RoomGuard(), "en", "conversation.inglenook") is False


async def test_it_is_tested_again_when_a_room_can_see_something_new(hass, monkeypatch):
    monkeypatch.setattr(guard_check, "CHECK_AGAIN", 0.05)
    say, _ = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") != NOT_GUARDED
    with patch.object(guard_check, "async_holds", return_value=False) as tried:
        er.async_get(hass).async_get_or_create("lock", "test", "back", suggested_object_id="back_door")
        await asyncio.sleep(0.2)
        assert tried.call_count == 1
        assert await say("turn on the kitchen lamp") == NOT_GUARDED
    assert guard_check.BROKEN in _issues(hass)


async def test_an_emergency_is_still_answered(hass):
    with patch.object(RoomGuard, "__call__", lambda self, result: False):
        say, _ = (await _setup(hass))[:2]
        assert "call" in (await say("the house is on fire")).lower()


async def test_home_assistant_acting_first_stops_it_until_that_is_put_right(hass):
    say, calls = await _with_pipeline(hass, prefer_local_intents=True)
    assert await say("turn on the kitchen lamp") == NOT_GUARDED
    assert guard_check.ACTS_FIRST in _issues(hass) and not calls["light"]

    assert await async_setup_component(hass, "repairs", {})
    await hass.async_block_till_done()
    flows = repairs_flow_manager(hass)
    form = await flows.async_init(DOMAIN, data={"issue_id": guard_check.ACTS_FIRST})
    assert form["type"] == "form" and form["description_placeholders"]["names"]
    assert async_get_pipelines(hass)[0].prefer_local_intents is True  # not until they say so
    await flows.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    assert async_get_pipelines(hass)[0].prefer_local_intents is False
    assert _issues(hass) == set()
    await say("turn on the kitchen lamp")
    assert len(calls["light"]) == 1


async def test_somebody_elses_voice_assistant_is_left_alone(hass):
    for each in ("homeassistant", "assist_pipeline"):
        assert await async_setup_component(hass, each, {})
    say, _ = (await _setup(hass))[:2]
    (pipeline,) = async_get_pipelines(hass)
    await async_update_pipeline(hass, pipeline, prefer_local_intents=True)
    await hass.async_block_till_done()
    assert await say("turn on the kitchen lamp") != NOT_GUARDED
    assert _issues(hass) == {wiring.NOT_CHOSEN}  # it isn't stopped, but nobody is using it either


async def test_an_automation_that_listens_is_pointed_out(hass):
    listens = {"alias": "Open sesame", "triggers": [{"trigger": "conversation", "command": "open sesame"}], "actions": []}
    other = {"alias": "Sunset", "triggers": [{"trigger": "event", "event_type": "x"}], "actions": []}
    assert await async_setup_component(hass, "automation", {"automation": [listens, other]})
    say, _ = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") != NOT_GUARDED  # a warning, so it carries on
    issue = ir.async_get(hass).async_get_issue(DOMAIN, guard_check.LISTENS)
    assert issue.translation_placeholders == {"names": "Open sesame"}


def _spoken(name, *actions, grouped=False):
    heard = {"trigger": "conversation", "command": name.lower()}
    return {"alias": name, "triggers": [{"triggers": [heard]}] if grouped else [heard], "actions": list(actions)}


UNLOCK = {"action": "lock.unlock", "target": {"entity_id": "lock.front_door"}}


@pytest.mark.parametrize("actions, grouped", [
    ([UNLOCK], False),
    ([UNLOCK], True),
    ([{"choose": [{"conditions": [], "sequence": [UNLOCK]}]}], False),
    ([{"action": "cover.open_cover", "target": {"entity_id": "cover.garage"}}], False),
    ([{"action": "homeassistant.toggle", "target": {"entity_id": ["light.lamp", "cover.garage"]}}], False),
    ([{"action": "cover.open_cover", "target": {"area_id": "garage"}}], False),
    ([{"action": "script.let_them_in"}], False),
    ([{"action": "script.turn_on", "target": {"entity_id": "script.let_them_in"}}], False),
    ([{"action": "scene.turn_on", "target": {"entity_id": "scene.arriving"}}], False),
    ([{"action": "alarm_control_panel.alarm_disarm", "target": {"entity_id": "alarm_control_panel.home"}}], False),
])
async def test_a_sentence_that_could_open_the_door_stops_it(hass, actions, grouped):
    hass.states.async_set("cover.garage", "closed", {"device_class": "garage"})
    hass.states.async_set("scene.arriving", "x", {"entity_id": ["light.lamp", "lock.front_door"]})
    assert await async_setup_component(hass, "script", {"script": {"let_them_in": {"sequence": [UNLOCK]}}})
    assert await async_setup_component(hass, "automation", {"automation": [_spoken("Open sesame", *actions, grouped=grouped)]})
    say, _ = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") == NOT_GUARDED
    assert _issues(hass) == {guard_check.OPENS}
    await hass.services.async_call("automation", "turn_off", {"entity_id": "automation.open_sesame"}, blocking=True)
    assert await say("turn on the kitchen lamp") != NOT_GUARDED


@pytest.mark.parametrize("action", [
    {"action": "light.turn_on", "target": {"entity_id": "light.lamp"}},
    {"action": "cover.close_cover", "target": {"entity_id": "cover.blind"}},
    {"action": "notify.notify", "data": {"message": "Who said lock?"}},
])
async def test_a_sentence_that_opens_nothing_is_only_pointed_out(hass, action):
    hass.states.async_set("cover.blind", "open", {"device_class": "blind"})
    assert await async_setup_component(hass, "automation", {"automation": [_spoken("Film night", action, grouped=True)]})
    say, _ = (await _setup(hass))[:2]
    assert await say("turn on the kitchen lamp") != NOT_GUARDED
    assert _issues(hass) == {guard_check.LISTENS}
