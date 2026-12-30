"""The shared photos, from a phone to a photo service that isn't one: a small web server on this
machine that answers as Immich does, set up through Home Assistant's own integration for it. It
behaves as version 3 or as version 2, since they differ. Every photo, place and person is invented.
What only a real one can prove is how good its own search is, and how long a big library takes."""
import asyncio
import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from PIL import Image
from pretend import linked  # noqa: F401  (a fixture)
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import abilities
from custom_components.inglenook.ability_rules import may_be_offered
from custom_components.inglenook.connectors import photos as connector

SAM, JO, GRAN = "u-sam", "u-jo", "u-gran"
ELLA, STRANGER = {"id": "p-ella", "name": "Ella"}, {"id": "p-7", "name": ""}


def _jpeg(size, secret=b"GPS 51.5 by Sam's phone"):
    out, info = io.BytesIO(), Image.Exif()
    info[0x010E] = secret.decode()
    Image.effect_noise(size, 60).convert("RGB").save(out, "JPEG", exif=info, comment=secret)
    return out.getvalue()


class Service:
    """As much of it as is asked of it, by an access rule of its own: a key sees its own and what's shared."""

    def __init__(self, version=3):
        self.version, self.asked, self.assets, self.albums, self.smart = version, [], {}, {}, []
        self.slow, self.ignores_the_album = None, False
        self.can, self.refuse_smart, self.thumb, self.preview = ["all"], False, _jpeg((250, 188)), _jpeg((1920, 1440))
        app = web.Application()
        app.router.add_route("*", "/api/{path:.*}", self.answer)
        self.server = TestServer(app)

    def photo(self, its, album, day="2026-08-14", at="10:00", city="Sandy Bay", owner=SAM, people=(), words="", **more):
        self.assets[its] = {
            "id": its, "ownerId": owner, "type": "IMAGE", "originalFileName": f"{its}.jpg", "originalPath": "/x", "originalMimeType": "image/jpeg", "isArchived": False, "isTrashed": False, "isOffline": False, "visibility": "timeline",
            "localDateTime": f"{day}T{at}:00.000Z", "exifInfo": {"city": city, "state": None, "country": None, "description": words, "latitude": 51.5, "make": "A phone"}, "people": list(people), **more,
        }
        if album:
            self.albums[album]["has"].append(its)

    def album(self, its, *users, name=None, owner=SAM):
        self.albums[its] = {"name": name or its, "users": list(users), "owner": owner, "has": [], "role": "editor", "at": "2026-01-01T00:00:00Z"}

    def _album(self, its):
        kept = self.albums[its]
        users = [{"role": kept["role"], "user": {"id": each, "name": each[2:].title()}} for each in kept["users"]]
        out = {"id": its, "albumName": kept["name"], "assetCount": len(kept["has"]), "updatedAt": kept["at"], "shared": bool(users), "hasSharedLink": True, "albumThumbnailAssetId": None}
        owner = {"id": kept["owner"], "name": kept["owner"][2:].title()}
        return {**out, "albumUsers": [{"role": "owner", "user": owner}, *users]} if self.version > 2 else {**out, "ownerId": owner["id"], "owner": owner, "albumUsers": users}

    def _mine(self, kept):
        return SAM in (kept["owner"], *kept["users"])

    async def answer(self, request):
        path, how = request.match_info["path"], request.method
        sent = json.loads(said) if (said := await request.text()) else None
        assert request.headers["x-api-key"] == "a-key"
        self.asked.append((how, path, sent))
        if self.slow and path == "search/metadata":
            await self.slow.wait()
        match (how, *path.split("/")):
            case ("GET", "server", "version"):
                return web.json_response({"major": self.version, "minor": 1, "patch": 0, "prerelease": None})
            case ("GET", "api-keys", "me"):
                return web.json_response({"id": "k", "name": "x", "permissions": self.can}) if self.can else web.json_response({"message": "no"}, status=404)
            case ("GET", "users", "me"):
                return web.json_response({
                    "id": SAM, "name": "Sam", "email": "sam@example.com", "avatarColor": "blue", "profileChangedAt": "2026-01-01T00:00:00Z", "profileImagePath": "", "createdAt": "2026-01-01T00:00:00Z", "isAdmin": False, "oauthId": "",
                    "shouldChangePassword": False, "status": "active", "storageLabel": None, "deletedAt": None, "quotaSizeInBytes": None, "quotaUsageInBytes": None, "updatedAt": None,
                })
            case ("GET", "albums"):
                return web.json_response([self._album(its) for its, kept in self.albums.items() if self._mine(kept)])
            case ("GET", "albums", its) if its in self.albums:
                assert self._mine(self.albums[its])
                whole = [{**self.assets[each], "people": []} for each in self.albums[its]["has"]]
                return web.json_response({**self._album(its), **({"assets": whole} if self.version < 3 else {})})
            case ("POST", "albums"):
                its = str(uuid4())
                self.album(its, *(each["userId"] for each in sent["albumUsers"]), name=sent["albumName"])
                (self.albums[its]["role"],) = {each["role"] for each in sent["albumUsers"]}
                self.albums[its]["has"] = [each for each in sent["assetIds"] if self.assets[each]["ownerId"] == SAM]
                return web.json_response(self._album(its), status=201)
            case ("DELETE", "albums", its):
                del self.albums[its]
                return web.Response(status=204)
            case ("POST", "search", "metadata"):
                (album,) = sent["albumIds"]
                if self.ignores_the_album:
                    return web.json_response({"assets": {"items": [each for each in self.assets.values() if each["ownerId"] == SAM], "nextPage": None}, "albums": {}})
                assert self._mine(self.albums[album])
                found = [self.assets[each] for each in self.albums[album]["has"] if self.version > 2 or self.assets[each]["ownerId"] == SAM]
                first = (sent["page"] - 1) * 5  # small pages, whatever's asked for
                return web.json_response({"assets": {"items": found[first : first + 5], "nextPage": str(sent["page"] + 1) if len(found) > first + 5 else None}, "albums": {}})
            case ("POST", "search", "smart"):
                if self.refuse_smart:
                    return web.json_response({"message": "Smart search is not enabled"}, status=400)
                return web.json_response({"assets": {"items": [self.assets[each] for each in self.smart], "nextPage": None}})
            case ("GET", "assets", its, "thumbnail"):
                assert its in self.assets
                return web.Response(body=self.preview if request.query["size"] == "preview" else self.thumb, content_type="image/jpeg")
            case ("GET", "assets", its) if its not in self.assets or self.assets[its]["visibility"] == "locked":
                return web.json_response({"message": "Not found or no asset.read access"}, status=400)
            case ("GET", "assets", its):
                return web.json_response(self.assets[its])
            case ("PUT", "assets", its):
                assert self.assets[its]["ownerId"] == SAM and set(sent) == {"description"}
                self.assets[its]["exifInfo"]["description"] = sent["description"]
                return web.json_response(self.assets[its])
        return web.json_response({"message": "no"}, status=404)


