"""A child's chores and stickers, and the frame on their wall, through a real Home Assistant.
Everything here is invented."""
from base64 import b64decode
from datetime import timedelta
from io import BytesIO
from types import MappingProxyType
from unittest.mock import patch

import pytest
from aiohttp import FormData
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
def ella(hass, screen, hass_ws_client, hass_client_no_auth, request):  # noqa: F811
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
        data = {"name": "Ella", "room": room, "lamps": list(lamps), **more}
        child = config_entries.ConfigSubentry(data=MappingProxyType(data), subentry_type=CHILD, title="Ella", unique_id=None)
        hass.config_entries.async_add_subentry(entry, child)
        await hass.async_block_till_done()
        socket = await hass_ws_client(hass)

        async def ask(what="", **also):
            await socket.send_json_auto_id({"type": f"inglenook/stickers{what}", **({"child": child.subentry_id} if what else {}), **also})
            return await socket.receive_json()

        await ask("/chores", chores=["Teeth", "Feed the cat"])
        await ask("/presents", presents=[{"name": "Space stickers", "goal": 3}, {"name": "Swimming", "goal": 5}])
        if "freezer" in request.fixturenames:
            # A Tuesday, whatever day this is run, so there's a day before it and days to come
            now = dt_util.utcnow()
            request.getfixturevalue("freezer").move_to((now + timedelta(days=(1 - now.weekday()) % 7)).replace(hour=12))
        web = await hass_client_no_auth()
        path = (await ask("/key", do="make"))["result"]["path"]
        return ask, web, path, made, child.subentry_id

    return start


def _week(child, chore):
    return next(each["week"] for each in child["chores"] if each["text"] == chore)


# --- what a frame may not do -------------------------------------------------

async def test_the_wrong_key_gets_nothing(ella, no_provider):
    _, web, path, made, _ = await ella()
    with patch.object(frames, "_WAIT_AFTER_A_WRONG_KEY", 0):
        for wrong in (path[:-1], path + "x", "/api/inglenook/frame/x", "/api/inglenook/frame/%20"):
            assert (await web.get(f"{wrong}/mark")).status == 404
            for each in ("", "/state", "/picture.png", "/picture.jpg"):
                assert (await web.get(wrong + each)).status == 404
            assert (await web.post(f"{wrong}/lamps/toggle")).status == 404
    assert not any(lamp.is_on for lamp in made.values())


async def test_it_works_on_the_home_network_only(ella, no_provider):
    _, web, path, made, _ = await ella()
    with patch.object(frames, "at_home", return_value=False):
        for each in ("", "/state", "/mark", "/picture.png", "/picture.jpg"):
            assert (await web.get(path + each)).status == 404
        assert (await web.post(f"{path}/lamps/toggle")).status == 404
    assert not made["ellas_lamp"].is_on


async def test_its_key_opens_nothing_else(hass, ella, no_provider):
    _, web, path, _, _ = await ella()
    key = path.rsplit("/", 1)[1]
    for address in ("/api/states", "/api/config", "/api/inglenook/pins/x", "/api/inglenook/stickers/x/y"):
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


@pytest.mark.parametrize("says", ["entity_id", "group_entities"])  # by who made the group
async def test_a_group_with_a_lamp_somewhere_else(hass, ella, says, no_provider):
    _, web, path, made, _ = await ella(lamps=("light.ellas_lamp",))
    state = hass.states.get("light.ellas_lamp")
    hass.states.async_set("light.ellas_lamp", state.state, {**state.attributes, says: ["light.fairy_lights", "light.lounge_lamp"]})
    assert (await web.post(f"{path}/lamps/toggle")).status == 409
    hass.states.async_set("light.ellas_lamp", state.state, {**state.attributes, says: ["light.fairy_lights"]})
    assert (await web.post(f"{path}/lamps/toggle")).status == 204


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
    for what in ("", "/give", "/take_back", "/theme", "/chores", "/often", "/forget_chore", "/presents", "/no_photo", "/given", "/picture", "/key"):
        assert (await screen.ask(f"inglenook/stickers{what}", child="x", chore="Teeth", sticker="crown", do="make", theme="sea", chores=["x"], presents=[], present="x", often=True))["error"]["code"] == "not_allowed"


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

async def test_picking_a_sticker(ella, freezer, no_provider):
    ask, web, path, _, _ = await ella()
    before = await (await web.get(f"{path}/mark")).text()
    child = (await ask("/give", chore="Teeth", sticker="unicorn"))["result"]
    assert child["path"] == ["unicorn"] and child["chores"][0]["picture"] == "toothbrush" and _week(child, "Teeth") == [None, "unicorn", None, None, None, None, None]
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


