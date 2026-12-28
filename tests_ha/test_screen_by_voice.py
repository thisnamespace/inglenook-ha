"""Asking in a room for a page or a camera, and the family's screen there showing it.
Through a real Home Assistant, with an invented camera."""
import pytest
from homeassistant.helpers import area_registry as ar, entity_registry as er
from test_children import EVERYTHING
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _speaker_in
from test_screen import PICKED

from custom_components.inglenook import manner, pages
from custom_components.inglenook.const import CONF_CAMERAS, CONF_CHILDREN, CONF_CONTROLS, CONF_SCREEN
from custom_components.inglenook.place_rule import ROOM_REFUSAL


@pytest.fixture
def house(hass, home, hass_ws_client):  # noqa: F811
    async def start(on=True):
        areas = ar.async_get(hass)
        rooms = {n: areas.async_get_or_create(n).id for n in ("Kitchen", "Lounge", "Pips room")}
        er.async_get(hass).async_get_or_create("camera", "test", "cot", suggested_object_id="cot")
        hass.states.async_set("camera.cot", "idle", {"friendly_name": "Baby monitor"})
        say, calls, _ = await home(
            {
                **MARY, CONF_CONTROLS: EVERYTHING, CONF_SCREEN: {**PICKED, "on": on},
                CONF_CAMERAS: {"cameras": ["camera.cot"], "dashboards": [rooms["Kitchen"], rooms["Pips room"]]},
                CONF_CHILDREN: {"younger_rooms": [rooms["Pips room"]]},
            }
        )
        speakers = {name: _speaker_in(hass, name) for name in rooms}

        async def ask(text, room="Kitchen"):
            return await say(text, speakers.get(room))

        async def screen(room):
            socket = await hass_ws_client(hass)
            await socket.send_json_auto_id({"type": "inglenook/board/listen", "room": rooms.get(room)})
            assert (await socket.receive_json())["success"]
            socket.first = (await socket.receive_json())["event"]  # how everything is now
            return socket

        return ask, screen, calls

    return start


async def _hears(socket):
    return (await socket.receive_json(timeout=2))["event"]


async def _hears_nothing(socket):
    with pytest.raises(TimeoutError):
        await socket.receive_json(timeout=0.2)


async def test_the_screen_in_this_room_turns(house, no_provider):
    ask, screen, _ = await house()
    kitchen, lounge, phone = await screen("Kitchen"), await screen("Lounge"), await screen(None)
    assert await ask("show me the meal plan") == "Here is the meal plan."
    assert await _hears(kitchen) == {"page": "meals"}
    await _hears_nothing(lounge)
    await _hears_nothing(phone)


async def test_it_says_when_there_is_no_screen(house, no_provider):
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    assert await ask("show me the week", "Lounge") == pages.NO_SCREEN
    assert await ask("show me the week", None) == pages.NO_SCREEN
    await kitchen.close()
    assert await ask("show me the week", "Lounge") == pages.NO_SCREEN


async def test_a_screen_that_was_closed_is_not_counted(hass, house, no_provider):
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    await kitchen.send_json_auto_id({"type": "unsubscribe_events", "subscription": 1})
    assert (await kitchen.receive_json())["success"]
    assert await ask("show me the week") == pages.NO_SCREEN


async def test_a_child_may_turn_the_page_too(house, no_provider):
    ask, screen, _ = await house()
    pips = await screen("Pips room")
    assert await ask("show me the chores", "Pips room") == "Here are the chores."
    assert await _hears(pips) == {"page": "chores"}


async def test_nothing_else_comes_along(house, no_provider):
    ask, screen, calls = await house()
    kitchen = await screen("Kitchen")
    assert await ask("show me the meal plan and unlock the front door") == ROOM_REFUSAL
    assert calls["unlock"] == []
    await _hears_nothing(kitchen)


async def test_with_the_screen_off_it_is_not_claimed(house, provider):
    ask, _, _ = await house(on=False)
    said = await ask("show me the meal plan")
    assert not said.startswith("Here is") and said != pages.NO_SCREEN


async def test_the_baby_monitor(house, no_provider):
    ask, screen, _ = await house()
    kitchen, lounge = await screen("Kitchen"), await screen("Lounge")
    await ask("show me the baby monitor")
    assert await _hears(kitchen) == {"camera": "camera.cot"}
    late = await screen("Kitchen")  # opened while it's up
    assert late.first["camera"] == "camera.cot"
    await ask("close the camera")
    assert await _hears(kitchen) == {"camera": None}
    await _hears_nothing(lounge)


async def test_closing_it_by_touch(hass, house, no_provider):
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    await ask("show me the baby monitor")
    await _hears(kitchen)
    await kitchen.send_json_auto_id({"type": "inglenook/board/hide_camera", "room": "kitchen"})
    heard = [await kitchen.receive_json(timeout=2) for _ in range(2)]
    assert {"camera": None} in [each.get("event") for each in heard]
    assert hass.states.get("sensor.inglenook_kitchen_screen").state == "none"


async def test_a_childs_screen_never_gets_a_camera(house, no_provider):
    ask, screen, _ = await house()
    pips = await screen("Pips room")
    assert await ask("show me the baby monitor", "Pips room") == manner.ASK_A_GROWN_UP
    await _hears_nothing(pips)


async def test_pinned_when_pinning_is_off(house, no_provider):
    from custom_components.inglenook.pages import NO_PINS

    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    assert await ask("show me what's pinned") == NO_PINS
    await _hears_nothing(kitchen)