@pytest.fixture(params=[3, 2])
async def shared(hass, linked, request, socket_enabled):  # noqa: F811
    """A phone that's ticked for photos, and a library with an album for Jo, one for Gran and one for nobody."""
    service = Service(request.param)
    await service.server.start_server()
    service.album("a-family", JO, name="Family")
    service.album("a-gran", GRAN, name="For Gran")
    service.album("a-mine", name="Mine")
    service.album("a-jos", SAM, name="From Jo", owner=JO)
    service.photo("beach", "a-family", people=[ELLA, STRANGER])
    service.photo("cake", "a-family", day="2025-08-14", city="Hilltown", words="Lemon cake")
    service.photo("dog", "a-jos", day="2024-03-01", city=None, owner=JO)
    service.photo("surprise", "a-gran", city="Moor End")
    service.photo("secret", "a-mine", city="Moor End")
    service.photo("nowhere", None)
    service.photo("shot", "a-family", originalFileName="Screenshot_1.png", originalMimeType="image/png")
    service.photo("archived", "a-family", isArchived=True, visibility="archive")
    service.photo("binned", "a-family", isTrashed=True)
    service.photo("locked", "a-family", visibility="locked")
    service.photo("film", "a-family", type="VIDEO")
    entry = MockConfigEntry(domain="immich", title="Our photos", data={"api_key": "a-key", "host": service.server.host, "port": service.server.port, "ssl": False, "verify_ssl": False}, unique_id=SAM)
    entry.add_to_hass(hass)
    with patch("homeassistant.components.immich.coordinator.ImmichDataUpdateCoordinator._async_update_data", return_value=None), patch("homeassistant.components.immich.PLATFORMS", []):
        assert await hass.config_entries.async_setup(entry.entry_id)
    it = await linked()
    it.library, it.service = entry, service

    async def pick(*users):
        hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "services": {"photos": [f"{entry.entry_id}/{each}" for each in users]}})
        await hass.async_block_till_done()

    it.pick = pick
    await pick(JO)
    it.sam = await it.phone(kinds=["photos"])
    it.times = 0

    async def do(name, /, **told):
        more = {key: told.pop(key) for key in ("undo", "once") if key in told}
        if name in ("photos.make_album", "photos.describe", "photos.dont_ask", "photos.rest") and "once" not in more:
            it.times += 1
            more["once"] = f"once-{it.times}"
        start = {"from": told.pop("start")} if "start" in told else {}
        with_ = {"with": {key.rstrip("_"): value for key, value in told.items()}} if told else {}
        return await it.sam.ask("do", {"id": name, "v": 1, **with_, **more, **start})

    it.do = do
    yield it
    await service.server.close()


