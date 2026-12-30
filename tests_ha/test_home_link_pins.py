"""Pictures an adult pins to the family's screens from their phone, through a real Home Assistant.
Everybody and everything here is invented, and the pictures are drawn here."""
import asyncio
import base64
import json
import logging
import shutil
import tarfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path, PurePath
from unittest.mock import patch
from uuid import uuid4

import pytest
from homeassistant.const import MATCH_ALL
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util
from PIL import Image, JpegImagePlugin
from pretend import linked, pretend, why  # noqa: F401  (a fixture)
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_links import SOCKET, Wall, _make
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import board, link_extras, phone_pins, pin_rules
from custom_components.inglenook.const import CONF_PHONES, CONF_SCREEN
from custom_components.inglenook.link_seal import from_text

FAMILY = "family-screen"
DAY = timedelta(days=1)


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture(autouse=True)
def _none_left_behind(hass):
    yield
    for each in _folders(hass):
        shutil.rmtree(each, ignore_errors=True)


def _folders(hass):
    return list(Path(hass.config.cache_path("")).glob("inglenook_pins_*"))


def _files(hass):
    return [each for folder in _folders(hass) for each in folder.glob("*.jpg")]


def _jpeg(colour="teal", size=(400, 300), **how):
    out = BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG", **how)
    return out.getvalue()


def _today(more=0):
    return (dt_util.now().date() + timedelta(days=more)).isoformat()


def _put(raw=None, its=None, **more):
    body = {"once": str(uuid4()), "do": "put", "id": its or f"pin-{uuid4()}", "title": "Swimming gala", "until": _today(3), "screens": [FAMILY], "jpeg": pretend.b64(_jpeg() if raw is None else raw), **more}
    return {key: value for key, value in body.items() if value is not ...}


def _down(its):
    return {"once": str(uuid4()), "do": "take_down", "id": its}


async def _no(phone, body):
    result = (await phone.ask("pin", body))["result"]
    assert result["ok"] is False
    return result["why"]


async def _shown(it):
    return (await it.board()).get("from_phones", [])


