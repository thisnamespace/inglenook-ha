"""A camera on a screen in the same room, once the home has picked both. Through a real
Home Assistant with invented cameras."""
from datetime import timedelta

import pytest
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from settings import box, boxes, opened, save  # noqa: F401
from test_children import EVERYTHING
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _speaker_in

from custom_components.inglenook import cameras, manner
from custom_components.inglenook.const import (
    CONF_API_KEY,
    CONF_CAMERAS,
    CONF_CHILDREN,
    CONF_CLIMATE_MIN,
    CONF_CONTROLS,
    CONF_LEVEL,
    CONF_NAME,
    DOMAIN,
)
from custom_components.inglenook.controls import QUESTIONS, WATCH, WEB_SEARCH
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice_words import NOT_FROM_HERE

SHOWN = "Here's the Baby monitor. It'll close in 10 minutes."
SENSOR = "sensor.inglenook_kitchen_screen"


@pytest.fixture
def house(hass, home):  # noqa: F811
    """A kitchen with a dashboard, a lounge with a TV, and a hall with neither."""

    async def start(picked=("camera.cot",), **options):
        areas, registry = ar.async_get(hass), er.async_get(hass)
        rooms = {n: areas.async_get_or_create(n).id for n in ("Kitchen", "Lounge", "Hall", "Pips room")}
        for domain, name in (("camera", "cot"), ("camera", "front"), ("media_player", "lounge_tv")):
            registry.async_get_or_create(domain, "test", name, suggested_object_id=name)
        registry.async_update_entity("media_player.lounge_tv", area_id=rooms["Lounge"])
        registry.async_update_entity("camera.cot", aliases=[er.COMPUTED_NAME, "The nursery"])
        hass.states.async_set("camera.cot", "idle", {"friendly_name": "Baby monitor"})
        hass.states.async_set("camera.front", "idle", {"friendly_name": "Front door camera"})
        kept = {
            "cameras": list(picked), "players": ["media_player.lounge_tv"],
            "dashboards": [rooms["Kitchen"], rooms["Pips room"]], **options.pop("cameras", {}),
        }
        did = []

        async def play(call):
            if options.get("broken"):
                raise RuntimeError
            did.append(("play", _one(call.data["entity_id"]), call.data["media_player"]))

        async def stop(call):
            did.append(("stop", _one(call.data["entity_id"])))

        say, calls, _ = await home(
            {**MARY, CONF_CONTROLS: [*EVERYTHING, WATCH], CONF_CAMERAS: kept,
             CONF_CHILDREN: {"younger_rooms": [rooms["Pips room"]], **options.pop("children", {})}}
        )
        hass.services.async_register("camera", "play_stream", play)
        hass.services.async_register("media_player", "media_stop", stop)
        speakers = {name: _speaker_in(hass, name) for name in rooms}

        async def ask(text, room="Kitchen"):
            return await say(text, speakers.get(room))

        return ask, calls, did

    return start


def _one(entity_id):
    return entity_id if isinstance(entity_id, str) else entity_id[0]


def _on_screen(hass):
    return hass.states.get(SENSOR).state


@pytest.mark.parametrize("text", ["show me the baby monitor", "can I see the nursery please", "check on the nursery"])
async def test_on_a_dashboard(hass, house, no_provider, text):
    say, _, did = await house()
    assert _on_screen(hass) == "none"
    assert await say(text) == SHOWN
    assert _on_screen(hass) == "camera.cot" and did == []
    assert await say("close the camera") == cameras.HIDDEN
    assert _on_screen(hass) == "none"


async def test_on_a_tv(house, no_provider):
    say, _, did = await house()
    assert await say("show me the baby monitor", "Lounge") == SHOWN
    await say("hide the baby monitor", "Lounge")
    assert did == [("play", "camera.cot", "media_player.lounge_tv"), ("stop", "media_player.lounge_tv")]


async def test_it_closes_by_itself(hass, house, no_provider):
    say, _, _ = await house(cameras={"minutes": 2})
    await say("show me the baby monitor")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=100))
    await hass.async_block_till_done()
    assert _on_screen(hass) == "camera.cot"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=125))
    await hass.async_block_till_done()
    assert _on_screen(hass) == "none"


