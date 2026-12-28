"""Pinning a photo to the family's screen, through a real Home Assistant with its web
pages running. The photos are drawn here."""
from datetime import timedelta
from io import BytesIO

import aiohttp
import pytest
from homeassistant.util import dt as dt_util
from PIL import Image
from test_day import home  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import pins as pins_module
from custom_components.inglenook.const import DOMAIN

DAY = timedelta(days=1)


def _photo(kind="JPEG", size=(2400, 1200), where=True):
    out, exif = BytesIO(), Image.Exif()
    if where:
        exif[0x010E] = "12 Larkfield"  # what a phone might write inside
        exif.get_ifd(0x8825)[1] = "N"
    Image.new("RGB", size, "teal").save(out, kind, **({"exif": exif} if kind == "JPEG" else {}))
    return out.getvalue()


@pytest.fixture
def pinned(hass, screen, hass_client, tmp_path, monkeypatch):  # noqa: F811
    async def start(**more):
        monkeypatch.setattr(pins_module, "folder", lambda _hass: tmp_path / "pins")
        ask, *_ = await screen({**PICKED, "pins": True, **more})
        web = await hass_client()

        async def pin(raw=None, title="Winter fair", day=None):
            form = aiohttp.FormData()
            if raw is not False:
                form.add_field("photo", raw or _photo(), filename="a.jpg", content_type="image/jpeg")
            form.add_field("title", title)
            if day:
                form.add_field("day", day if isinstance(day, str) else day.isoformat())
            reply = await web.post("/api/inglenook/pins", data=form)
            return reply.status, (await reply.json()).get("message")

        return ask, pin, web, tmp_path / "pins"

    return start


async def _up(ask):
    return (await ask())["result"]["pins"]


async def test_a_flyer_goes_up_with_its_date(pinned, no_provider):
    ask, pin, web, _ = await pinned()
    today = dt_util.now().date()
    await pin(title="Pip's drawing")
    assert (await pin(day=today + 9 * DAY))[0] == 200
    assert (await pin(title="Slip due", day=today))[0] == 200
    up = await _up(ask)
    assert [p["title"] for p in up] == ["Slip due", "Winter fair", "Pip's drawing"]  # soonest first
    reply = await web.get(f"/api/inglenook/pins/{up[0]['id']}")
    assert reply.status == 200 and reply.headers["Cache-Control"] == "private, no-store"


async def test_it_is_shrunk_and_nothing_hidden_is_kept(pinned, no_provider):
    _, pin, _, folder = await pinned()
    raw = _photo()
    assert b"Larkfield" in raw
    await pin(raw)
    (kept,) = folder.iterdir()
    assert b"Larkfield" not in kept.read_bytes()
    with Image.open(kept) as photo:
        assert photo.size == (1800, 900) and not photo.getexif()


async def test_it_comes_down_the_day_after(hass, pinned, no_provider, freezer):
    ask, pin, _, folder = await pinned()
    today = dt_util.now().date()
    await pin(day=today + DAY)
    freezer.tick(DAY)
    assert len(await _up(ask)) == 1
    freezer.tick(DAY)
    assert await _up(ask) == [] and list(folder.iterdir()) == []


async def test_taking_one_down_deletes_it(pinned, no_provider):
    ask, pin, web, folder = await pinned()
    await pin()
    (up,) = await _up(ask)
    assert (await ask("/unpin", pin=up["id"]))["success"]
    assert await _up(ask) == [] and list(folder.iterdir()) == []
    assert (await web.get(f"/api/inglenook/pins/{up['id']}")).status == 404


@pytest.mark.parametrize(
    "what, says",
    [
        ({"raw": b"<svg onload=alert(1)>"}, "That doesn't look like a photo."),
        ({"raw": _photo("GIF", (40, 20))}, "That doesn't look like a photo."),
        ({"raw": False}, "Choose a photo first."),
        ({"title": "  "}, "Give it a few words, so everyone knows what it is."),
        ({"day": "2020-01-01"}, "That date has already gone."),
        ({"day": "next week"}, "That date doesn't look right."),
    ],
)
async def test_what_cannot_go_up(pinned, no_provider, what, says):
    ask, pin, _, folder = await pinned()
    assert await pin(**what) == (400, says)
    assert await _up(ask) == [] and not (folder.exists() and list(folder.iterdir()))


async def test_the_board_can_be_full(pinned, no_provider, monkeypatch):
    _, pin, _, _ = await pinned()
    monkeypatch.setattr(pins_module, "MOST_PINS", 1)
    await pin()
    assert (await pin())[1].startswith("The board is full")


async def test_only_someone_signed_in(pinned, no_provider, hass_client_no_auth):
    ask, pin, _, _ = await pinned()
    await pin()
    (up,) = await _up(ask)
    stranger = await hass_client_no_auth()
    assert (await stranger.get(f"/api/inglenook/pins/{up['id']}")).status == 401
    assert (await stranger.post("/api/inglenook/pins", data=b"")).status == 401


@pytest.mark.parametrize("path", ["../configuration.yaml", "..%2f..%2fsecrets.yaml", "nothing"])
async def test_only_what_is_pinned_can_be_fetched(pinned, no_provider, path):
    _, _, web, _ = await pinned()
    assert (await web.get(f"/api/inglenook/pins/{path}")).status in (400, 404)


async def test_an_id_that_is_not_pinned_never_becomes_a_path(hass, pinned, no_provider):
    _, _, _, folder = await pinned()
    folder.mkdir()
    (folder / "stray.jpg").write_bytes(b"x")
    pins = pins_module.Pins(hass, "test")
    assert await pins.photo("stray") is None and await pins.photo("../secrets") is None


async def test_off_until_it_is_switched_on(pinned, no_provider):
    ask, pin, _, _ = await pinned(pins=False)
    assert (await pin())[0] == 404 and await _up(ask) is None
    assert (await ask("/unpin", pin="x"))["error"]["code"] == "not_found"


async def test_they_are_there_after_a_restart_and_gone_when_inglenook_is(hass, pinned, no_provider):
    ask, pin, _, folder = await pinned()
    await pin()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert len(await _up(ask)) == 1
    await hass.config_entries.async_remove(entry.entry_id)
    assert not folder.exists()


async def test_other_screens_hear_at_once(hass, pinned, no_provider, hass_ws_client):
    _, pin, _, _ = await pinned()
    other = await hass_ws_client(hass)
    await other.send_json_auto_id({"type": "inglenook/board/listen"})
    assert (await other.receive_json())["success"]
    await other.receive_json()  # how everything is now
    await pin()
    assert (await other.receive_json(timeout=2))["event"] == {"changed": True}


def test_a_small_file_that_unpacks_to_something_huge_is_refused():
    from custom_components.inglenook import pins

    def picture(size, kind):
        out = BytesIO()
        Image.new("RGB", size, "white").save(out, kind)
        return out.getvalue()

    with pytest.raises(pins.CannotPin):
        pins.tidied(picture((7_000, 7_000), "PNG"))  # 49 million pixels in a few kilobytes
    with Image.open(BytesIO(pins.tidied(picture((8_000, 6_000), "JPEG")))) as kept:  # a phone's 48 megapixels
        assert max(kept.size) == 1_800
