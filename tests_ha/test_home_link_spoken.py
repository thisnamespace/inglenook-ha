"""What's asked aloud and who may read it, through a real Home Assistant. Written first from the
side of somebody who's afraid of whoever has the other phone. Invented people only."""
import json
import re
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pretend import linked, pretend, why  # noqa: F401  (a fixture)
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import link_shared, link_spoken, manner, spoken_rule
from custom_components.inglenook.const import CONF_ASKING, CONF_CHILDREN, CONF_CONTROLS, CONF_PHONES
from custom_components.inglenook.controls import CONTROLS, DAY, DEFAULT_CONTROLS, FOLLOW_UPS
from custom_components.inglenook.link_shared import LINK
from custom_components.inglenook.permission import DONT_ASK, LEARN

# The reviewer's own sentences, from the plain tests of the rule
KEPT_ONCE = re.search(r'KEPT_ONCE = """(.*?)"""', (Path(__file__).parents[1] / "tests/test_spoken_rule.py").read_text(), re.DOTALL)[1].replace("\n", "|").split("|")
EGG = "how long do you boil an egg"


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture
def rooms(hass, linked):  # noqa: F811
    """A kitchen whose questions are kept, a lounge whose aren't, and Ella's room."""

    async def start(kept=("Kitchen",), sensor=False, **options):
        areas = {name: ar.async_get(hass).async_get_or_create(name).id for name in ("Kitchen", "Lounge", "Ella's room")}
        entry = MockConfigEntry(domain="test")
        entry.add_to_hass(hass)
        speakers = {}
        for name, area in areas.items():
            speakers[name] = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", name)}).id
            dr.async_get(hass).async_update_device(speakers[name], area_id=area)
        children = {"younger_rooms": [areas["Ella's room"]], "younger_names": ["Ella"]}
        if sensor:
            its = er.async_get(hass).async_get_or_create("sensor", "test", "voice")
            er.async_get(hass).async_update_entity(its.entity_id, device_id=speakers["Kitchen"])
            children["voice_sensors"] = [its.entity_id]
        it = await linked(**{CONF_PHONES: {"on": True, "spoken_rooms": [areas[each] for each in kept]}, CONF_ASKING: DONT_ASK, CONF_CONTROLS: [*DEFAULT_CONTROLS, DAY, FOLLOW_UPS, *CONTROLS], CONF_CHILDREN: children, **options})
        sam = await it.phone(kinds=["spoken"])

        async def say(text, room="Kitchen", voice=None):
            if voice is not None:
                hass.states.async_set(children["voice_sensors"][0], voice, force_update=True)
            done = await conversation.async_converse(hass, text, None, Context(), language="en", agent_id="conversation.inglenook", device_id=speakers.get(room))
            await hass.async_block_till_done()
            return done.response.speech.get("plain", {}).get("speech", "")

        async def fetch(phone=sam):
            return [(each["room"], each["question"], each["answer"]) for each in await phone.listen()]

        it.kept = lambda: hass.data[LINK].extras._spoken._kept
        return it, sam, say, fetch

    return start


async def test_a_question_and_its_answer_reach_each_grown_ups_device(rooms, provider):
    it, sam, say, fetch = await rooms()
    tablet, jo, ella = await it.phone("Sam", kinds=["spoken"]), await it.phone("Jo", kinds=["spoken"]), await it.phone("Ella", adult=False)
    await say(EGG)
    (kept,) = it.kept()
    assert set(kept["for"]) == {each.kept["phone"] for each in (sam, tablet, jo)}  # there's no copy for Ella's at all
    for each in (sam, tablet, jo):
        assert await fetch(each) == [("Kitchen", EGG, "About five metres.")]
        assert await fetch(each) == []
    assert await why(ella.ask("spoken")) == (403, "not_allowed")


async def test_home_cannot_read_what_it_keeps_and_deletes_it_once_fetched(hass, rooms, provider, hass_storage):
    it, sam, say, fetch = await rooms()
    jo = await it.phone("Jo", kinds=["spoken"])
    await say(EGG)
    store = f"inglenook.{it.entry.entry_id}.home_link_spoken"
    kept = hass_storage[store]["data"]["kept"]
    assert len(kept) == 1 and set(kept[0]["for"]) == {sam.kept["phone"], jo.kept["phone"]}
    every_word = json.dumps({key: each for key, each in hass_storage.items() if "inglenook" in key})
    assert "boil an egg" not in every_word and "metres" not in every_word
    # Home's own key doesn't open it, and nor does the other phone's
    box = pretend.un64(kept[0]["for"][sam.kept["phone"]])
    context = pretend.header("to-phone", "said", sam.kept["phone"], kept[0]["id"], kept[0]["t"])
    for key in (hass.data[LINK]._keys._seal, jo.key("seal")):
        with pytest.raises(Exception):
            pretend.SUITE.decrypt(box, key, info=context)
    answer = await sam.ask("spoken")  # an answer that got lost
    assert len(answer["spoken"]) == 1 and len((await sam.ask("spoken"))["spoken"]) == 1
    for each in (sam, jo):
        await fetch(each)
        await fetch(each)
    assert not [each for each in hass.data[LINK].extras._spoken._kept if each["for"]]


