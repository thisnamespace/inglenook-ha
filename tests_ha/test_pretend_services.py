"""The invented services in tools/pretend_services and the photos in tools/pretend_photos, with a
phone asking for them. They're what somebody tries a phone against, so they have to work together.
The photo library here only takes what it's given: the real one is tried in Docker."""
import importlib.util
import io
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import custom_components
import pytest
import yaml
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.loader import DATA_CUSTOM_COMPONENTS
from homeassistant.setup import async_setup_component
from PIL import Image
from pretend import linked  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_photos import SAM, Service
from test_screen import screen  # noqa: F401  (a fixture)

TOOLS = Path(__file__).parents[1] / "tools"


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture(autouse=True)
def _here(hass, monkeypatch):
    monkeypatch.setattr(custom_components, "__path__", [*custom_components.__path__, str(TOOLS)])
    hass.data.pop(DATA_CUSTOM_COMPONENTS, None)


def _make():
    spec = importlib.util.spec_from_file_location("make_photos", TOOLS / "pretend_photos/make.py")
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


SCRIPT = {"pretend_ask_for_a_film": {
    "alias": "Ask for a film", "description": "Pretends to ask for a film you haven't got.", "fields": {"title": {"name": "Film", "required": True, "selector": {"text": None}}},
    "sequence": [{"action": "pretend_services.request_film", "data": {"title": "{{ title }}"}, "response_variable": "said"}, {"stop": "Done", "response_variable": "said"}],
}}


async def test_a_phone_can_ask_all_of_it(hass, linked):  # noqa: F811
    assert await async_setup_component(hass, "pretend_services", {"pretend_services": None})
    assert await async_setup_component(hass, "script", {"script": SCRIPT})
    it = await linked()
    await hass.async_block_till_done()
    picked = {"coming": ["calendar.on_the_way_to_watch"], "downloads": ["sensor.moon_harbour", "sensor.waiting_to_download", "sensor.space_left_for_films"], "scripts": ["script.pretend_ask_for_a_film"]}
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "services": picked})
    await hass.async_block_till_done()
    sam = await it.phone(kinds=["services"])
    coming, downloads, film = (await sam.ask("abilities"))["list"]
    (week,) = (await sam.ask("do", {"id": coming["id"], "v": 1}))["show"]
    assert [each["items"][0]["title"] for each in week["days"]] == ["Lighthouse Street - Fog", "The Paper Rocket", "Lighthouse Street - Low Water", "Moon Harbour"]
    assert [each["is"] for each in (await sam.ask("do", {"id": downloads["id"], "v": 1}))["show"]] == ["progress", "figure", "figure"]
    for once, words in (("1", "Asked for Tin Robot. It usually takes a day."), ("2", "tin robot has been asked for already.")):
        said = await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "Tin Robot" if once == "1" else "tin robot"}, "once": once})
        assert said == {"result": {"ok": True}, "show": [{"is": "line", "text": words}]}


