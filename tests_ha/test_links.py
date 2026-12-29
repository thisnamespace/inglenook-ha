"""A screen with a link of its own, and no sign-in, through a real Home Assistant with its
web pages running. Everything is invented."""
import asyncio
import base64
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from aiohttp import WSMsgType
from homeassistant.components import websocket_api
from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util
from test_day import home  # noqa: F401  (a fixture)
from test_pins import pinned  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)
from test_screen_by_voice import house  # noqa: F401  (a fixture)

from custom_components.inglenook import board, detectors, links
from custom_components.inglenook.const import DOMAIN

SOCKET = "/api/inglenook/screen"


@pytest.fixture
def expected_lingering_timers():
    """aiohttp's own, on a connection that has just been closed."""
    return True


class Wall:
    """The page's half."""

    def __init__(self, socket):
        self._socket, self._id, self.heard = socket, 0, []

    async def ask(self, kind, **more):
        self._id += 1
        await self._socket.send_json({"id": self._id, "type": kind, **more})
        while True:
            said = await self._socket.receive_json(timeout=3)
            if said.get("id") == self._id and said["type"] == "result":
                if kind.endswith("/listen") and said["success"]:
                    self.first = (await self._socket.receive_json(timeout=3))["event"]
                return said
            self.heard.append(said)

    async def hears(self):
        return self.heard.pop(0) if self.heard else await self._socket.receive_json(timeout=3)


async def _make(hass, hass_ws_client, room="Kitchen"):
    area = ar.async_get(hass).async_get_or_create(room)
    owner = await hass_ws_client(hass)
    await owner.send_json_auto_id({"type": "inglenook/board/links", "do": "make", "room": area.id})
    made = (await owner.receive_json())["result"]
    return owner, area, made["path"].split("#")[1], made["links"][-1]["id"]


async def _open(web, key):
    socket = await web.ws_connect(SOCKET)
    await socket.send_json({"key": key})
    return socket


@pytest.fixture
def wall(hass, screen, hass_ws_client, hass_client_no_auth):  # noqa: F811
    async def start(picked=PICKED, room="Kitchen"):
        ask, family, chores = await screen(picked)
        owner, area, key, link = await _make(hass, hass_ws_client, room)
        web = await hass_client_no_auth()
        socket = await _open(web, key)
        ready = await socket.receive_json()
        assert ready == {"type": "ready", "room": area.id, "age": ready["age"]}
        return Wall(socket), owner, link, key, web, chores

    return start


async def test_the_board_can_be_read_and_ticked(wall, no_provider):
    screen, _, _, _, _, chores = await wall()
    seen = (await screen.ask("inglenook/board"))["result"]
    assert seen["chores"][0]["items"][0]["text"] == "Lay the table"
    assert (await screen.ask("inglenook/board/tick", list="todo.chores", uid="a", done=True))["success"]
    assert chores.list[0].status == "completed"


async def test_it_hears_that_something_changed(wall, no_provider):
    screen, _, _, _, _, chores = await wall()
    await screen.ask("inglenook/board/listen")
    chores.list = []
    chores.async_write_ha_state()
    assert (await screen.hears())["event"] == {"changed": True}


async def test_it_can_do_nothing_else(hass, wall, no_provider):
    """Every command Home Assistant has, bar the few that are allowed."""
    screen, *_ = await wall()
    every = set(hass.data[websocket_api.DOMAIN])
    assert links.MAY <= every and len(links.MAY) == 9
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append(e.data))
    for kind in sorted(every - links.MAY):
        reply = await screen.ask(
            kind, domain="lock", service="unlock", target={"entity_id": "lock.front_door"}, do="make", room="x", pin="x"
        )
        assert reply["error"]["code"] == "not_allowed", kind
    await hass.async_block_till_done()
    assert calls == []


async def test_the_rest_of_home_assistant_does_not_know_it(wall, no_provider):
    _, _, _, key, web, _ = await wall()
    for address in ("/api/states", "/api/config", "/api/inglenook/pins/x"):
        assert (await web.get(address, headers={"Authorization": f"Bearer {key}"})).status == 401
    socket = await web.ws_connect("/api/websocket")
    await socket.receive_json()
    await socket.send_json({"type": "auth", "access_token": key})
    assert (await socket.receive_json())["type"] == "auth_invalid"


