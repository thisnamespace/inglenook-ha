"""Timers and recipes on the family's screen, through a real Home Assistant with its own
spoken timers. The provider is a stand-in and the people are invented."""
from datetime import timedelta

import pytest
from homeassistant.components.intent import async_register_timer_handler
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_screen_by_voice import _hears, _hears_nothing, house  # noqa: F401  (a fixture)

from custom_components.inglenook.const import DOMAIN
from custom_components.inglenook import recipes, timers
from custom_components.inglenook.board import cooking_in
from custom_components.inglenook.brain import NO_ANSWER

LAID_OUT = (
    "Title: Fish pie\nServes: 4\nTime: 1 hour\nIngredients:\n- 400 g fish\n- 600 g potatoes\n"
    "Steps:\n1. Boil the potatoes.\n2. Poach the fish.\n3. Bake it."
)


async def _looks(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1.1))
    await hass.async_block_till_done()


async def _ask(socket, what, **more):
    await socket.send_json_auto_id({"type": f"inglenook/board/{what}", **more})
    while "result" not in (reply := await socket.receive_json(timeout=2)) and reply["type"] != "result":
        pass
    return reply


async def test_a_spoken_timer_counts_down_on_the_screen(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    _can_time(hass, "Kitchen")
    kitchen = await screen("Kitchen")
    await ask("set a pasta timer for 5 minutes")
    [timer] = timers.running(hass)
    assert timer.name == "pasta" and 298 <= timer.left <= 300 and not timer.paused
    await _looks(hass)
    heard = await _hears(kitchen)
    assert heard["timers"][0]["name"] == "pasta" and heard["done"] == []
    await _looks(hass)
    await _hears_nothing(kitchen)  # it counts by itself, so nothing more is sent

    late = await screen("Kitchen")  # opened while it's running
    assert late.first["timers"][0]["name"] == "pasta"


async def test_pausing_adding_and_cancelling_by_touch(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    _can_time(hass, "Kitchen")
    kitchen = await screen("Kitchen")
    await ask("set a timer for 5 minutes")
    which = {"timer": timers.running(hass)[0].key, "owner": "spoken"}
    assert (await _ask(kitchen, "timer", do="pause", **which))["success"]
    assert timers.running(hass)[0].paused
    assert (await _ask(kitchen, "timer", do="add", **which))["success"]
    assert 355 <= timers.running(hass)[0].left <= 360
    assert (await _ask(kitchen, "timer", do="go", **which))["success"]
    assert not timers.running(hass)[0].paused
    assert (await _ask(kitchen, "timer", do="cancel", **which))["success"]
    assert timers.running(hass) == []
    assert not (await _ask(kitchen, "timer", do="add", **which))["success"]


async def test_one_started_on_the_screen_answers_to_a_voice(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    _can_time(hass, "Kitchen")
    kitchen = await screen("Kitchen")
    room = _area(hass, "Kitchen")
    assert (await _ask(kitchen, "timer", do="start", seconds=600, name="Eggs", room=room))["success"]
    [timer] = timers.running(hass)
    assert (timer.name, timer.area_id) == ("Eggs", room) and timer.owner.startswith("timer_list.")
    assert "9" in await ask("how much time is left on the eggs timer") or "10" in await ask("timer status")
    await ask("cancel the eggs timer")
    assert timers.running(hass) == []


async def test_done_is_not_the_same_as_cancelled(hass, house, no_provider, monkeypatch):  # noqa: F811
    _, screen, _ = await house()
    kitchen = await screen("Kitchen")
    clock = [1000.0]
    monkeypatch.setattr(timers, "_clock", lambda: clock[0])
    room = _area(hass, "Kitchen")
    eggs = (await _ask(kitchen, "timer", do="start", seconds=60, name="Eggs", room=room))["result"]["timer"]
    soup = (await _ask(kitchen, "timer", do="start", seconds=600, name="Soup", room=room))["result"]["timer"]
    await _looks(hass)
    assert [t["name"] for t in (await _hears(kitchen))["timers"]] == ["Eggs", "Soup"]
    ours = hass.data[timers.OURS]
    await ours.async_cancel_timer(soup)
    clock[0] += 60
    await ours.async_finish_timer(eggs)
    await _looks(hass)
    heard = await _hears(kitchen)
    assert heard["timers"] == [] and [t["name"] for t in heard["done"]] == ["Eggs"]


async def test_no_timers_with_the_screen_off(hass, house, no_provider):  # noqa: F811
    _, screen, _ = await house(on=False)
    assert timers.OURS not in hass.data
    assert not hass.states.async_all("timer_list")


async def test_a_delayed_command_is_not_shown(hass, house, no_provider):  # noqa: F811
    _, screen, _ = await house()
    kitchen = await screen("Kitchen")
    manager = timers._manager(hass)
    key = manager.start_timer(None, None, 5, None, "en", conversation_command="turn off the lamp")
    assert timers.running(hass) == []
    # So it can't be cancelled from here either
    assert not (await _ask(kitchen, "timer", do="cancel", timer=key, owner="spoken"))["success"]
    assert key in manager.timers


async def test_nobody_can_fill_the_house_with_timers(hass, house, no_provider):  # noqa: F811
    _, screen, _ = await house()
    kitchen = await screen("Kitchen")
    for _ in range(timers.MOST):
        assert (await _ask(kitchen, "timer", do="start", seconds=600))["success"]
    assert not (await _ask(kitchen, "timer", do="start", seconds=600))["success"]
    assert not (await _ask(kitchen, "timer", do="start", seconds=timers.LONGEST + 1))["success"]


async def test_a_recipe_goes_up_in_this_room(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen, lounge, phone = await screen("Kitchen"), await screen("Lounge"), await screen(None)
    provider.reply["text"] = LAID_OUT
    said = await ask("show me a recipe for fish pie")
    assert said.startswith("Fish pie is on the screen.") and "allergies" in said
    heard = await _hears(kitchen)
    assert heard["recipe"]["title"] == "Fish pie" and heard["step"] == 0 and heard["keep"] > 10_000
    await _hears_nothing(lounge)
    await _hears_nothing(phone)
    late = await screen("Kitchen")
    assert late.first["recipe"]["title"] == "Fish pie"


async def test_the_steps_are_turned_at_home(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    provider.reply["text"] = LAID_OUT
    await ask("show me a recipe for fish pie")
    await _hears(kitchen)
    assert await ask("next step") == "Step 2. Poach the fish."
    assert (await _hears(kitchen))["step"] == 1
    await _ask(kitchen, "step", room=_area(hass, "Kitchen"), step=2)  # turned by touch
    assert await ask("say that again") == "Step 3. Bake it."
    assert len(provider.requests) == 1
    assert await ask("next step", "Lounge") != "Step 2. Poach the fish."  # not that room's recipe


async def test_putting_the_recipe_away(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    provider.reply["text"] = LAID_OUT
    await ask("show me a recipe for fish pie")
    await _hears(kitchen)
    assert await ask("close the recipe") == recipes.CLOSED
    assert (await _hears(kitchen))["recipe"] is None


async def test_a_recipe_does_not_stay_all_day(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    await screen("Kitchen")
    provider.reply["text"] = LAID_OUT
    await ask("show me a recipe for fish pie")
    kitchen = _area(hass, "Kitchen")
    cooking_in(hass, kitchen).until = hass.loop.time() - 1
    assert cooking_in(hass, kitchen) is None
    assert await ask("next step") != "Step 2. Poach the fish."


async def test_with_no_screen_it_is_spoken_as_before(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    await screen("Lounge")
    provider.reply["text"] = "You need fish and potatoes."
    assert await ask("show me a recipe for fish pie") == "You need fish and potatoes."
    assert "Ingredients:" not in provider.requests[0]["system"]


async def test_a_reply_that_is_not_a_recipe_is_spoken(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    provider.reply["text"] = "I don't know\n- that **one**."
    assert await ask("show me a recipe for fish pie") == "I don't know that one."
    await _hears_nothing(kitchen)


async def test_half_a_recipe_is_not_shown(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    provider.reply.update(text=LAID_OUT, stop_reason="max_tokens")
    assert await ask("show me a recipe for fish pie") == NO_ANSWER
    await _hears_nothing(kitchen)


async def test_a_name_is_still_hidden_on_the_next_question(hass, house, provider):  # noqa: F811
    """It goes on the screen with the name put back, and is remembered without it."""
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    provider.reply["text"] = LAID_OUT.replace("Title: Fish pie", "Title: Person A's fish pie")
    await ask("show me a recipe for fish pie for Sam")
    if not provider.requests:  # it asks first when somebody is named
        await ask("yes")
    assert (await _hears(kitchen))["recipe"]["title"] == "Sam's fish pie"
    provider.reply["text"] = "About half an hour."
    await ask("how long does it take")
    if len(provider.requests) == 1:
        await ask("yes")
    assert len(provider.requests) == 2 and "Fish pie" not in str(provider.requests[0]["messages"])
    assert "fish pie" in str(provider.requests[1]["messages"]) and "Sam" not in str(provider.requests)


async def test_a_child_is_told_to_fetch_a_grown_up(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    pips = await screen("Pips room")
    provider.reply["text"] = LAID_OUT
    said = await ask("show me a recipe for fish pie", "Pips room")
    if provider.requests:  # a grown-up has allowed recipes
        assert "Ask a grown-up" in said and "young child" in provider.requests[0]["system"]
        assert (await _hears(pips))["recipe"]
    else:
        await _hears_nothing(pips)


def _can_time(hass, room):
    """Speakers say for themselves that they can run a timer."""
    for device in dr.async_entries_for_area(dr.async_get(hass), _area(hass, room)):
        async_register_timer_handler(hass, device.id, lambda *_: None)


def _area(hass, name):
    return ar.async_get(hass).async_get_area_by_name(name).id


async def test_a_timer_started_by_touch_outlasts_a_change_of_settings(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    room = _area(hass, "Kitchen")
    roast = (await _ask(kitchen, "timer", do="start", seconds=2400, name="roast", room=room))["result"]["timer"]
    resting = (await _ask(kitchen, "timer", do="start", seconds=600, name="resting", room=room))["result"]["timer"]
    await _ask(kitchen, "timer", do="pause", timer=resting, owner="timer_list.inglenook_screen_timers")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "screen": {**entry.options["screen"], "rest_after": 9}})
    await hass.async_block_till_done()
    kept = {timer.key: timer for timer in timers.running(hass)}
    assert set(kept) == {roast, resting}  # the same ones, so the screen that started them still rings
    assert kept[resting].paused and not kept[roast].paused and 2390 <= kept[roast].left <= 2400
    assert kept[roast].area_id == room
    await ask("cancel the roast timer")
    assert set(each.key for each in timers.running(hass)) <= {roast, resting}


async def test_removing_inglenook_forgets_its_timers(hass, house, no_provider):  # noqa: F811
    _, screen, _ = await house()
    kitchen = await screen("Kitchen")
    await _ask(kitchen, "timer", do="start", seconds=600, name="roast", room=_area(hass, "Kitchen"))
    await hass.config_entries.async_remove(hass.config_entries.async_entries(DOMAIN)[0].entry_id)
    await hass.async_block_till_done()
    assert not any("carried" in str(key) for key in hass.data)