class New(Service):
    """A library that nobody has set up. It keeps what it's sent, as far as make.py goes."""

    def __init__(self):
        super().__init__(3)
        self.sent, self.owner, self.places = {}, None, True

    async def answer(self, request):
        path, how = request.match_info["path"], request.method
        if path == "server/ping":
            return web.json_response({"res": "pong"})
        if path == "server/config":
            return web.json_response({"isInitialized": self.owner is not None})
        if path == "assets" and how == "POST":
            form = await request.post()
            its = f"a{len(self.sent)}"
            self.sent[form["filename"]] = raw = form["assetData"].file.read()
            datetime.fromisoformat(form["fileCreatedAt"])
            about = Image.open(io.BytesIO(raw)).getexif()
            taken, gps = datetime.strptime(about.get_ifd(0x8769)[0x9003], "%Y:%m:%d %H:%M:%S"), about.get_ifd(0x8825)
            city = {54: "Whitby" if gps and float(gps[4][0]) < 1 else "Keswick", 52: "Norwich"}[int(gps[2][0])] if gps else None
            self.photo(its, None, day=str(taken.date()), at=f"{taken:%H:%M}", city=city, originalFileName=form["filename"])
            return web.json_response({"id": its, "status": "created"}, status=201)
        sent = json.loads(said) if (said := await request.text()) else None
        if path == "auth/admin-sign-up":
            self.owner = sent
            return web.json_response({"id": SAM}, status=201)
        if path == "auth/login":
            assert (sent["email"], sent["password"]) == (self.owner["email"], self.owner["password"])
            return web.json_response({"accessToken": "in"}, status=201)
        if "Authorization" in request.headers:
            assert request.headers["Authorization"] == "Bearer in"
            if path == "admin/users":
                return web.json_response({"id": f"u-{sent['name'].lower()}"}, status=201)
            if path == "api-keys":
                return web.json_response({"secret": "a-key", "apiKey": {}}, status=201)
            if path == "albums":
                self.album(f"al{len(self.albums)}", *(each["userId"] for each in sent["albumUsers"]), name=sent["albumName"])
                self.albums[f"al{len(self.albums) - 1}"]["has"] = sent["assetIds"]
                return web.json_response({}, status=201)
            return web.json_response(self.assets[path.partition("/")[2]])
        return await super().answer(request)


async def test_the_photos(hass, linked, tmp_path, socket_enabled):  # noqa: F811
    """Made, set up by themselves, and then found, grouped and made into an album from a phone."""
    service = New()
    await service.server.start_server()
    url, make = str(service.server.make_url("")).rstrip("/"), _make()
    assert await hass.async_add_executor_job(make.make, url, str(tmp_path), 0.01)
    left = json.loads((tmp_path / "pretend_photos.json").read_text())
    assert left["url"] == url and left["key"] == "a-key" and len(service.sent) == 55
    # Again, it does nothing. And one that's somebody's own is left alone
    assert await hass.async_add_executor_job(make.make, url, str(tmp_path), 0.01) and len(service.sent) == 55
    other = tmp_path / "other"
    other.mkdir()
    assert not await hass.async_add_executor_job(make.make, url, str(other), 0.01) and len(service.sent) == 55 and not list(other.iterdir())

    with patch.object(hass.config, "path", lambda *parts: str(tmp_path.joinpath(*parts))):
        assert await async_setup_component(hass, "pretend_services", {"pretend_services": None})
        with patch("homeassistant.components.immich.coordinator.ImmichDataUpdateCoordinator._async_update_data", return_value=None), patch("homeassistant.components.immich.PLATFORMS", []):
            hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
            await hass.async_block_till_done()
    (library,) = hass.config_entries.async_entries("immich")
    it = await linked()
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "services": {"photos": [f"{library.entry_id}/u-jo"]}})
    await hass.async_block_till_done()
    sam = await it.phone(kinds=["photos"])
    groups = (await sam.ask("do", {"id": "photos.albums", "v": 1}))["show"][0]["items"]
    assert [(each["title"], each["count"]) for each in groups] == [("Whitby", 14), ("Keswick", 12)]
    found = (await sam.ask("do", {"id": "photos.search", "v": 1, "with": {"place": "keswick"}}))["show"][0]["items"]
    assert len(found) == 12  # the one that's shared with Gran isn't there
    assert (await sam.ask("do", {"id": "photos.make_album", "v": 1, "with": {"group": groups[0]["id"], "name": "Whitby"}, "once": "1"}))["result"] == {"ok": True}
    await service.server.close()


def test_the_compose_file_is_only_for_this_computer():
    its = yaml.safe_load((TOOLS / "pretend_photos/compose.yaml").read_text())
    assert [each["ports"] for each in its["services"].values() if "ports" in each] == [["127.0.0.1:2283:2283"]]
    assert set(its["volumes"]) == {"pictures", "models", "database"} and all(not each.startswith((".", "/")) for one in its["services"].values() for each in one.get("volumes", ()))
