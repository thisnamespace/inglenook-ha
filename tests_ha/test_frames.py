"""A child's chores and stickers, and the frame on their wall, through a real Home Assistant.
Everything here is invented."""
from datetime import timedelta
from io import BytesIO
from types import MappingProxyType
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from PIL import Image
from test_day import home  # noqa: F401  (a fixture)
from test_links import wall  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import frame_picture, frames, links
from custom_components.inglenook.const import CHILD, DOMAIN


class Lamp(LightEntity):
    _attr_should_poll = False
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS

    def __init__(self, name, on=False, brightness=None):
        self._attr_name = self._attr_unique_id = name
        self._attr_is_on, self._attr_brightness, self.broken = on, brightness, False

    async def async_turn_on(self, brightness=None, **_):
        if self.broken:
            raise RuntimeError
        self._attr_is_on, self._attr_brightness = True, brightness or self._attr_brightness or 255
        self.async_write_ha_state()

    async def async_turn_off(self, **_):
        self._attr_is_on = False
        self.async_write_ha_state()


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture
def ella(hass, screen, hass_ws_client, hass_client_no_auth):  # noqa: F811
    """Ella, two lamps in her room, one elsewhere, and a frame."""

    async def start(lamps=("light.ellas_lamp", "light.fairy_lights"), **more):
        await screen(PICKED)
        # The shared home has stand-ins for these, and here the lamps have to do as they're told
        for service in ("turn_on", "turn_off"):
            hass.services.async_remove("light", service)
        if "light" in hass.config.components:
            hass.config.components.remove("light")
        assert await async_setup_component(hass, "light", {})
        areas = ar.async_get(hass)
        room, lounge = (areas.async_get_or_create(name).id for name in ("Ellas room", "Lounge"))
        made = {"ellas_lamp": Lamp("Ellas lamp"), "fairy_lights": Lamp("Fairy lights"), "lounge_lamp": Lamp("Lounge lamp")}
        await hass.data[DATA_INSTANCES]["light"].async_add_entities(list(made.values()))
        for name in made:
            er.async_get(hass).async_update_entity(f"light.{name}", area_id=lounge if name == "lounge_lamp" else room)
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        data = {"name": "Ella", "chores": ["Teeth", "Feed the cat"], "reward": "Swimming", "goal": 3, "room": room, "lamps": list(lamps), **more}
        child = config_entries.ConfigSubentry(data=MappingProxyType(data), subentry_type=CHILD, title="Ella", unique_id=None)
        hass.config_entries.async_add_subentry(entry, child)
        await hass.async_block_till_done()
        socket = await hass_ws_client(hass)

        async def ask(what="", **also):
            await socket.send_json_auto_id({"type": f"inglenook/stickers{what}", **({"child": child.subentry_id} if what else {}), **also})
            return await socket.receive_json()

        web = await hass_client_no_auth()
        path = (await ask("/key", do="make"))["result"]["path"]
        return ask, web, path, made, child.subentry_id

    return start


# --- what a frame may not do -------------------------------------------------

async def test_the_wrong_key_gets_nothing(ella, no_provider):
    _, web, path, made, _ = await ella()
    with patch.object(frames, "_WAIT_AFTER_A_WRONG_KEY", 0):
        for wrong in (path[:-1], path + "x", "/api/inglenook/frame/x", "/api/inglenook/frame/%20"):
            assert (await web.get(f"{wrong}/mark")).status == 404
            assert (await web.get(f"{wrong}/picture.png")).status == 404
            assert (await web.post(f"{wrong}/lamps/toggle")).status == 404
    assert not any(lamp.is_on for lamp in made.values())


async def test_it_works_on_the_home_network_only(ella, no_provider):
    _, web, path, made, _ = await ella()
    with patch.object(frames, "at_home", return_value=False):
        assert (await web.get(f"{path}/picture.png")).status == 404
        assert (await web.post(f"{path}/lamps/toggle")).status == 404
    assert not made["ellas_lamp"].is_on


async def test_its_key_opens_nothing_else(hass, ella, no_provider):
    _, web, path, _, _ = await ella()
    key = path.rsplit("/", 1)[1]
    for address in ("/api/states", "/api/config", "/api/inglenook/pins/x"):
        assert (await web.get(address, headers={"Authorization": f"Bearer {key}"})).status == 401
    socket = await web.ws_connect("/api/inglenook/screen")
    await socket.send_json({"key": key})
    assert (await socket.receive()).data == links.NOT_KNOWN