@pytest.mark.parametrize(
    "text, room",
    [
        ("show me the front door camera", "Kitchen"),  # not picked
        ("show me the baby monitor", "Hall"),  # no screen there
        ("show me the baby monitor", None),  # no telling where
        ("show me the baby monitor and unlock the front door", "Kitchen"),
        ("what's on the baby monitor camera", "Hall"),
    ],
)
async def test_anything_else_is_refused_and_nothing_is_sent(hass, house, no_provider, text, room):
    say, calls, did = await house()
    said = await say(text, room)
    if not text.startswith("what"):
        assert said == ROOM_REFUSAL
    assert did == [] and calls["unlock"] == [] and _on_screen(hass) == "none"


async def test_with_none_picked_there_are_none(hass, house, no_provider):
    say, _, did = await house(picked=())
    for room in ("Kitchen", "Lounge"):
        assert await say("show me the baby monitor", room) == NOT_FROM_HERE
    assert did == []


async def test_never_in_a_childs_room(hass, house, no_provider):
    say, _, _ = await house()
    assert await say("show me the baby monitor", "Pips room") == manner.ASK_A_GROWN_UP
    assert hass.states.get("sensor.inglenook_pips_room_screen").state == "none"


async def test_nor_for_a_childs_voice(hass, house, no_provider):
    say, _, _ = await house(children={"voice_sensors": ["sensor.voice"]})
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "test", "v", suggested_object_id="voice")
    from homeassistant.helpers import device_registry as dr

    kitchen = next(d for d in dr.async_get(hass).devices if d.area_id == "kitchen")
    registry.async_update_entity("sensor.voice", device_id=kitchen.id)
    hass.states.async_set("sensor.voice", "child", force_update=True)
    assert await say("show me the baby monitor") == manner.ASK_A_GROWN_UP
    assert _on_screen(hass) == "none"


@pytest.mark.parametrize("state", ["unavailable", "unknown"])
async def test_a_camera_that_is_not_working_says_go_and_look(hass, house, no_provider, state):
    say, _, _ = await house()
    hass.states.async_set("camera.cot", state, {"friendly_name": "Baby monitor"})
    assert await say("show me the baby monitor") == (
        "I can't get a picture from the Baby monitor. Please go and check yourself."
    )
    assert _on_screen(hass) == "none"


async def test_a_tv_that_will_not_take_it_says_so_too(house, no_provider):
    say, _, _ = await house(broken=True)
    assert (await say("show me the baby monitor", "Lounge")).startswith("I can't get a picture")


# --- the settings -----------------------------------------------------------

@pytest.mark.parametrize("level, asks", [("private", False), ("balanced", True), ("open", True)])
async def test_a_level_picked_at_setup(hass, no_provider, level, asks):
    assert await async_setup_component(hass, "homeassistant", {})
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_NAME: "Nook", CONF_LEVEL: level, CONF_API_KEY: "test"}
    )
    await hass.async_block_till_done()  # it tries itself in the background first
    kept = done["result"].options
    assert (QUESTIONS in kept[CONF_CONTROLS]) is asks
    # Whatever the level, these wait for the home to choose
    assert CONF_CLIMATE_MIN not in kept and CONF_CAMERAS not in kept and CONF_LEVEL not in kept


async def test_going_back_to_a_level_shows_the_boxes_before_saving(hass, house, no_provider):
    await house()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await opened(hass, entry, "ai")
    before = dict(entry.options)
    form = await hass.config_entries.options.async_configure(form["flow_id"], {CONF_LEVEL: "private"})
    assert form["step_id"] == "level" and entry.options == before
    ticked = next(key.default() for key in form["data_schema"].schema if key == CONF_CONTROLS)
    assert QUESTIONS not in ticked and WEB_SEARCH not in ticked
    await hass.config_entries.options.async_configure(form["flow_id"], {CONF_CONTROLS: ticked})
    await hass.async_block_till_done()
    assert QUESTIONS not in entry.options[CONF_CONTROLS]