def _colour(raw):
    with Image.open(BytesIO(raw)) as made:
        assert made.format == "JPEG"
        return tuple(round(each / 16) for each in made.convert("RGB").getpixel((made.width // 2, made.height // 2)))


@pytest.fixture
def pinning(hass, linked, hass_client, hass_ws_client):  # noqa: F811
    """A home with the family screen, a wall screen in each room named, and Sam's phone ticked."""

    async def start(*rooms, picked=PICKED, **options):
        it = await linked(picked=picked, **options)
        it.walls = {}
        for room in rooms:
            _, area, key, link = await _make(hass, hass_ws_client, room)

            async def wall(key=key):
                socket = await it.web.ws_connect(SOCKET)
                await socket.send_json({"key": key})
                assert (await socket.receive_json(timeout=3))["type"] == "ready"
                return Wall(socket)

            it.walls[area.id] = wall
            it.last_link = link
        it.signed_in = await hass_client()
        return it, await it.phone(kinds=["pin"])

    return start


# --- who may -------------------------------------------------------------------------


async def test_only_a_phone_that_was_ticked(hass, pinning, no_provider):
    it, sam = await pinning()
    plain, child = await it.phone("Jo"), await it.phone("Ella", adult=False, kinds=["pin"])
    assert (await sam.ask("things"))["also"] == ["pin"]
    for each in (plain, child):
        for body in ({}, _put(), _down(f"pin-{uuid4()}"), {"do": "picture", "id": f"pin-{uuid4()}"}):
            assert await why(each.ask("pin", body)) == (403, "not_allowed")
        assert "also" not in await each.ask("things")
    assert await _shown(it) == [] and _files(hass) == []


async def test_a_childs_phone_is_never_offered_it(hass, pinning, no_provider):
    it, _ = await pinning()
    await it.phone("Ella", adult=False, name="Ella's tablet")
    (sub,) = [each for each in it.entry.subentries.values() if each.data.get("person") == "Ella"]
    done = await hass.config_entries.subentries.async_init((it.entry.entry_id, "phone"), context={"source": "reconfigure", "subentry_id": sub.subentry_id})
    assert (done["type"], done["reason"]) == ("abort", "a_childs")


# --- putting one up ------------------------------------------------------------------


async def test_it_goes_up_and_every_ticked_phone_sees_it(hass, pinning, no_provider):
    it, sam = await pinning("Kitchen")
    jo = await it.phone("Jo", name="Jo's phone", kinds=["pin"])
    before = await sam.ask("pin")
    assert before == {"pins": [], "screens": [{"id": FAMILY, "name": "Family screen"}, {"id": "kitchen", "name": "Kitchen"}], "most": 12}
    body = _put()
    said = await sam.ask("pin", body)
    assert said["result"] == {"ok": True}
    assert said["pins"] == [{"id": body["id"], "title": "Swimming gala", "until": _today(3), "screens": [FAMILY], "from": "A pretend phone", "can_take_down": True}]
    assert (await jo.ask("pin"))["pins"] == said["pins"]
    (up,) = await _shown(it)
    assert {**up, "id": ""} == {"id": "", "title": "Swimming gala", "until": _today(3)}
    assert body["id"] not in str(up) and "phone" not in str(up)  # nor whose it was


async def test_a_title_and_a_day_can_be_left_out(pinning, no_provider):
    it, sam = await pinning()
    (one,) = (await sam.ask("pin", _put(title=..., until=..., screens=...)))["pins"]
    assert "title" not in one and "until" not in one and one["screens"] == [FAMILY]
    (up,) = await _shown(it)
    assert set(up) == {"id"}


async def test_only_the_screens_named(hass, pinning, no_provider, hass_client_no_auth):
    it, sam = await pinning("Kitchen", "Hall")
    kitchen, hall = await it.walls["kitchen"](), await it.walls["hall"]()
    await sam.ask("pin", _put(screens=["kitchen"]))
    assert await _shown(it) == []
    assert "from_phones" not in (await hall.ask("inglenook/board"))["result"]
    (up,) = (await kitchen.ask("inglenook/board"))["result"]["from_phones"]
    raw = base64.b64decode((await kitchen.ask("inglenook/board/photo", pin=up["id"]))["result"])
    assert _colour(raw) == _colour(_jpeg())
    # Knowing its name isn't enough on another screen, or for somebody signed in to the family's own
    assert (await hall.ask("inglenook/board/photo", pin=up["id"]))["result"] is None
    assert (await it.signed_in.get(f"/api/inglenook/pins/{up['id']}")).status == 404
    await sam.ask("pin", _put(raw=_jpeg("orange"), screens=[FAMILY]))
    (mine,) = await _shown(it)
    reply = await it.signed_in.get(f"/api/inglenook/pins/{mine['id']}")
    assert reply.status == 200 and reply.headers["Cache-Control"] == "private, no-store" and _colour(await reply.read()) == _colour(_jpeg("orange"))
    assert (await kitchen.ask("inglenook/board/photo", pin=mine["id"]))["result"] is None
    stranger = await hass_client_no_auth()
    assert (await stranger.get(f"/api/inglenook/pins/{mine['id']}")).status == 401


async def test_a_wall_cannot_say_it_is_another_room(pinning, no_provider):
    it, sam = await pinning("Kitchen", "Hall")
    await sam.ask("pin", _put(screens=["kitchen"]))
    (up,) = (await (await it.walls["kitchen"]()).ask("inglenook/board"))["result"]["from_phones"]
    hall = await it.walls["hall"]()
    for more in ({"room": "kitchen"}, {"screen": "kitchen"}):
        assert (await hall.ask("inglenook/board/photo", pin=up["id"], **more))["result"] is None
        said = await hall.ask("inglenook/board", **more)
        assert "from_phones" not in (said.get("result") or {})


@pytest.mark.parametrize("more, says", [
    ({"screens": ["attic"]}, "not_clear"), ({"screens": [FAMILY, "attic"]}, "not_allowed"), ({"until": "yesterday"}, "not_clear"), ({"title": "x" * 41}, "not_clear"),
    ({"id": "sticker"}, "not_clear"), ({"jpeg": ...}, "not_clear"), ({"jpeg": "a+b/"}, "not_clear"), ({"jpeg": ""}, "not_a_picture"), ({"once": ...}, "not_clear"), ({"do": "hang"}, "not_clear"), ({"do": 7}, "not_clear"),
])
async def test_what_cannot_go_up(hass, pinning, no_provider, more, says):
    it, sam = await pinning()
    assert await _no(sam, _put(**more)) == says
    assert (await sam.ask("pin"))["pins"] == [] and _files(hass) == []


async def test_a_day_that_has_gone(pinning, no_provider):
    _, sam = await pinning()
    assert await _no(sam, _put(until=_today(-1))) == "not_clear"
    assert await _no(sam, _put(until=_today(367))) == "not_clear"
    assert (await sam.ask("pin", _put(until=_today())))["result"] == {"ok": True}


async def test_twelve_at_once_whoever_pinned_them(hass, pinning, no_provider):
    it, sam = await pinning()
    jo = await it.phone("Jo", kinds=["pin"])
    bodies = [_put() for _ in range(12)]
    for number, body in enumerate(bodies):
        assert (await (sam, jo)[number % 2].ask("pin", body))["result"] == {"ok": True}
    with patch.object(phone_pins.PhonePins, "_drawn") as drawing:
        assert await _no(sam, _put()) == "full" and not drawing.called
    assert (await sam.ask("pin", _put(its=bodies[3]["id"], title="Replaced")))["result"] == {"ok": True}
    assert len(_files(hass)) == 12
    await sam.ask("pin", _down(bodies[0]["id"]))
    assert (await sam.ask("pin", _put()))["result"] == {"ok": True}


async def test_the_soonest_to_come_down_is_first(pinning, no_provider):
    it, sam = await pinning()
    for title, until in (("Always", ...), ("Later", _today(9)), ("Soon", _today(1))):
        said = await sam.ask("pin", _put(title=title, until=until))
    assert [each["title"] for each in said["pins"]] == [each["title"] for each in await _shown(it)] == ["Soon", "Later", "Always"]


# --- the picture itself --------------------------------------------------------------


async def test_it_is_drawn_again_and_the_one_sent_is_not_kept(hass, pinning, no_provider):
    it, sam = await pinning()
    exif = Image.Exif()
    exif[0x010E] = "12 Larkfield"
    raw = _jpeg(exif=exif, comment=b"Larkfield", icc_profile=b"Larkfield" * 20) + b"Larkfield, after the end"
    body = _put(raw=raw)
    await sam.ask("pin", body)
    (kept,) = _files(hass)
    assert b"Larkfield" in raw and b"Larkfield" not in kept.read_bytes()
    with Image.open(kept) as made:
        assert made.size == (400, 300) and not made.getexif() and "icc_profile" not in made.info and "comment" not in made.info
    again = await sam.ask("pin", {"do": "picture", "id": body["id"]})
    assert set(again) == {"picture"} and from_text(again["picture"]) == kept.read_bytes()
    assert await sam.ask("pin", {"do": "picture", "id": f"pin-{uuid4()}"}) == {}
    assert await sam.ask("pin", {"do": "picture"}) == {}


async def test_a_refused_picture_changes_nothing(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    await sam.ask("pin", body)
    (before,), shown = _files(hass), await _shown(it)
    was = before.read_bytes()
    png = BytesIO()
    Image.new("RGB", (40, 40)).save(png, "PNG")
    for raw, says in ((b"no", "not_a_picture"), (png.getvalue(), "not_a_picture"), (_jpeg()[:-200], "not_a_picture"), (_jpeg(size=(1601, 20)), "too_big"), (b"\xff\xd8" + b"\0" * 180_000, "too_big")):
        assert await _no(sam, _put(its=body["id"], raw=raw, title="Never")) == says
    assert _files(hass) == [before] and before.read_bytes() == was and await _shown(it) == shown


def test_one_that_claims_to_be_enormous_is_never_unpacked():
    raw = bytearray(_jpeg(size=(16, 16)))
    at = raw.index(b"\xff\xc0") + 5
    raw[at : at + 4] = b"\xff\xdc\xff\xdc"  # 65,500 dots each way
    small = bytearray(raw)
    small[at : at + 4] = b"\x06\x41\x00\x10"  # and one that's only a little over
    for each in (raw, small):
        with patch.object(JpegImagePlugin.JpegImageFile, "load") as unpacking, pytest.raises(pin_rules.CannotPin) as found:
            pin_rules.draw(bytes(each))
        assert found.value.why == "too_big" and not unpacking.called


def test_one_that_would_take_an_hour_to_draw_is_not_drawn():
    """A small file can ask for the same dots to be gone over thousands of times."""
    raw = _jpeg(size=(1600, 1600), progressive=True)
    scan = b"\xff\xda\x00\x08\x01\x01\x00\x01\x3f\x00\x00"
    with patch.object(JpegImagePlugin.JpegImageFile, "load") as unpacking, pytest.raises(pin_rules.CannotPin) as found:
        pin_rules.draw(raw[:-2] + scan * 5000 + raw[-2:])
    assert found.value.why == "not_a_picture" and not unpacking.called


def test_one_that_is_too_long_is_not_even_looked_at():
    with patch.object(Image, "open") as looking, pytest.raises(pin_rules.CannotPin) as found:
        pin_rules.draw(_jpeg() + b"\0" * 180_000)
    assert found.value.why == "too_big" and not looking.called


def test_what_is_drawn_always_fits_in_an_answer():
    from random import Random

    noise = Image.frombytes("RGB", (1600, 1600), Random(1).randbytes(1600 * 1600 * 3))
    with patch.object(pin_rules, "MOST_BYTES", 10**8):  # as sent, it's far over
        out = BytesIO()
        noise.save(out, "JPEG", quality=60)
        raw = out.getvalue()
        with patch.object(pin_rules, "MOST_KEPT", 180_000):
            assert len(pin_rules.draw(raw)) <= 180_000


@pytest.mark.parametrize("mode, how", [("L", {}), ("CMYK", {}), ("RGB", {"progressive": True})])
def test_every_ordinary_jpeg(mode, how):
    out = BytesIO()
    Image.new(mode, (1600, 900)).save(out, "JPEG", **how)
    with Image.open(BytesIO(pin_rules.draw(out.getvalue()))) as made:
        assert (made.mode, made.size) == ("RGB", (1600, 900))


@pytest.fixture
def began(request, freezer):
    """The clock, set before anybody signs in. A sign-in from another year is no good."""
    freezer.move_to(request.param)
    return freezer


@pytest.mark.parametrize("began", ["2026-12-30T18:30:00Z"], indirect=True)
async def test_the_picture_in_the_message_both_sides_agreed_on(began, hass, pinning, no_provider):
    kept = json.loads((Path(__file__).parents[1] / "tests/home_link_vectors.json").read_text())
    (its,) = [json.loads(each["plain"]) for each in kept["vectors"] if each["envelope"]["kind"] == "pin"]
    it, sam = await pinning("Kitchen")
    said = await sam.ask("pin", its)
    assert said["result"] == {"ok": True} and (said["pins"][0]["until"], said["pins"][0]["screens"]) == (its["until"], its["screens"])
    with Image.open(_files(hass)[0]) as made:
        assert made.size == (16, 12)


# --- another in its place, and once -----------------------------------------------------


async def test_another_takes_its_place(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    await sam.ask("pin", body)
    (first,) = await _shown(it)
    said = await sam.ask("pin", _put(its=body["id"], raw=_jpeg("orange"), title="Moved to Sunday"))
    (second,), (file,) = await _shown(it), _files(hass)
    assert [each["title"] for each in said["pins"]] == ["Moved to Sunday"] == [second["title"]]
    assert second["id"] != first["id"]  # or a screen would show the one it has already
    assert _colour(file.read_bytes()) == _colour(_jpeg("orange"))
    assert (await it.signed_in.get(f"/api/inglenook/pins/{first['id']}")).status == 404


async def test_the_old_one_stays_up_until_the_new_one_is_ready(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    await sam.ask("pin", body)
    before, going, go = await _shown(it), asyncio.Event(), asyncio.Event()
    real = phone_pins.PhonePins._drawn

    async def slowly(self, raw):
        going.set()
        await go.wait()
        return await real(self, raw)

    with patch.object(phone_pins.PhonePins, "_drawn", slowly):
        asking = asyncio.create_task(sam.ask("pin", _put(its=body["id"], title="New")))
        await going.wait()
        assert await _shown(it) == before and len(_files(hass)) == 1
        go.set()
        await asking
    assert [each["title"] for each in await _shown(it)] == ["New"]


async def test_a_disk_that_is_full_leaves_the_old_one(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    await sam.ask("pin", body)
    before, files = await _shown(it), _files(hass)
    with patch.object(phone_pins, "_write", side_effect=OSError(28, "No space")):
        assert await _no(sam, _put(its=body["id"], title="New")) == "failed"
    assert await _shown(it) == before and _files(hass) == files
    # Taking one down has to work all the same
    other = _put(title="Stays")
    await sam.ask("pin", other)
    with patch.object(phone_pins, "_write", side_effect=OSError(28, "No space")):
        assert (await sam.ask("pin", _down(body["id"])))["result"] == {"ok": True}
    assert [each["title"] for each in await _shown(it)] == ["Stays"] and len(_files(hass)) == 1


async def test_a_board_drawn_at_that_very_moment_leaves_it_out(hass, pinning, no_provider, freezer):
    it, sam = await pinning("Kitchen")
    await sam.ask("pin", _put(until=_today(1), screens=[FAMILY, "kitchen"]))
    (up,), wall = await _shown(it), await it.walls["kitchen"]()
    pins = hass.data[phone_pins.PHONE_PINS]
    pins._waiting()  # home's own timer hasn't gone off yet
    pins._waiting = None
    freezer.tick(DAY * 2)
    assert await _shown(it) == []
    assert (await wall.ask("inglenook/board/photo", pin=up["id"]))["result"] is None


async def test_once_is_once_though_the_answer_was_lost(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    assert (await sam.ask("pin", body))["result"] == {"ok": True}
    (first,) = await _shown(it)
    assert (await sam.ask("pin", body))["result"] == {"ok": True, "again": True}
    assert await _shown(it) == [first]
    # Somebody took it down meanwhile. Asking again with the old word mustn't put it back
    await sam.ask("pin", _down(body["id"]))
    said = await sam.ask("pin", body)
    assert said["result"] == {"ok": True, "again": True} and said["pins"] == []
    assert (await sam.ask("pin", _down(body["id"])))["result"] == {"ok": True}  # it's gone already


async def test_twice_at_the_same_moment(hass, pinning, no_provider):
    it, sam = await pinning()
    body, going, go = _put(), asyncio.Event(), asyncio.Event()

    async def slowly(self, raw):
        going.set()
        await go.wait()
        return _jpeg()

    with patch.object(phone_pins.PhonePins, "_drawn", slowly):
        one = asyncio.create_task(sam.ask("pin", body))
        await going.wait()
        assert await _no(sam, body) == "doing"
        go.set()
        await asyncio.gather(one, return_exceptions=True)  # the pretend phone has stopped listening for the first answer
    assert (await sam.ask("pin", body))["result"] == {"ok": True, "again": True}
    assert len(await _shown(it)) == 1


# --- coming down -------------------------------------------------------------------------


async def test_any_ticked_phone_can_take_one_down(hass, pinning, no_provider):
    it, sam = await pinning()
    jo = await it.phone("Jo", kinds=["pin"])
    body = _put()
    await sam.ask("pin", body)
    said = await jo.ask("pin", _down(body["id"]))
    assert said["result"] == {"ok": True} and said["pins"] == []
    assert await _shown(it) == [] and _files(hass) == []


async def test_nobody_in_the_room_can(hass, pinning, no_provider):
    it, sam = await pinning("Kitchen", picked={**PICKED, "pins": True})
    await sam.ask("pin", _put(screens=[FAMILY, "kitchen"]))
    (up,), wall = await _shown(it), await it.walls["kitchen"]()
    await it.ask("/unpin", pin=up["id"])
    await wall.ask("inglenook/board/unpin", pin=up["id"])
    assert await _shown(it) == [up] and len(_files(hass)) == 1


async def _midnight(hass, freezer, at):
    freezer.move_to(at)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


@pytest.mark.parametrize("began, zone, until, still, gone", [
    ("2027-01-01T12:00:00Z", "Europe/London", "2027-01-14", "2027-01-14T23:59:58Z", "2027-01-15T00:00:01Z"),
    ("2027-03-01T12:00:00Z", "Europe/London", "2027-03-28", "2027-03-28T22:59:58Z", "2027-03-28T23:00:01Z"),  # the clocks went forward that day
    ("2027-10-01T12:00:00Z", "Europe/London", "2027-10-31", "2027-10-31T23:59:58Z", "2027-11-01T00:00:01Z"),  # and back
    ("2027-09-01T12:00:00Z", "America/Santiago", "2027-09-04", "2027-09-05T03:59:58Z", "2027-09-05T04:00:01Z"),  # there's no midnight that night at all
], indirect=["began"])
async def test_it_comes_down_at_midnight_by_the_homes_clock(began, hass, pinning, no_provider, zone, until, still, gone):
    await hass.config.async_set_time_zone(zone)
    it, sam = await pinning()
    await sam.ask("pin", _put(until=until))
    await sam.ask("pin", _put(until=..., title="Stays"))
    await _midnight(hass, began, still)
    assert len(_files(hass)) == 2 and len(await _shown(it)) == 2
    await _midnight(hass, began, gone)
    assert len(_files(hass)) == 1  # the picture itself, with nobody looking
    assert [each["title"] for each in await _shown(it)] == ["Stays"]


@pytest.mark.parametrize("began", ["2027-01-05T12:00:00Z"], indirect=True)
async def test_the_next_one_comes_down_too(began, hass, pinning, no_provider):
    it, sam = await pinning()
    for until in ("2027-01-06", "2027-01-05"):
        await sam.ask("pin", _put(until=until))
    midnight = dt_util.start_of_local_day(dt_util.now().date() + DAY)
    await _midnight(hass, began, midnight + timedelta(seconds=1))
    assert len(_files(hass)) == 1
    await _midnight(hass, began, midnight + DAY + timedelta(seconds=1))
    assert _files(hass) == []


async def test_a_restart_that_ran_past_the_day(hass, pinning, no_provider, freezer):
    it, sam = await pinning()
    await sam.ask("pin", _put(until=_today(1)))
    await sam.ask("pin", _put(until=_today(9), title="Later"))
    assert await hass.config_entries.async_unload(it.entry.entry_id)
    assert len(_files(hass)) == 2
    freezer.tick(DAY * 3)
    assert await hass.config_entries.async_setup(it.entry.entry_id)
    await hass.async_block_till_done()
    assert len(_files(hass)) == 1
    assert [each["title"] for each in (await sam.ask("pin"))["pins"]] == ["Later"]


async def test_what_was_left_by_a_power_cut_is_tidied(hass, pinning, no_provider):
    it, sam = await pinning()
    body = _put()
    await sam.ask("pin", body)
    (file,) = _files(hass)
    assert await hass.config_entries.async_unload(it.entry.entry_id)
    (file.parent / "0123.jpg").write_bytes(b"half")
    (file.parent / "list.new").write_text("{")
    assert await hass.config_entries.async_setup(it.entry.entry_id)
    assert _files(hass) == [file] and not (file.parent / "list.new").exists()
    # With no list there's no knowing when any should come down
    assert await hass.config_entries.async_unload(it.entry.entry_id)
    (file.parent / "list.json").write_text("{")
    assert await hass.config_entries.async_setup(it.entry.entry_id)
    assert _files(hass) == [] and (await sam.ask("pin"))["pins"] == []


async def test_its_phone_leaves(hass, pinning, no_provider):
    it, sam = await pinning()
    jo = await it.phone("Jo", kinds=["pin"])
    await sam.ask("pin", _put())
    await jo.ask("pin", _put(title="Jo's"))
    await sam.ask("leave")
    assert [each["title"] for each in (await jo.ask("pin"))["pins"]] == ["Jo's"] and len(_files(hass)) == 1
    (sub,) = it.entry.subentries.values()
    hass.config_entries.async_remove_subentry(it.entry, sub.subentry_id)
    await hass.async_block_till_done()
    assert _files(hass) == [] and await _shown(it) == []


async def test_a_phone_taken_back_while_its_picture_was_being_drawn(hass, pinning, no_provider):
    it, sam = await pinning()
    going, go = asyncio.Event(), asyncio.Event()

    async def slowly(self, raw):
        going.set()
        await go.wait()
        return _jpeg()

    with patch.object(phone_pins.PhonePins, "_drawn", slowly):
        asking = asyncio.create_task(sam.ask("pin", _put()))
        await going.wait()
        (sub,) = it.entry.subentries.values()
        hass.config_entries.async_remove_subentry(it.entry, sub.subentry_id)
        await asyncio.sleep(0.1)
        go.set()
        await asyncio.gather(asking, return_exceptions=True)
    await hass.async_block_till_done()
    assert _files(hass) == [] and await _shown(it) == []


async def test_unticked_it_stays_until_its_day(hass, pinning, no_provider):
    it, sam = await pinning()
    jo = await it.phone("Jo", kinds=["pin"])
    body = _put()
    await sam.ask("pin", body)
    (sub,) = [each for each in it.entry.subentries.values() if each.data["person"] == "Sam"]
    hass.config_entries.async_update_subentry(it.entry, sub, data={**sub.data, "kinds": []})
    await hass.async_block_till_done()
    assert await why(sam.ask("pin")) == (403, "not_allowed")
    assert len(await _shown(it)) == 1 and len((await jo.ask("pin"))["pins"]) == 1
    assert (await jo.ask("pin", _down(body["id"])))["result"] == {"ok": True}


async def test_phones_switched_off(hass, pinning, no_provider):
    it, sam = await pinning()
    await sam.ask("pin", _put())
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {"on": False}})
    await hass.async_block_till_done()
    assert _folders(hass) == [] and await _shown(it) == []


async def test_inglenook_removed(hass, pinning, no_provider, hass_storage):
    it, sam = await pinning()
    await sam.ask("pin", _put())
    assert "gala" not in str(hass_storage)  # which goes in a backup
    await hass.config_entries.async_remove(it.entry.entry_id)
    await hass.async_block_till_done()
    assert _folders(hass) == [] and phone_pins.PHONE_PINS not in hass.data


async def test_a_screen_that_goes_takes_what_was_only_on_it(hass, pinning, no_provider, hass_ws_client):
    it, sam = await pinning("Hall", "Kitchen")
    await sam.ask("pin", _put(screens=["kitchen"], title="Kitchen only"))
    await sam.ask("pin", _put(screens=["kitchen", "hall"], title="Both"))
    owner = await hass_ws_client(hass)
    await owner.send_json_auto_id({"type": "inglenook/board/links", "do": "remove", "link": it.last_link})
    assert (await owner.receive_json())["success"]
    await hass.async_block_till_done()
    said = await sam.ask("pin")
    assert [(each["title"], each["screens"]) for each in said["pins"]] == [("Both", ["hall"])] and len(_files(hass)) == 1
    ar.async_get(hass).async_delete("hall")
    await hass.async_block_till_done()
    assert _files(hass) == [] and [each["id"] for each in (await sam.ask("pin"))["screens"]] == [FAMILY]


async def test_with_the_family_screen_off_there_is_nowhere(hass, pinning, no_provider):
    it, sam = await pinning()
    await sam.ask("pin", _put())
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_SCREEN: {**PICKED, "on": False}})
    await hass.async_block_till_done()
    assert await sam.ask("pin") == {"pins": [], "screens": [], "most": 12} and _files(hass) == []
    assert await _no(sam, _put()) == await _no(sam, _put(screens=...)) == "not_clear"


async def test_two_screens_in_one_room_are_one(hass, pinning, no_provider):
    """A wall screen's link is known by its room, and by nothing else that has a name."""
    it, sam = await pinning("Kitchen", "Kitchen")
    assert [each["id"] for each in (await sam.ask("pin"))["screens"]] == [FAMILY, "kitchen"]


async def test_nothing_is_written_once_it_is_closed(hass, pinning, no_provider):
    it, sam = await pinning()
    await sam.ask("pin", _put())
    pins, before = hass.data[phone_pins.PHONE_PINS], sorted(_folders(hass)[0].iterdir())
    was = [each.read_bytes() for each in before]
    going, go = asyncio.Event(), asyncio.Event()

    async def slowly(self, raw):
        going.set()
        await go.wait()
        return _jpeg("orange")

    with patch.object(phone_pins.PhonePins, "_drawn", slowly):
        late = asyncio.create_task(pins.change(_put(), sam.kept["phone"]))
        await going.wait()
        assert await hass.config_entries.async_unload(it.entry.entry_id)
        go.set()
        assert await late == link_extras.FAILED
    await pins.tidy()
    await pins.only({})
    assert await pins.take_down(pins.labels()) is False
    assert sorted(_folders(hass)[0].iterdir()) == before and [each.read_bytes() for each in before] == was


# --- in Home Assistant's settings ---------------------------------------------------------


async def test_an_administrator_can_take_any_down(hass, pinning, no_provider, hass_storage):
    it, sam = await pinning()
    flows = hass.config_entries.options
    form = await flows.async_init(it.entry.entry_id)
    assert "take_down" not in str(form["data_schema"].schema[CONF_PHONES].schema.schema)
    bodies = [_put(), _put(title=..., until=...)]
    for body in bodies:
        await sam.ask("pin", body)
    form = await flows.async_init(it.entry.entry_id)
    (box,) = [box for key, box in form["data_schema"].schema[CONF_PHONES].schema.schema.items() if key == "take_down"]
    last = dt_util.now().date() + 3 * DAY
    assert [each["label"] for each in box.config["options"]] == [f"Swimming gala, until {last.day} {last:%B}, from A pretend phone", "A picture with no title, until it's taken down, from A pretend phone"]
    done = await flows.async_configure(form["flow_id"], {**it.entry.options, CONF_PHONES: {"on": True, "take_down": [bodies[0]["id"]]}})
    assert done["type"] == "create_entry", done
    await hass.async_block_till_done()
    assert [each["id"] for each in (await sam.ask("pin"))["pins"]] == [bodies[1]["id"]] and len(_files(hass)) == 1
    assert "take_down" not in str(it.entry.options) and "gala" not in str(it.entry.options) + str(hass_storage)


# --- where it must never get to --------------------------------------------------------------


async def test_it_reaches_no_entity_event_log_or_picture_for_a_tv(hass, pinning, no_provider, caplog):
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.DEBUG, "custom_components.inglenook")
    it, sam = await pinning("Kitchen", picked={**PICKED, "pins": True, "picture": True})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=40))
    await hass.async_block_till_done()
    heard, states = [], {each.entity_id: each.as_dict_json for each in hass.states.async_all()}
    stop = hass.bus.async_listen(MATCH_ALL, lambda event: heard.append(str(event.as_dict())))
    entity = hass.data["image"].get_entity("image.inglenook_week")
    drawn = await entity.async_image()
    assert drawn
    body = _put(screens=[FAMILY, "kitchen"])
    await sam.ask("pin", body)
    assert len(await _shown(it)) == 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=80))
    await hass.async_block_till_done()
    assert {each.entity_id: each.as_dict_json for each in hass.states.async_all()} == states  # not even that something changed
    assert await entity.async_image() == drawn
    assert "from_phones" not in await board.async_board(hass, it.entry)
    await sam.ask("pin", _down(body["id"]))
    await hass.async_block_till_done()
    stop()
    ours = " ".join(heard) + " ".join(each.getMessage() for each in caplog.records)
    assert "gala" not in ours.casefold() and body["id"] not in ours and "from_phones" not in ours