async def test_the_week_fills_up_and_says_nothing_of_what_was_missed(ella, freezer, no_provider):
    ask, web, path, *_ = await ella()
    await ask("/give", chore="Teeth", sticker="crown")
    before = await (await web.get(f"{path}/mark")).text()
    freezer.tick(timedelta(days=2))
    child = (await ask())["result"]["children"][0]
    assert child["today"] == 3 and _week(child, "Teeth") == [None, "crown", None, None, None, None, None]
    assert _week(child, "Feed the cat") == [None] * 7 and child["path"] == ["crown"]
    assert "miss" not in str(child)
    assert await (await web.get(f"{path}/mark")).text() != before  # today's column has moved
    assert (await ask("/take_back", chore="Teeth"))["error"]  # today's, and there isn't one


async def test_monday_starts_a_clean_chart_and_keeps_the_stickers(hass, ella, freezer, hass_storage, no_provider):
    ask, *_ = await ella()
    await ask("/give", chore="Teeth", sticker="crown")
    freezer.tick(timedelta(days=6))
    child = (await ask())["result"]["children"][0]
    assert child["today"] == 0 and _week(child, "Teeth") == [None] * 7 and child["path"] == ["crown"]
    await ask("/give", chore="Teeth", sticker="fox")
    kept = next(value for name, value in hass_storage.items() if name.endswith(".stickers"))["data"]
    assert [list(each["week"]) for each in kept.values()] == [[child["days"][0]]]  # last week isn't kept


async def test_a_day_earlier_this_week_and_no_other(ella, freezer, no_provider):
    ask, *_ = await ella()
    days = (await ask())["result"]["children"][0]["days"]
    assert days[1] == dt_util.now().date().isoformat() and len(days) == 7
    child = (await ask("/give", chore="Teeth", sticker="crown", day=days[0]))["result"]
    assert _week(child, "Teeth")[:2] == ["crown", None]
    last_week = (dt_util.now() - timedelta(days=2)).date().isoformat()
    for wrong in (days[2], days[6], last_week, "yesterday", ""):
        reply = await ask("/give", chore="Teeth", sticker="fox", day=wrong or "x")
        assert reply["error"], wrong
    assert _week((await ask("/take_back", chore="Teeth", day=days[0]))["result"], "Teeth") == [None] * 7


async def test_a_present_is_earned_and_the_next_one_follows(ella, freezer, no_provider):
    ask, web, path, *_ = await ella()
    assert (await ask("/given"))["error"]
    for _ in range(2):
        for chore, sticker in (("Teeth", "crown"), ("Feed the cat", "fox")):
            await ask("/give", chore=chore, sticker=sticker)
        freezer.tick(timedelta(days=1))
    child = (await ask("/given"))["result"]
    assert child["path"] == ["fox"]  # the fourth counts towards the next
    assert [each["name"] for each in child["presents"]] == ["Swimming"] and child["goal"] == 5
    assert child["liked"][:2] == ["crown", "fox"]
    assert (await ask("/given"))["error"]


async def test_a_sticker_every_time(ella, freezer, no_provider):
    ask, web, path, *_ = await ella()
    child = (await ask("/chores", chores=["Big toilet", "Teeth"]))["result"]
    assert [each["often"] for each in child["chores"]] == [True, False]  # some are to encourage every time
    before = await (await web.get(f"{path}/mark")).text()
    for sticker in ("crown", "fox", "crown"):
        child = (await ask("/give", chore="Big toilet", sticker=sticker))["result"]
    toilet = child["chores"][0]
    assert child["path"] == ["crown", "fox", "crown"] and toilet["many"][1] == 3 and toilet["week"][1] == "crown"
    assert await (await web.get(f"{path}/mark")).text() != before
    child = (await ask("/take_back", chore="Big toilet"))["result"]
    assert child["path"] == ["crown", "fox"] and child["chores"][0]["week"][1] == "fox"
    # Back to one a day keeps what's there, and changes the last from then on
    child = (await ask("/often", chore="Big toilet", often=False))["result"]
    assert (await ask("/give", chore="Big toilet", sticker="owl"))["result"]["path"] == ["crown", "owl"]
    assert (await ask("/often", chore="Nothing", often=True))["error"]
    # It isn't switched back on by swapping it out and in
    await ask("/chores", chores=["Teeth"])
    assert (await ask("/chores", chores=["Big toilet"]))["result"]["chores"][0]["often"] is False