def ids(said):
    return [each["id"] for each in said["show"][0]["items"]]


def opened(picture):
    raw = base64.urlsafe_b64decode(picture + "=" * (-len(picture) % 4))
    return raw, Image.open(io.BytesIO(raw))


def test_every_one_may_be_offered():
    assert all(may_be_offered(its) for its, _ in connector._ABILITIES)


async def test_the_owner_picks_whose_albums(hass, shared):
    assert await connector.Photos.found(hass) == {f"{shared.library.entry_id}/{GRAN}": "Our photos: albums shared with Gran", f"{shared.library.entry_id}/{JO}": "Our photos: albums shared with Jo"}
    form = await hass.config_entries.options.async_init(shared.entry.entry_id)
    (box,) = [each for each in form["data_schema"].schema if each == "services"]
    (photos,) = [each for each in form["data_schema"].schema[box].schema.schema if each == "photos"]
    assert photos.default() == [f"{shared.library.entry_id}/{JO}"]


async def test_the_list(hass, shared):
    said = await shared.sam.ask("abilities")
    assert [each["id"] for each in said["list"]] == [f"photos.{each}" for each in ("search", "this_day", "albums", "make_album", "ask", "describe", "dont_ask", "rest", "picture")]
    assert {each["id"]: [(need["id"], need["is"], need["must"]) for need in each["needs"]] for each in said["list"]} == {
        "photos.search": [("words", "words", False), ("from", "day", False), ("until", "day", False), ("place", "words", False)], "photos.this_day": [("day", "day", True)], "photos.albums": [], "photos.ask": [],
        "photos.make_album": [("group", "thing", True), ("name", "words", True)], "photos.describe": [("photo", "thing", True), ("words", "words", True)], "photos.dont_ask": [("photo", "thing", True)],
        "photos.rest": [("person", "thing", False), ("photo", "thing", False)], "photos.picture": [("photo", "thing", True)],
    }
    assert all((each["does"], each["undo"]) == (("change", True) if each["id"][7:] in ("make_album", "describe", "dont_ask", "rest") else ("read", False)) for each in said["list"])


async def test_a_key_that_may_only_look(hass, shared):
    shared.service.can = ["album.read", "asset.read", "asset.view"]
    await shared.pick(JO)
    await shared.pick(JO, GRAN)  # set up again
    assert [each["id"][7:] for each in (await shared.sam.ask("abilities"))["list"]] == ["search", "this_day", "dont_ask", "rest", "picture"]
    assert (await shared.do("photos.describe", photo="beach", words="x"))["result"]["why"] == "no_such_thing"