async def test_it_keeps_to_its_own_room(hass, wall, no_provider):
    screen, *_ = await wall()
    lounge = ar.async_get(hass).async_get_or_create("Lounge").id
    kitchen = ar.async_get(hass).async_get_area_by_name("Kitchen").id
    await screen.ask("inglenook/board/listen", room=lounge)
    assert board.is_open_in(hass, kitchen) and not board.is_open_in(hass, lounge)
    assert board.async_turn_page(hass, (kitchen,), "meals")
    assert (await screen.hears())["event"] == {"page": "meals"}


@pytest.mark.parametrize("said", [{"key": "x" * 43}, {"key": None}, {"key": ["a"]}, {}, [], "hello"])
async def test_a_wrong_key_gets_nothing(wall, no_provider, said):
    *_, web, _ = await wall()
    with patch.object(links.asyncio, "sleep", return_value=None):
        socket = await web.ws_connect(SOCKET)
        await socket.send_json(said)
        reply = await socket.receive(timeout=3)
    assert reply.type is WSMsgType.CLOSE and reply.data == 4003


async def test_only_at_home(wall, no_provider):
    *_, key, web, _ = await wall()
    with patch.object(links, "is_local", return_value=False):
        assert (await web.get(SOCKET)).status == 404


async def test_taking_a_link_back_closes_the_screen(wall, no_provider):
    screen, owner, link, key, web, _ = await wall()
    await owner.send_json_auto_id({"type": "inglenook/board/links", "do": "list"})
    assert [each["open"] for each in (await owner.receive_json())["result"]["links"]] == [True]
    await owner.send_json_auto_id({"type": "inglenook/board/links", "do": "remove", "link": link})
    assert (await owner.receive_json())["result"]["links"] == []
    assert (await screen._socket.receive(timeout=3)).type is WSMsgType.CLOSE
    with patch.object(links.asyncio, "sleep", return_value=None):
        assert (await (await _open(web, key)).receive(timeout=3)).data == 4003


async def test_only_an_administrator_makes_one(hass, wall, hass_ws_client, hass_admin_user, no_provider):
    await wall()
    hass_admin_user.groups = []
    guest = await hass_ws_client(hass)
    for do in ("list", "make", "remove"):
        await guest.send_json_auto_id({"type": "inglenook/board/links", "do": do, "room": "kitchen"})
        assert (await guest.receive_json())["error"]["code"] == "unauthorized"


async def test_the_key_is_not_kept(hass, wall, hass_storage, no_provider):
    *_, key, _, _ = await wall()
    await hass.async_block_till_done()
    kept = [json.dumps(value) for name, value in hass_storage.items() if name.endswith(".links")]
    assert kept and key not in str(hass_storage)


async def test_removing_inglenook_forgets_every_link(hass, wall, hass_storage, no_provider):
    *_, key, web, _ = await wall()
    await hass.config_entries.async_remove(hass.config_entries.async_entries(DOMAIN)[0].entry_id)
    await hass.async_block_till_done()
    assert not [name for name in hass_storage if name.endswith(".links")]
    assert (await web.get(SOCKET)).status == 404


async def test_the_page_holds_nothing_and_may_load_only_its_own(wall, no_provider):
    *_, key, web, _ = await wall()
    page = await web.get(links.PAGE_URL)
    words = await page.text()
    assert page.status == 200 and "http" not in words.replace("https", "") and key not in words
    rules = page.headers["Content-Security-Policy"]
    assert "default-src 'none'" in rules and "frame-ancestors 'none'" in rules and "script-src 'self';" in rules
    for file in ("wall.js", "wall.css", "board.js"):
        assert (await web.get(f"/inglenook_screen/{file}")).status == 200


async def test_a_pinned_photo_comes_through_the_link(hass, pinned, hass_ws_client, hass_client_no_auth, no_provider):  # noqa: F811
    ask, pin, *_ = await pinned()
    await pin(day=(dt_util.now().date() + timedelta(1)).isoformat())
    _, _, key, _ = await _make(hass, hass_ws_client)
    socket = await _open(await hass_client_no_auth(), key)
    await socket.receive_json()
    screen = Wall(socket)
    up = (await screen.ask("inglenook/board"))["result"]["pins"][0]["id"]
    assert (await screen.ask("inglenook/board/photo", pin=up))["result"].startswith("/9j/")  # a JPEG
    assert (await screen.ask("inglenook/board/photo", pin="../../secrets"))["result"] is None
    assert (await screen.ask("inglenook/board/unpin", pin=up))["error"]["code"] == "not_allowed"