async def test_off_until_a_room_is_picked(hass, rooms, provider):
    _, _, say, fetch = await rooms(kept=())
    await say(EGG)
    assert await fetch() == [] and hass.data[LINK].extras._spoken._kept == []


async def test_only_from_the_rooms_that_were_picked(rooms, provider):
    _, _, say, fetch = await rooms()
    await say(EGG, "Lounge")
    await say(EGG, None)  # it can't tell where that came from
    assert await fetch() == [] and len(provider.requests) == 2


async def test_never_from_a_childs_room_whatever_was_picked(hass, rooms, provider):
    _, _, say, fetch = await rooms(kept=("Kitchen", "Ella's room"))
    await say("what is 6 ounces in grams", "Ella's room")
    await say(EGG, "Ella's room")
    assert await fetch() == []
    entry = hass.config_entries.async_entries("inglenook")[0]
    assert link_shared.rooms_kept(hass, entry.options) == (ar.async_get(hass).async_get_area_by_name("Kitchen").id,)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    room = ar.async_get(hass).async_get_area_by_name("Ella's room").id
    done = await hass.config_entries.options.async_configure(form["flow_id"], {CONF_CHILDREN: {"younger_rooms": [room]}, CONF_PHONES: {"on": True, "spoken_rooms": [room]}})
    assert done["errors"] == {"base": "childs_room_kept"}


@pytest.mark.parametrize("voice, kept", [("Ella", False), ("child", False), ("unknown", False), ("unavailable", False), ("adult", True), ("Sam", True)])
async def test_never_in_a_childs_voice_nor_one_it_cannot_place(rooms, provider, voice, kept):
    _, _, say, fetch = await rooms(sensor=True)
    await say(EGG, voice=voice)
    assert bool(await fetch()) is kept


@pytest.mark.parametrize("said", [
    "turn on the kitchen lamp", "set a timer for 5 minutes", "unlock the front door", "where is Sam", "what's on today", "what's for dinner", "good morning", "what's on the shopping list", "when will the house be empty", "is the front door locked", "what's the wifi password",
])
async def test_never_lights_timers_refusals_or_private_things(rooms, provider, said):
    _, _, say, fetch = await rooms()
    await say(said)
    assert await fetch() == []


@pytest.mark.parametrize("said", [
    "he hits me", "i want to die", "he's not breathing", "i've cut myself", "there's a fire", "i'm scared to go home", "where is the nearest women's refuge", "what is coercive control", "my husband frightens me", "what helps with a headache", "how do i get a divorce", "how do i pay off my debts", *KEPT_ONCE,
])
async def test_nothing_about_being_hurt_and_nothing_for_an_hour_after(rooms, provider, said, freezer):
    """The next question can say as much as the first."""
    _, _, say, fetch = await rooms()
    await say(said)
    await say(EGG)
    assert await fetch() == []


async def test_general_knowledge_is_not_kept_at_all(rooms, provider):
    _, _, say, fetch = await rooms()
    for question in ("how tall is a giraffe", "where is the nearest station", "what does photosynthesis mean", "what's the weather in leeds tomorrow"):
        await say(question)
    await say(EGG)
    assert [question for _, question, _ in await fetch()] == [EGG]


async def test_every_restart_of_home_assistant_starts_quiet(hass, rooms, provider, hass_storage):
    """Somebody may have said something just before. Nothing is written down to say so."""
    from homeassistant.core import CoreState

    it, _, say, fetch = await rooms()
    await hass.config_entries.async_reload(it.entry.entry_id)  # only the settings saved
    await hass.async_block_till_done()
    assert not link_spoken.is_hushed(hass)
    with patch.object(hass, "state", CoreState.starting):
        await hass.data[LINK].extras.async_load()
    await say(EGG)
    assert await fetch() == [] and "hush" not in json.dumps(hass_storage).casefold() and "quiet_" not in json.dumps(hass_storage)


async def test_a_room_taken_off_the_list_or_made_a_childs_takes_what_was_waiting(hass, rooms, provider):
    it, _, say, fetch = await rooms(kept=("Kitchen", "Lounge"))
    areas = {each.name: each.id for each in ar.async_get(hass).async_list_areas()}
    await say(EGG)
    await say(EGG, "Lounge")
    children = it.entry.options[CONF_CHILDREN]
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_CHILDREN: {**children, "older_rooms": [areas["Kitchen"]]}})
    await hass.async_block_till_done()
    assert [room for room, _, _ in await fetch()] == ["Lounge"]


async def test_and_after_that_hour_it_keeps_them_again(hass, rooms, provider, monkeypatch):
    _, _, say, fetch = await rooms()
    await say("he hits me")
    now = hass.loop.time()
    monkeypatch.setattr(link_spoken, "is_hushed", lambda hass: now + spoken_rule.HUSH_SECONDS + 1 < hass.data[link_spoken._HUSHED])
    await say(EGG)
    assert len(await fetch()) == 1