async def test_only_shared_photographs_are_seen(shared):
    assert ids(await shared.do("photos.search", from_="2000-01-01")) == ["dog", "cake", "beach"]  # oldest first
    for its in ("surprise", "secret", "nowhere", "shot", "archived", "binned", "locked", "film", "../albums/a-gran"):
        shared.service.asked.clear()
        assert (await shared.do("photos.picture", photo=its))["result"]["why"] == "no_such_thing"
        assert (await shared.do("photos.describe", photo=its, words="x"))["result"]["why"] == "no_such_thing"
        assert (await shared.do("photos.rest", photo=its))["result"]["why"] == "no_such_thing"
        assert not [each for each in shared.service.asked if each[1].startswith("assets/") or each[0] == "PUT"]
    await shared.pick(JO, GRAN)
    assert ids(await shared.do("photos.search", from_="2000-01-01")) == ["dog", "cake", "beach", "surprise"]


async def test_one_that_stops_being_shared_is_gone_at_once(shared):
    assert "beach" in ids(await shared.do("photos.search", from_="2000-01-01"))
    shared.service.albums["a-family"]["users"] = []
    assert ids(await shared.do("photos.search", from_="2000-01-01")) == ["dog"]
    assert (await shared.do("photos.picture", photo="beach"))["result"]["why"] == "no_such_thing"


async def test_a_big_library_is_ready_the_next_time(shared):
    shared.service.slow = asyncio.Event()
    with patch.object(abilities, "ANSWER_WITHIN", 0.3):
        assert (await shared.do("photos.search", words="Ella"))["result"]["why"] == "not_reached"
        read = len(shared.service.asked)
        assert (await shared.do("photos.search", words="Ella"))["result"]["why"] == "not_reached"
        assert [each[1] for each in shared.service.asked[read:]] == []  # it's still on the first reading, and hasn't begun another
    shared.service.slow.set()
    assert ids(await shared.do("photos.search", words="Ella")) == ["beach"]


async def test_one_that_is_archived_or_locked_since(shared):
    assert "beach" in ids(await shared.do("photos.search", from_="2000-01-01"))
    for since in ({"isArchived": True, "visibility": "archive"}, {"visibility": "locked"}, {"isTrashed": True}):
        was, shared.service.assets["beach"] = shared.service.assets["beach"], {**shared.service.assets["beach"], **since}
        assert ids(await shared.do("photos.search", from_="2000-01-01")) == ["dog", "cake"] and (await shared.do("photos.ask"))["show"] == []
        for name, more in (("picture", {}), ("describe", {"words": "x"})):
            assert (await shared.do(f"photos.{name}", photo="beach", **more))["result"]["why"] == "no_such_thing"
        shared.service.assets["beach"] = was


async def test_a_search_that_does_not_go_by_the_album(shared):
    """Then it answers with every photo there is. An older version might."""
    shared.service.ignores_the_album = True
    said = await shared.do("photos.search", from_="2000-01-01")
    assert ids(said) == ["dog", "cake", "beach"] if shared.service.version < 3 else said["result"]["why"] == "failed"


async def test_a_photo(shared):
    (item,) = (await shared.do("photos.search", words="Ella"))["show"][0]["items"]
    raw, picture = opened(item.pop("picture"))
    assert item == {"id": "beach", "title": "", "day": "2026-08-14", "place": "Sandy Bay", "type": "photo", "shared": True, "people": [ELLA, STRANGER]}
    assert max(picture.size) <= 240 and len(raw) <= 9000 and b"GPS" not in raw and b"Sam" not in raw and not picture.getexif() and "comment" not in picture.info
    larger = (await shared.do("photos.picture", photo="beach"))["show"][0]["item"]
    raw, picture = opened(larger["picture"])
    assert 240 < max(picture.size) <= 1600 and len(raw) <= 150_000 and b"GPS" not in raw and not picture.getexif()