async def test_only_the_lamps_picked_in_that_room(hass, ella, no_provider):
    _, web, path, made, _ = await ella(lamps=("light.ellas_lamp", "light.lounge_lamp", "switch.heater", "lock.wardrobe"))
    # Both of these are in her room, and still aren't lamps
    room = ar.async_get(hass).async_get_area_by_name("Ellas room").id
    for domain, name in (("switch", "heater"), ("lock", "wardrobe")):
        er.async_get(hass).async_get_or_create(domain, "invented", name, suggested_object_id=name)
        er.async_get(hass).async_update_entity(f"{domain}.{name}", area_id=room)
        hass.states.async_set(f"{domain}.{name}", "on")
    calls = []
    hass.bus.async_listen("call_service", lambda event: calls.append(event.data))
    assert (await web.post(f"{path}/lamps/brighter")).status == 204
    assert made["ellas_lamp"].is_on and not made["lounge_lamp"].is_on and not made["fairy_lights"].is_on
    await hass.async_block_till_done()
    assert [(c["domain"], c["service_data"]["entity_id"]) for c in calls] == [("light", ["light.ellas_lamp"])]


async def test_a_lamp_moved_to_another_room_is_out_of_reach(hass, ella, no_provider):
    _, web, path, made, _ = await ella(lamps=("light.ellas_lamp",))
    er.async_get(hass).async_update_entity("light.ellas_lamp", area_id=ar.async_get(hass).async_get_area_by_name("Lounge").id)
    assert (await web.post(f"{path}/lamps/toggle")).status == 409 and not made["ellas_lamp"].is_on


async def test_with_no_room_there_are_no_lamps(ella, no_provider):
    _, web, path, made, _ = await ella(room=None)
    assert (await web.post(f"{path}/lamps/toggle")).status == 409 and not made["ellas_lamp"].is_on


async def test_the_frame_cannot_give_a_sticker_or_be_read_by_get(ella, no_provider):
    ask, web, path, made, _ = await ella()
    assert (await web.get(f"{path}/lamps/toggle")).status == 405  # a page that loads a picture can't press it
    for do in ("give", "unlock", "on", "toggle/x"):
        assert (await web.post(f"{path}/lamps/{do}")).status in (404, 409)
    assert (await web.post(f"{path}/give")).status == 404
    assert not made["ellas_lamp"].is_on
    assert (await ask())["result"]["children"][0]["path"] == []


async def test_a_wall_screen_cannot_give_stickers(wall, no_provider):  # noqa: F811
    screen, *_ = await wall()
    for what in ("", "/give", "/take_back", "/theme", "/start_again", "/picture", "/key"):
        assert (await screen.ask(f"inglenook/stickers{what}", child="x", chore="Teeth", sticker="crown", do="make", theme="sea"))["error"]["code"] == "not_allowed"


async def test_only_an_administrator_makes_a_key(hass, ella, hass_ws_client, hass_admin_user, no_provider):
    _, web, path, _, child = await ella()
    hass_admin_user.groups = []
    socket = await hass_ws_client(hass)
    await socket.send_json_auto_id({"type": "inglenook/stickers/key", "child": child, "do": "make"})
    assert (await socket.receive_json())["error"]["code"] == "unauthorized"
    assert (await web.get(f"{path}/mark")).status == 200


async def test_a_new_key_ends_the_old_one_and_only_a_fingerprint_is_kept(hass, ella, hass_storage, no_provider):
    ask, web, path, _, _ = await ella()
    key = path.rsplit("/", 1)[1]
    kept = next(value for name, value in hass_storage.items() if name.endswith(".stickers"))
    assert key not in str(kept) and links.fingerprint(key) in str(kept)
    newer = (await ask("/key", do="make"))["result"]["path"]
    with patch.object(frames, "_WAIT_AFTER_A_WRONG_KEY", 0):
        assert (await web.get(f"{path}/mark")).status == 404 and (await web.get(f"{newer}/mark")).status == 200
        await ask("/key", do="remove")
        assert (await web.get(f"{newer}/mark")).status == 404


# --- stickers -----------------------------------------------------------------

async def test_picking_a_sticker(ella, no_provider):
    ask, web, path, _, _ = await ella()
    before = await (await web.get(f"{path}/mark")).text()
    child = (await ask("/give", chore="Teeth", sticker="unicorn"))["result"]
    assert child["path"] == ["unicorn"] and child["chores"][0] == {"text": "Teeth", "sticker": "unicorn"}
    assert await (await web.get(f"{path}/mark")).text() != before
    # Changing their mind isn't a second sticker
    assert (await ask("/give", chore="Teeth", sticker="t-rex"))["result"]["path"] == ["t-rex"]
    assert (await ask("/take_back", chore="Teeth"))["result"]["path"] == []
    assert await (await web.get(f"{path}/mark")).text() == before
    assert (await ask("/take_back", chore="Teeth"))["error"]


@pytest.mark.parametrize("wrong", [{"chore": "Teeth", "sticker": "../secrets"}, {"chore": "Unlock the door", "sticker": "crown"}])
async def test_only_real_chores_and_stickers(ella, no_provider, wrong):
    ask, *_ = await ella()
    assert (await ask("/give", **wrong))["error"] and (await ask())["result"]["children"][0]["path"] == []