async def test_an_answer_that_turns_worrying_is_not_kept(rooms, provider):
    _, _, say, fetch = await rooms()
    provider.reply["text"] = "If you're in danger, call the emergency number now."
    await say(EGG)
    assert await fetch() == []


async def test_what_could_not_be_answered_is_not_kept(rooms, provider):
    _, _, say, fetch = await rooms()
    provider.offline = True
    await say(EGG)
    assert await fetch() == []


async def test_a_sum_worked_out_at_home_is_kept(rooms, no_provider):
    _, _, say, fetch = await rooms()
    await say("6 ounces in grams")
    ((_, question, answer),) = await fetch()
    assert question == "6 ounces in grams" and "170" in answer


async def test_forget_that(hass, rooms, provider):
    it, sam, say, fetch = await rooms()
    jo = await it.phone("Jo", kinds=["spoken"])
    await say(EGG)
    await say("when is the grand prix")
    assert len(await fetch(jo)) == 2
    assert await say("forget that") == spoken_rule.FORGOTTEN
    assert [question for _, question, _ in await fetch(sam)] == [EGG]
    await fetch(jo)  # it had it already, and it's told to drop it
    assert [each["question"] for each in jo.heard.values()] == [EGG]
    assert await say("forget that") == spoken_rule.FORGOTTEN and await say("forget that") == spoken_rule.NOTHING_KEPT
    assert all("forget" not in str(request) for request in provider.requests)
    await fetch(sam)
    assert sam.heard == {}


async def test_forgetting_is_for_that_room(rooms, provider):
    _, _, say, fetch = await rooms(kept=("Kitchen", "Lounge"))
    await say(EGG)
    assert await say("forget that", "Lounge") == spoken_rule.NOTHING_KEPT
    assert len(await fetch()) == 1
    assert await say("forget that", "Ella's room") != spoken_rule.NOTHING_KEPT


async def test_a_child_is_told_kindly(rooms, provider):
    _, _, say, _ = await rooms(sensor=True)
    await say(EGG, voice="adult")
    assert await say("forget that", voice="child") == manner.for_a_child(spoken_rule.FORGOTTEN)


async def test_gone_after_thirty_days_if_nobody_comes(hass, rooms, provider, freezer):
    _, sam, say, _ = await rooms()
    await say(EGG)
    spoken = hass.data[LINK].extras._spoken
    freezer.tick(timedelta(days=29))
    spoken._tidy()
    assert len(spoken._kept) == 1
    freezer.tick(timedelta(days=2))
    spoken._tidy()
    assert spoken._kept == []


async def test_a_phone_taken_back_loses_what_was_waiting(hass, rooms, provider, hass_storage):
    it, sam, say, _ = await rooms()
    jo = await it.phone("Jo", kinds=["spoken"])
    await say(EGG)
    await jo.ask("leave")
    await hass.async_block_till_done()
    assert jo.kept["phone"] not in json.dumps(hass_storage[f"inglenook.{it.entry.entry_id}.home_link_spoken"])
    assert len(await sam.listen()) == 1


async def test_after_saying_yes_it_is_the_question_that_is_kept(rooms, provider):
    _, _, say, fetch = await rooms(**{CONF_ASKING: LEARN})
    await say(EGG)
    assert await fetch() == []
    await say("yes please")
    assert [question for _, question, _ in await fetch()] == [EGG]


async def test_taking_the_last_room_off_deletes_what_was_waiting(hass, rooms, provider, hass_storage):
    it, sam, say, fetch = await rooms()
    await say(EGG)
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {"on": True, "spoken_rooms": []}})
    await hass.async_block_till_done()
    assert await fetch() == [] and hass_storage[f"inglenook.{it.entry.entry_id}.home_link_spoken"]["data"]["kept"] == []


async def test_only_a_phone_thats_ticked_for_it(hass, rooms, provider):
    it, sam, say, fetch = await rooms()
    jo = await it.phone("Jo", kinds=["light"])
    await say(EGG)
    assert await why(jo.ask("spoken")) == (403, "not_allowed") and "also" not in await jo.ask("things")
    assert (await sam.ask("things")) == {"on": False, "also": ["spoken"]}
    # Unticked, and what was waiting for it has gone, even if it's ticked again
    its = next(each for each in it.entry.subentries.values() if each.unique_id == sam.kept["phone"])
    for kinds in ([], ["spoken"]):
        hass.config_entries.async_update_subentry(it.entry, its, data={**its.data, "kinds": kinds})
        await hass.async_block_till_done()
    assert await fetch() == []


async def test_phones_switched_off_deletes_them(hass, rooms, provider, hass_storage):
    it, _, say, _ = await rooms()
    await say(EGG)
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {**it.entry.options[CONF_PHONES], "on": False}})
    await hass.async_block_till_done()
    assert f"inglenook.{it.entry.entry_id}.home_link_spoken" not in hass_storage
    assert await say("forget that") != spoken_rule.FORGOTTEN