async def test_only_so_many_in_a_day(ella, freezer, no_provider):
    ask, *_ = await ella()
    await ask("/often", chore="Teeth", often=True)
    given = [await ask("/give", chore="Teeth", sticker="crown") for _ in range(10)]
    assert [bool(each.get("result")) for each in given] == [True] * 8 + [False] * 2


# --- what a grown-up chooses ---------------------------------------------------

async def test_swapping_chores(ella, freezer, no_provider):
    ask, web, path, *_ = await ella()
    await ask("/give", chore="Teeth", sticker="crown")
    child = (await ask("/chores", chores=[" Water  plants ", "water PLANTS", "Teeth"]))["result"]
    assert [(each["text"], each["week"][1]) for each in child["chores"]] == [("water PLANTS", None), ("Teeth", "crown")]
    assert [each["text"] for each in child["known"]] == ["Feed the cat"] and child["path"] == ["crown"]
    # Taking off one that's done keeps its sticker, and putting it back can't earn a second
    child = (await ask("/chores", chores=["Feed the cat"]))["result"]
    assert child["path"] == ["crown"] and [(each["text"], each["gone"]) for each in child["before"]] == [("Teeth", True)]
    child = (await ask("/chores", chores=["Teeth"]))["result"]
    assert child["chores"][0]["week"][1] == "crown" and child["before"] == [] and [each["text"] for each in child["known"]] == ["Feed the cat", "water PLANTS"]
    child = (await ask("/forget_chore", chore="water PLANTS"))["result"]
    assert [each["text"] for each in child["known"]] == ["Feed the cat"]
    assert (await ask("/forget_chore", chore="Teeth"))["error"]  # it's one of today's


@pytest.mark.parametrize("wrong", [[], [" "], ["a", "b", "c", "d", "e", "f", "g"]])
async def test_between_one_and_six_chores(ella, no_provider, wrong):
    ask, *_ = await ella()
    assert (await ask("/chores", chores=wrong))["error"]
    assert len((await ask())["result"]["children"][0]["chores"]) == 2


async def test_only_so_many_old_chores_are_kept(ella, no_provider):
    ask, *_ = await ella()
    for number in range(40):
        await ask("/chores", chores=[f"Chore {number}"])
    known = [each["text"] for each in (await ask())["result"]["children"][0]["known"]]
    assert len(known) == 24 and known[0] == "Chore 38"


def _form(raw):
    form = FormData()
    form.add_field("photo", raw, filename="photo.jpg", content_type="image/jpeg")
    return form


def _shot(colour, size=(900, 500)):
    out, exif = BytesIO(), Image.Exif()
    exif[0x010E] = "where it was taken"
    Image.new("RGB", size, colour).save(out, "JPEG", exif=exif)
    return out.getvalue()


async def test_a_photo_of_the_real_present(hass, ella, hass_client, no_provider):
    ask, web, path, _, child = await ella()
    signed_in = await hass_client()
    first, second = (await ask())["result"]["children"][0]["presents"]
    at = f"/api/inglenook/stickers/{child}/{first['id']}"
    before = await (await web.get(f"{path}/mark")).text()
    assert (await signed_in.get(at)).status == 404
    said = await signed_in.post(at, data=_form(_shot("orange")))
    assert said.status == 200 and (await said.json())["presents"][0]["photo"]
    raw = await (await signed_in.get(at)).read()
    with Image.open(BytesIO(raw)) as photo:
        assert photo.size == (600, 600) and not photo.getexif()
    assert await (await web.get(f"{path}/mark")).text() != before
    with Image.open(BytesIO(await (await web.get(f"{path}/picture.jpg")).read())) as picture:
        red, green, blue = picture.getpixel((1310, 330))
        assert red > 220 and 130 < green < 200 and blue < 60
    # Only someone signed in may see it or change it
    assert (await web.get(at)).status == 401 and (await web.post(at, data=_form(_shot("red")))).status == 401
    # Another takes its place, renaming keeps it, and taking the present off deletes it
    assert (await signed_in.post(at, data=_form(_shot("blue")))).status == 200
    kept = list(frames.folder(hass).iterdir())
    assert len(kept) == 1
    now = (await ask("/presents", presents=[{**{k: second[k] for k in ("id", "name", "goal")}}, {"id": first["id"], "name": "A big set", "goal": 4}]))["result"]["presents"]
    assert [each["name"] for each in now] == ["Swimming", "A big set"] and now[1]["photo"] == kept[0].stem
    await ask("/presents", presents=[])
    assert not list(frames.folder(hass).iterdir())