async def test_it_is_never_said_or_sent_to_an_ai(hass, pinning, provider):
    """Everything somebody might ask that's near it, with every general question allowed."""
    from homeassistant.components import conversation

    it, sam = await pinning("Kitchen", picked={**PICKED, "pins": True}, controls=["questions", "day", "lists", "web_search", "follow_ups"], asking="dont_ask")
    await sam.ask("pin", _put(title="Zebra gala", screens=[FAMILY, "kitchen"]))
    answers = []
    for asked in ("what's on the fridge", "what's pinned", "show me what's pinned", "what's on today", "good morning", "what pictures are on the family screen", "when is the zebra race on television", "how many pictures are pinned up", "read out the family screen"):
        found = await conversation.async_converse(hass, asked, None, Context(), agent_id=hass.states.async_entity_ids("conversation")[-1])
        answers.append(str(found.response.as_dict()))
    assert len(provider.requests) >= 2 and "zebra race" in str(provider.requests)  # so there was something to look through
    said = " ".join(answers) + str(provider.requests)
    assert "gala" not in said.casefold() and "from_phones" not in said


async def test_a_guest_never_sees_it(hass, pinning, no_provider):
    """The guests' page has its own list of what's on it, and no way to the board."""
    it, sam = await pinning()
    await sam.ask("pin", _put())
    folder = Path(board.__file__).parent
    for each in [*folder.glob("guest*.py"), *folder.glob("frame*.py"), *folder.glob("*picture.py"), *(folder / name for name in ("conversation.py", "brain.py", "family.py", "day.py", "image.py", "sensor.py", "sending.py", "aloud.py", "showing.py", "link_shared.py"))]:
        assert "phone_pins" not in each.read_text("utf-8") and "from_phones" not in each.read_text("utf-8"), each.name