async def test_searching(shared):
    shared.service.smart = ["secret", "surprise", "cake", "beach"]  # it can answer with ones that aren't shared
    assert ids(await shared.do("photos.search", words="a red boat")) == ["cake", "beach"]
    assert ids(await shared.do("photos.search", words="Ella on a boat")) == ["beach"]
    asked = [each[2] for each in shared.service.asked if each[1] == "search/smart"]
    assert asked[-1]["query"] == "boat"  # her name isn't in the picture
    assert ids(await shared.do("photos.search", words="lemon cake")) == ["cake"] and len([each for each in shared.service.asked if each[1] == "search/smart"]) == len(asked)
    assert ids(await shared.do("photos.search", place="hilltown", until="2025-12-31")) == ["cake"]
    assert ids(await shared.do("photos.search", place="hilltown", from_="2026-01-01")) == []
    assert (await shared.do("photos.search"))["result"]["why"] == "needs"
    assert (await shared.do("photos.search", from_="2026-01-02", until="2026-01-01"))["result"]["why"] == "needs"
    shared.service.refuse_smart = True
    assert ids(await shared.do("photos.search", words="a red boat")) == []


async def test_a_long_list_comes_in_pages(shared):
    for n in range(30):
        shared.service.photo(f"more{n:02}", "a-family", day="2023-05-01", at=f"{n % 24:02}:{n:02}", city="Hilltown")
    first = await shared.do("photos.search", place="hilltown")
    second = await shared.do("photos.search", place="hilltown", start=first["next"])
    assert len(ids(first)) == 20 and len(ids(second)) == 11 and "next" not in second and len({*ids(first), *ids(second)}) == 31
    assert all("picture" in each for each in first["show"][0]["items"]) and len(json.dumps(first)) < 250_000


async def test_this_day_in_other_years(shared):
    assert ids(await shared.do("photos.this_day", day="2026-08-14")) == ["cake"]
    assert ids(await shared.do("photos.this_day", day="2027-08-14")) == ["cake", "beach"]


def _week(service, owner=SAM):
    for n in range(20):
        service.photo(f"home{n}", "a-family", day=f"2026-04-{n + 1:02}", city="Hilltown")
    for n in range(12):
        service.photo(f"moor{n}", "a-family", day=f"2026-05-{3 + n // 4:02}", at=f"{9 + n % 4:02}:00", city="Moor End", owner=owner)