async def test_tomorrow_starts_fresh_and_says_nothing_of_what_was_missed(ella, freezer, no_provider):
    ask, web, path, _, _ = await ella()
    await ask("/give", chore="Teeth", sticker="crown")
    freezer.tick(timedelta(days=1))
    child = (await ask())["result"]["children"][0]
    assert child["path"] == ["crown"] and [each["sticker"] for each in child["chores"]] == [None, None]
    assert not any(word in str(child) for word in ("miss", "yesterday", str((dt_util.now() - timedelta(days=1)).date())))
    # Taking back today's can't touch yesterday's
    assert (await ask("/take_back", chore="Teeth"))["error"]


async def test_the_reward_and_starting_again(ella, freezer, no_provider):
    ask, *_ = await ella()
    assert (await ask("/start_again"))["error"]
    for day in range(2):
        for chore, sticker in (("Teeth", "crown"), ("Feed the cat", "fox")):
            await ask("/give", chore=chore, sticker=sticker)
        freezer.tick(timedelta(days=1))
    assert (await ask("/start_again"))["result"]["path"] == ["fox"]  # the fourth counts towards the next
    child = (await ask())["result"]["children"][0]
    assert child["liked"][:2] == ["crown", "fox"]


async def test_a_theme_is_remembered(hass, ella, no_provider):
    ask, *_ = await ella()
    assert (await ask("/theme", theme="sea"))["result"]["theme"] == "sea"
    assert (await ask("/theme", theme="../x"))["error"]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await hass.config_entries.async_reload(entry.entry_id)
    assert (await ask())["result"]["children"][0]["theme"] == "sea"


async def test_the_picture(ella, no_provider):
    ask, web, path, _, _ = await ella()
    reply = await web.get(f"{path}/picture.png")
    assert reply.headers["Cache-Control"] == "no-store"
    with Image.open(BytesIO(await reply.read())) as picture:
        assert picture.format == "PNG" and picture.size == (800, 480)
        assert {colour for _, colour in picture.convert("RGB").getcolors()} <= set(frame_picture.INKS)
    assert (await ask("/picture"))["result"].startswith("iVBOR")


async def test_a_child_taken_out_takes_everything_with_them(hass, ella, hass_storage, no_provider):
    ask, web, path, _, child = await ella()
    await ask("/give", chore="Teeth", sticker="crown")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_remove_subentry(entry, child)
    await hass.async_block_till_done()
    assert (await ask())["result"]["children"] == []
    assert next(value for name, value in hass_storage.items() if name.endswith(".stickers"))["data"] == {}
    with patch.object(frames, "_WAIT_AFTER_A_WRONG_KEY", 0):
        assert (await web.get(f"{path}/mark")).status == 404
    await hass.config_entries.async_remove(entry.entry_id)
    assert not [name for name in hass_storage if name.endswith(".stickers")]


# --- lamps --------------------------------------------------------------------

async def test_on_dimmer_brighter_and_off(ella, no_provider):
    _, web, path, made, _ = await ella()
    lamp = made["ellas_lamp"]
    press = lambda do: web.post(f"{path}/lamps/{do}")  # noqa: E731
    assert (await press("dimmer")).status == 204 and not lamp.is_on
    assert (await press("brighter")).status == 204 and lamp.is_on and lamp.brightness == 51
    for _ in range(6):
        await press("brighter")
    assert lamp.brightness == 255
    for _ in range(6):
        await press("dimmer")
    assert lamp.is_on and lamp.brightness == 13  # never dimmed right out
    await press("toggle")
    assert not lamp.is_on and not made["fairy_lights"].is_on
    lamp.broken = True
    assert (await press("toggle")).status == 409


# --- the settings -------------------------------------------------------------

async def test_adding_a_child(hass, ella, no_provider):
    await ella()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    flow = await hass.config_entries.subentries.async_init((entry.entry_id, CHILD), context={"source": "user"})
    typed = {"name": " Pip ", "chores": ["Teeth", " ", "Teeth"], "reward": "Zoo", "goal": 5.0}
    bad = await hass.config_entries.subentries.async_configure(flow["flow_id"], {**typed, "name": " ", "chores": []})
    assert bad["errors"] == {"name": "no_name", "chores": "how_many_chores"}
    done = await hass.config_entries.subentries.async_configure(flow["flow_id"], typed)
    assert done["type"] == "create_entry"
    pip = next(each for each in entry.subentries.values() if each.title == "Pip")
    assert pip.data["chores"] == ["Teeth"] and pip.data["goal"] == 5
    flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, CHILD), context={"source": "reconfigure", "subentry_id": pip.subentry_id}
    )
    done = await hass.config_entries.subentries.async_configure(flow["flow_id"], {**typed, "goal": 4})
    assert done["reason"] == "reconfigure_successful" and entry.subentries[pip.subentry_id].data["goal"] == 4