async def test_a_camera_comes_a_picture_at_a_time_and_never_with_its_key(hass, house, hass_ws_client, hass_client_no_auth, no_provider):  # noqa: F811
    ask, _, _ = await house()
    hass.states.async_set("camera.cot", "idle", {"friendly_name": "Baby monitor", "access_token": "for-the-cot"})
    _, _, key, _ = await _make(hass, hass_ws_client)
    socket = await _open(await hass_client_no_auth(), key)
    await socket.receive_json()
    screen = Wall(socket)
    screen._socket_web = await hass_client_no_auth()
    await screen.ask("inglenook/board/listen")
    await ask("show me the baby monitor")
    event = (await screen.hears())["event"]
    assert event["camera"] == "camera.cot"
    assert event["camera_state"] == {"friendly_name": "Baby monitor"}

    taken = []

    async def picture(_hass, camera, **_):
        taken.append(camera)
        return SimpleNamespace(content=b"\xff\xd8 the cot")

    with patch("homeassistant.components.camera.async_get_image", picture):
        assert base64.b64decode((await screen.ask("inglenook/board/frame", camera="camera.front_door"))["result"]) == b"\xff\xd8 the cot"
        assert taken == ["camera.cot"]  # whatever it asks for
        await ask("close the camera")
        assert (await screen.ask("inglenook/board/frame"))["result"] is None
        lounge = await _open(screen._socket_web, (await _make(hass, hass_ws_client, "Lounge"))[2])
        await ask("show me the baby monitor")
        await lounge.receive_json()
        kitchen = ar.async_get(hass).async_get_or_create("Kitchen").id
        # It's not up in that room, whichever it says it's in
        assert (await Wall(lounge).ask("inglenook/board/frame", room=kitchen))["result"] is None
    assert "for-the-cot" not in str(screen.heard) + str(event)
    assert (await screen.ask("inglenook/board/frame"))["result"] is None  # one that fails says nothing


async def test_a_screen_that_was_away_is_told_what_has_gone(hass, wall, no_provider):
    screen, _, _, key, web, _ = await wall()
    await screen.ask("inglenook/board/listen")
    assert screen.first == {"alerts": [], "playing": [], "timers": [], "done": [], "camera": None, "recipe": None, "step": 0, "keep": 0, "ringing": None}
    timer = (await screen.ask("inglenook/board/timer", do="start", seconds=600, name="pasta"))["result"]["timer"]
    again = Wall(await _open(web, key))
    await again._socket.receive_json()
    await again.ask("inglenook/board/listen")
    assert [each["name"] for each in again.first["timers"]] == ["pasta"]
    await again.ask("inglenook/board/timer", do="cancel", timer=timer, owner="timer_list.inglenook_screen_timers")


async def test_a_smoke_alarm_is_on_every_screen(hass, wall, no_provider, monkeypatch):
    monkeypatch.setattr(detectors, "_CALM", 1)
    screen, _, _, key, web, _ = await wall()
    await screen.ask("inglenook/board/listen")
    hass.states.async_set("binary_sensor.hall", "on", {"device_class": "smoke", "friendly_name": "Hall"})
    (words,) = (await screen.hears())["event"]["alerts"]
    assert words.startswith("The smoke alarm, Hall, is going off. Get everyone out now")
    late = Wall(await _open(web, key))
    await late._socket.receive_json()
    await late.ask("inglenook/board/listen")
    assert late.first["alerts"] == [words]
    hass.states.async_set("alarm_control_panel.home", "triggered")  # not told to a burglar
    hass.states.async_set("binary_sensor.hall", "off", {"device_class": "smoke", "friendly_name": "Hall"})
    assert (await screen.hears())["event"]["alerts"] == []
    hass.states.async_set("alarm_control_panel.home", "disarmed")
    await asyncio.sleep(1.5)


async def test_with_the_screen_off_the_link_does_nothing(hass, wall, no_provider):
    screen, _, _, key, web, _ = await wall()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "screen": {**PICKED, "on": False}})
    await hass.async_block_till_done()
    assert (await screen._socket.receive(timeout=3)).type is WSMsgType.CLOSE
    assert (await web.get(SOCKET)).status == 404


async def test_the_link_lasts_when_a_setting_changes(hass, wall, no_provider):
    _, _, _, key, web, _ = await wall()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "screen": {**PICKED, "rest_after": 9}})
    await hass.async_block_till_done()
    socket = await _open(web, key)
    assert (await socket.receive_json(timeout=3))["type"] == "ready"
    await asyncio.sleep(0)