async def test_what_isnt_a_photo_or_a_present(ella, hass_client, no_provider):
    ask, _, _, _, child = await ella()
    signed_in = await hass_client()
    present = (await ask())["result"]["children"][0]["presents"][0]["id"]
    assert (await signed_in.post(f"/api/inglenook/stickers/{child}/{present}", data=_form(b"<html>"))).status == 400
    assert (await signed_in.post(f"/api/inglenook/stickers/{child}/{present}")).status == 400
    for wrong in (f"{child}/x", f"x/{present}", f"{child}/..%2F..%2Fsecrets"):
        assert (await signed_in.post(f"/api/inglenook/stickers/{wrong}", data=_form(_shot("red")))).status in (400, 404)
        assert (await signed_in.get(f"/api/inglenook/stickers/{wrong}")).status in (400, 404)


@pytest.mark.parametrize("wrong", [[{"name": " ", "goal": 5}], [{"name": "A", "goal": 2}], [{"name": "A", "goal": 31}], [{"name": "A", "goal": 5}] * 7, [{"name": "A"}]])
async def test_presents_that_make_no_sense(ella, no_provider, wrong):
    ask, *_ = await ella()
    assert (await ask("/presents", presents=wrong))["error"]
    assert len((await ask())["result"]["children"][0]["presents"]) == 2


async def test_changing_these_never_restarts_anything(hass, ella, no_provider):
    ask, *_ = await ella()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    with patch.object(hass.config_entries, "async_reload") as again:
        await ask("/chores", chores=["Teeth"])
        await ask("/presents", presents=[])
        await hass.async_block_till_done()
    assert not again.called and entry.state is config_entries.ConfigEntryState.LOADED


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
    with Image.open(BytesIO(await (await web.get(f"{path}/picture.jpg")).read())) as picture:
        assert picture.format == "JPEG" and picture.size == (1600, 1000)
    with Image.open(BytesIO(b64decode((await ask("/picture"))["result"]))) as picture:
        assert picture.size == (800, 500)
    # Drawn once for each kind, until something on it changes
    with patch.object(frame_picture, "draw", return_value=b"new") as drawing:
        await web.get(f"{path}/picture.jpg")
        assert not drawing.called
        await ask("/give", chore="Teeth", sticker="crown")
        assert await (await web.get(f"{path}/picture.jpg")).read() == b"new"


async def test_the_page_for_a_tablet(ella, no_provider):
    ask, web, path, *_ = await ella()
    reply = await web.get(path)
    page = await reply.text()
    rules = reply.headers["Content-Security-Policy"]
    nonce = rules.split("'nonce-")[1].split("'")[0]
    assert page.count(f'nonce="{nonce}"') == 2 and "NONCE" not in page and "default-src 'none'" in rules
    assert "Ella" not in page and path.rsplit("/", 1)[1] not in page
    assert nonce not in (await web.get(path)).headers["Content-Security-Policy"]
    state = await (await web.get(f"{path}/state")).json()
    assert state == {"mark": await (await web.get(f"{path}/mark")).text(), "lamps": True, "dark": False}


@pytest.mark.parametrize("start, end, hour, dark", [
    ("19:00:00", "07:00:00", 20, True), ("19:00:00", "07:00:00", 3, True), ("19:00:00", "07:00:00", 7, False), ("19:00:00", "07:00:00", 12, False),
    ("01:00:00", "05:00:00", 3, True), ("01:00:00", "05:00:00", 20, False), ("19:00:00", None, 20, False),
])
async def test_dark_at_night(ella, freezer, no_provider, start, end, hour, dark):
    _, web, path, *_ = await ella(dark_from=start, dark_until=end)
    freezer.move_to(dt_util.now().replace(hour=hour, minute=0, second=1))
    assert (await (await web.get(f"{path}/state")).json())["dark"] is dark
    assert (await web.post(f"{path}/lamps/toggle")).status == 204  # her lamp works all night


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
    typed = {"name": " Pip ", "dark_from": "18:30:00", "dark_until": "07:00:00"}
    bad = await hass.config_entries.subentries.async_configure(flow["flow_id"], {**typed, "name": " "})
    assert bad["errors"] == {"name": "no_name"}
    done = await hass.config_entries.subentries.async_configure(flow["flow_id"], typed)
    assert done["type"] == "create_entry"
    pip = next(each for each in entry.subentries.values() if each.title == "Pip")
    assert pip.data["dark_from"] == "18:30:00"
    flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, CHILD), context={"source": "reconfigure", "subentry_id": pip.subentry_id}
    )
    done = await hass.config_entries.subentries.async_configure(flow["flow_id"], {"name": "Pip"})
    assert done["reason"] == "reconfigure_successful" and "dark_from" not in entry.subentries[pip.subentry_id].data