async def test_an_album(shared):
    _week(shared.service)
    (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
    assert opened(group.pop("picture")) and group | {"id": ""} == {"id": "", "title": "Moor End", "day": "2026-05-03", "until": "2026-05-05", "place": "Moor End", "count": 12, "type": "album", "shared": True}
    before = dict(shared.service.albums)
    assert (await shared.do("photos.make_album", group=group["id"], name="Moor End, 3 to 5 May", once="make"))["result"] == {"ok": True}
    (made,) = [each for its, each in shared.service.albums.items() if its not in before]
    assert made["name"] == "Moor End, 3 to 5 May" and made["users"] == [JO] and made["has"] == [f"moor{n}" for n in range(12)]
    assert (await shared.do("photos.albums"))["show"][0]["items"] == []  # it has one now
    assert (await shared.do("photos.make_album", group=group["id"], name="x"))["result"]["why"] == "no_such_thing"
    assert (await shared.do("photos.make_album", undo="make"))["result"] == {"ok": True}
    assert shared.service.albums == before and len(shared.service.assets) == 11 + 32


async def test_an_album_somebody_has_added_to_stays(shared):
    _week(shared.service)
    (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
    before = set(shared.service.albums)
    await shared.do("photos.make_album", group=group["id"], name="Moor End", once="make")
    (made,) = set(shared.service.albums) - before
    shared.service.albums[made]["has"].append("dog")
    assert (await shared.do("photos.make_album", undo="make"))["result"]["why"] == "too_late" and made in shared.service.albums


async def test_nor_does_one_with_somebody_elses_photo_in_place_of_another(shared):
    _week(shared.service)
    (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
    before = set(shared.service.albums)
    await shared.do("photos.make_album", group=group["id"], name="Moor End", once="make")
    (made,) = set(shared.service.albums) - before
    shared.service.albums[made]["has"] = [*shared.service.albums[made]["has"][1:], "dog"]
    assert (await shared.do("photos.make_album", undo="make"))["result"]["why"] == "too_late" and made in shared.service.albums


async def test_somebody_who_could_only_look_still_can_only_look(shared):
    _week(shared.service)
    for role in ("viewer", "editor"):
        shared.service.albums["a-family"]["role"] = role
        (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
        await shared.do("photos.make_album", group=group["id"], name="Moor End", once=role)
        assert [each[2] for each in shared.service.asked if each[:2] == ("POST", "albums")][-1]["albumUsers"] == [{"userId": JO, "role": role}]
        await shared.do("photos.make_album", undo=role)


async def test_no_album_for_a_phone_that_has_gone_since(hass, shared):
    _week(shared.service)
    (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
    before, shared.service.slow = set(shared.service.albums), asyncio.Event()
    shared.service.albums["a-family"]["at"] = "2026-03-03"  # so it has to be read again
    asking = asyncio.create_task(shared.do("photos.make_album", group=group["id"], name="Moor End"))
    await asyncio.sleep(0.3)
    (sub,) = [each for each in shared.entry.subentries.values() if each.unique_id == shared.sam.kept["phone"]]
    hass.config_entries.async_remove_subentry(shared.entry, sub.subentry_id)
    hass.loop.call_later(0.3, shared.service.slow.set)
    await asyncio.gather(asking, return_exceptions=True)
    await hass.async_block_till_done()
    assert set(shared.service.albums) == before


async def test_an_album_goes_to_nobody_new(shared):
    """Gran's picked too, and those photos were only ever shared with Jo."""
    await shared.pick(JO, GRAN)
    _week(shared.service)
    (group,) = (await shared.do("photos.albums"))["show"][0]["items"]
    before = set(shared.service.albums)
    await shared.do("photos.make_album", group=group["id"], name="Moor End")
    (made,) = set(shared.service.albums) - before
    assert shared.service.albums[made]["users"] == [JO]


async def test_somebody_elses_photos_are_not_put_in_one(shared):
    _week(shared.service, owner=JO)
    assert ids(await shared.do("photos.search", place="moor end")) and (await shared.do("photos.albums"))["show"][0]["items"] == []


async def test_questions(shared):
    said = await shared.do("photos.ask")
    (its,) = said["show"]  # one has a description, and one is Jo's, who's the only one that can describe it
    assert its["about"] == "what" and its["photo"]["id"] == "beach" and its["unknown"] == 1 and "child" not in its and opened(its["photo"]["picture"])
    shared.service.assets["beach"]["exifInfo"]["city"] = None
    shared.service.albums["a-family"]["at"] = "2026-02-02"
    assert (await shared.do("photos.ask"))["show"][0]["about"] == "where"
    for n in range(9):
        shared.service.photo(f"q{n}", "a-family")
    assert len((await shared.do("photos.ask"))["show"]) == 5


async def test_describing(shared):
    def now(its="beach"):
        return shared.service.assets[its]["exifInfo"]["description"]

    assert (await shared.do("photos.describe", photo="beach", words="Ella's first swim", once="1st"))["result"] == {"ok": True}
    assert now() == "Ella's first swim" and (await shared.do("photos.ask"))["show"] == []
    assert ids(await shared.do("photos.search", words="first swim")) == ["beach"]
    assert (await shared.do("photos.describe", undo="1st"))["result"] == {"ok": True} and now() == ""
    # What was there before comes back, and what somebody's written since isn't lost
    await shared.do("photos.describe", photo="cake", words="Not a cake", once="2nd")
    await shared.do("photos.describe", undo="2nd")
    assert now("cake") == "Lemon cake"
    await shared.do("photos.describe", photo="cake", words="Not a cake", once="3rd")
    shared.service.assets["cake"]["exifInfo"]["description"] = "Jo's words"
    assert (await shared.do("photos.describe", undo="3rd"))["result"]["why"] == "too_late" and now("cake") == "Jo's words"
    assert (await shared.do("photos.describe", photo="dog", words="x"))["result"]["why"] == "not_allowed"


async def test_leaving_them_alone(hass, shared, hass_storage):
    key = f"inglenook.photos_left_alone.{shared.entry.entry_id}"
    assert (await shared.do("photos.dont_ask", photo="beach", once="no"))["result"] == {"ok": True}
    assert (await shared.do("photos.ask"))["show"] == []
    assert hass_storage[key]["data"] == {"not_asked": {"beach": [shared.sam.kept["phone"]]}}  # ids, and nothing about it
    await shared.do("photos.dont_ask", undo="no")
    assert len((await shared.do("photos.ask"))["show"]) == 1
    # A person, out of everything but a search. It's remembered after a restart
    assert (await shared.do("photos.rest", person="p-ella", once="rest"))["result"] == {"ok": True}
    await hass.config_entries.async_reload(shared.entry.entry_id)
    await hass.async_block_till_done()
    assert ids(await shared.do("photos.this_day", day="2027-08-14")) == ["cake"] and (await shared.do("photos.ask"))["show"] == []
    assert ids(await shared.do("photos.search", words="Ella")) == ["beach"]
    assert (await shared.do("photos.rest", undo="rest"))["result"]["why"] == "too_late"  # what takes it back isn't kept over a restart
    await shared.do("photos.rest", photo="cake", once="cake")
    assert ids(await shared.do("photos.this_day", day="2027-08-14")) == []
    await shared.do("photos.rest", undo="cake")
    assert ids(await shared.do("photos.this_day", day="2027-08-14")) == ["cake"]
    for wrong in ({}, {"person": "p-ella", "photo": "cake"}):
        assert (await shared.do("photos.rest", **wrong))["result"]["why"] == "needs"
    assert (await shared.do("photos.rest", person="p-nobody"))["result"]["why"] == "no_such_thing"
    assert not [each for each in shared.service.asked if each[0] in ("PUT", "DELETE") or each[:2] == ("POST", "albums")]  # the library isn't touched
    await shared.pick()
    assert key not in hass_storage


async def test_one_phone_does_not_change_anothers_mind(shared):
    jo = await shared.phone("Jo", kinds=["photos"])
    await shared.do("photos.rest", photo="cake", once="sam")
    await jo.ask("do", {"id": "photos.rest", "v": 1, "with": {"photo": "cake"}, "once": "jo"})
    await shared.do("photos.rest", undo="sam")
    assert ids(await shared.do("photos.this_day", day="2026-08-14")) == []
    await jo.ask("do", {"id": "photos.rest", "v": 1, "undo": "jo", "once": "jo-2"})
    assert ids(await shared.do("photos.this_day", day="2026-08-14")) == ["cake"]


async def test_taking_the_integration_away_takes_what_was_kept(hass, shared, hass_storage):
    await shared.do("photos.dont_ask", photo="beach")
    assert f"inglenook.photos_left_alone.{shared.entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(shared.entry.entry_id)
    await hass.async_block_till_done()
    assert not [each for each in hass_storage if "photos_left_alone" in each]


async def test_a_library_that_is_away(hass, shared):
    await shared.service.server.close()
    assert (await shared.do("photos.search", words="Ella"))["result"]["why"] == "not_reached"
    await hass.config_entries.async_unload(shared.library.entry_id)
    assert (await shared.do("photos.search", words="Ella"))["result"]["why"] == "not_reached"
    form = await hass.config_entries.options.async_init(shared.entry.entry_id)  # and the settings still open, with who was picked
    (box,) = [each for each in form["data_schema"].schema if each == "services"]
    assert "photos" in form["data_schema"].schema[box].schema.schema


async def test_nothing_private_is_logged(shared, caplog):
    await shared.do("photos.search", words="Ella")
    await shared.do("photos.describe", photo="beach", words="Seaview")
    shared.service.assets["beach"]["ownerId"] = "gone"
    shared.service.assets.pop("beach")
    await shared.do("photos.picture", photo="beach")
    said = " ".join(f"{each.getMessage()} {each.exc_text or ''}" for each in caplog.records if each.name.startswith("custom_components"))
    assert not any(each in said for each in ("Ella", "Seaview", "Sandy Bay", "beach"))


def test_pictures_that_are_not():
    for data in (b"", b"not a picture", b"\xff\xd8\xff\xe0", b"x" * 12_000_001):
        assert connector.redrawn(data, 240, 9000) is None
    wide = io.BytesIO()
    Image.new("L", (9000, 5000)).save(wide, "PNG")
    assert connector.redrawn(wide.getvalue(), 240, 9000) is None