async def test_rubbish_does_not_stop_it(wall, no_provider):
    screen, *_ = await wall()
    for rubbish in ("{", "[]", '{"id": "a"}', '{"id": true, "type": "inglenook/board"}'):
        await screen._socket.send_str(rubbish)
    assert not (await screen.ask("inglenook/board/tick", list=5))["success"]
    assert (await screen.ask("inglenook/board"))["success"]


async def test_a_ringing_alarm_shows_and_can_be_stopped_here_only(hass, wall, no_provider):
    from custom_components.inglenook import reminders

    it, *_ = await wall()
    kept = hass.data[reminders.REMINDERS]
    here = next(a.id for a in ar.async_get(hass).async_list_areas() if a.name == "Kitchen")
    there = ar.async_get(hass).async_get_or_create("Bedroom").id
    assert (await it.ask("inglenook/board/listen", room=None))["success"]
    for area_id in (there, here):
        await kept.add(reminders.new("reminder", dt_util.now() - timedelta(seconds=1), area_id, what="feed the cat"))
        await asyncio.sleep(0.05)
    assert (await it.hears())["event"] == {"ringing": {"kind": "reminder", "words": "Feed the cat"}}
    # It names another room, and its own is the one that stops
    assert (await it.ask("inglenook/board/ring", room=there, do="stop"))["success"]
    assert (await it.hears())["event"] == {"ringing": None}
    assert list(kept._ringing) == [there]
    await kept.async_stop()


async def test_one_screen_cannot_shut_out_the_rest(hass, wall, no_provider, monkeypatch):
    first, owner, _, key, web, _ = await wall()
    more = [await _open(web, key) for _ in range(links.MOST_EACH - 1)]
    for each in more:
        assert (await each.receive_json())["type"] == "ready"
    full = await (await _open(web, key)).receive(timeout=3)
    assert full.data == links.FULL  # not "not known", which would tell them to make a new link
    assert (await first.ask("inglenook/board"))["success"]
    await more[0].close()
    await asyncio.sleep(0.05)
    assert (await (await _open(web, key)).receive_json())["type"] == "ready"


async def test_connections_that_never_say_who_they_are_are_limited(wall, no_provider):
    screen, _, _, key, web, _ = await wall()
    silent = [await web.ws_connect(SOCKET) for _ in range(links.MOST_WAITING)]
    assert (await web.get(SOCKET)).status == 503
    for each in silent:
        await each.close()
    await asyncio.sleep(0.05)
    assert (await (await _open(web, key)).receive_json())["type"] == "ready"
    assert (await screen.ask("inglenook/board"))["success"]


async def test_an_id_used_twice_opens_nothing(hass, wall, no_provider):
    screen, _, _, _, _, _ = await wall()
    room = ar.async_get(hass).async_get_or_create("Kitchen").id
    for _ in range(3):
        await screen.ask("inglenook/board/listen")
    assert hass.data["inglenook_screens_open"][room] == 1
    for _ in range(3):
        await screen._socket.send_json({"id": 2, "type": "inglenook/board/listen"})
    assert (await screen.ask("inglenook/board"))["success"]
    assert hass.data["inglenook_screens_open"][room] == 1
    assert any(each.get("error", {}).get("code") == "id_reuse" for each in screen.heard)


@pytest.mark.parametrize("odd", [["x"], {"a": 1}, None, True, "1"])
async def test_an_odd_message_does_not_break_the_connection(wall, no_provider, caplog, odd):
    screen, _, _, _, _, _ = await wall()
    await screen.ask("inglenook/board/listen")  # or there's nothing to look through
    screen._id += 1
    await screen._socket.send_json({"id": screen._id, "type": "stop", "subscription": odd})
    assert (await screen.ask("inglenook/board"))["success"]
    assert "Error handling" not in caplog.text


async def test_a_room_that_goes_takes_its_link_with_it(hass, wall, no_provider):
    screen, _, _, key, web, _ = await wall()
    areas = ar.async_get(hass)
    areas.async_delete(areas.async_get_or_create("Kitchen").id)
    assert (await screen._socket.receive(timeout=3)).data == links.CLOSED
    assert (await (await _open(web, key)).receive(timeout=3)).data == links.NOT_KNOWN


async def test_it_is_not_there_from_the_internet(wall, no_provider):
    _, _, _, _, web, _ = await wall()
    with patch.object(links, "is_cloud_connection", return_value=True):
        assert (await web.get(SOCKET)).status == 404