async def test_the_folder_is_left_out_of_a_backup(hass, pinning, no_provider, tmp_path):
    """With the filter Home Assistant's own backups use, and the library that makes them."""
    import securetar
    from homeassistant.components.backup.const import EXCLUDE_FROM_BACKUP

    it, sam = await pinning()
    await sam.ask("pin", _put())
    (folder,) = _folders(hass)
    config = tmp_path / "config"
    shutil.copytree(folder, config / folder.relative_to(hass.config.config_dir))
    (config / "configuration.yaml").write_text("")
    with tarfile.open(tmp_path / "a.tar", "w") as made:
        securetar.atomic_contents_add(made, config, lambda path: any(PurePath(path).full_match(f"data/{each}") for each in EXCLUDE_FROM_BACKUP), arcname="data")
    with tarfile.open(tmp_path / "a.tar") as made:
        names = made.getnames()
    assert "data/configuration.yaml" in names and "inglenook" not in str(names)


async def test_the_board_is_as_it_was_with_none_up(pinning, no_provider):
    it, sam = await pinning()
    before = await it.board()
    body = _put()
    await sam.ask("pin", body)
    assert (await it.board()).keys() - before.keys() == {"from_phones"}
    await sam.ask("pin", _down(body["id"]))
    assert await it.board() == before


async def test_the_screens_hear_at_once(pinning, no_provider):
    it, sam = await pinning("Kitchen")
    wall = await it.walls["kitchen"]()
    await wall.ask("inglenook/board/listen")
    await sam.ask("pin", _put(screens=["kitchen"]))
    assert (await wall.hears())["event"] == {"changed": True}


async def test_nothing_goes_up_for_a_phone_that_is_unticked_meanwhile(hass, pinning, no_provider):
    it, sam = await pinning()
    drawing, go = asyncio.Event(), asyncio.Event()

    async def slowly(_self, _raw):
        drawing.set()
        await go.wait()
        return _jpeg()

    with patch.object(phone_pins.PhonePins, "_drawn", slowly):
        asking = asyncio.create_task(sam.ask("pin", _put()))
        await drawing.wait()
        (sub,) = it.entry.subentries.values()
        with patch.object(hass.config_entries, "async_reload", return_value=True):  # the moment before the reload gets there
            hass.config_entries.async_update_subentry(it.entry, sub, data={**sub.data, "kinds": []})
            await asyncio.sleep(0.05)
            go.set()
            await asyncio.gather(asking, return_exceptions=True)
    assert await _shown(it) == [] and _files(hass) == []
