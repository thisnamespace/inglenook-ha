"""The children's charts and the family's own stickers, from a linked adult's phone, through a real
Home Assistant. Everybody here is invented."""
import shutil
import struct
import zlib
from io import BytesIO
from types import MappingProxyType
from uuid import uuid4

import pytest
from homeassistant import config_entries
from homeassistant.util import dt as dt_util
from PIL import Image, ImageDraw
from pretend import linked, pretend  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import frame_picture, frames, own_stickers
from custom_components.inglenook.const import CHILD

BOAT = "own-3f2504e0-4f89-11d3-9a0c-0305e82c3301"


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture(autouse=True)
def _none_left_behind(hass):
    yield
    shutil.rmtree(own_stickers.folder(hass), ignore_errors=True)


def _png(size=(200, 160), colour=(200, 30, 30, 255), **how):
    picture = Image.new("RGBA", size)
    ImageDraw.Draw(picture).ellipse((size[0] // 8, size[1] // 8, size[0] * 7 // 8, size[1] * 7 // 8), fill=colour)
    out = BytesIO()
    picture.save(out, "PNG", **how)
    return out.getvalue()


def _sticker(raw=None, its=BOAT, **more):
    return {"do": "sticker", "id": its, "name": "Grandad's boat", "approved": True, "png": pretend.b64(_png() if raw is None else raw), **more}


async def change(phone, **body):
    """One tap, with a word of its own."""
    return await phone.ask("charts", {"once": str(uuid4()), **body})


async def why(asking):
    result = (await asking)["result"]
    assert result["ok"] is False
    return result["why"]


@pytest.fixture
def children(hass, linked):  # noqa: F811
    async def start(*names):
        it, made = await linked(), {}
        for name in names or ("Ella",):
            each = config_entries.ConfigSubentry(data=MappingProxyType({"name": name}), subentry_type=CHILD, title=name, unique_id=None)
            hass.config_entries.async_add_subentry(it.entry, each)
            made[name] = each.subentry_id
        sam = await it.phone(kinds=["charts"])
        return it, sam, made

    return start


async def test_a_chart_is_read_and_changed(children, no_provider):
    it, sam, made = await children()
    ella = made["Ella"]
    await change(sam, **{"do": "chores", "child": ella, "chores": ["Teeth", "Feed the cat"]})
    await change(sam, **{"do": "presents", "child": ella, "presents": [{"name": "Swimming", "goal": 3, "colour": "red"}]})
    await change(sam, **{"do": "often", "child": ella, "chore": "Teeth", "often": True})
    for sticker in ("rocket", "fox"):
        answer = await change(sam, **{"do": "give", "child": ella, "chore": "Teeth", "sticker": sticker})
    (chart,) = answer["children"]
    today = dt_util.now().weekday()
    teeth, cat = chart["chores"]
    assert (teeth["often"], teeth["many"][today], teeth["week"][today]) == (True, 2, "fox") and cat["week"] == [None] * 7
    assert chart["presents"] == [{"id": chart["presents"][0]["id"], "name": "Swimming", "goal": 3, "photo": False}] and chart["path"] == ["rocket", "fox"]
    answer = await change(sam, **{"do": "take_back", "child": ella, "chore": "Teeth"})
    assert answer["children"][0]["path"] == ["rocket"]
    assert "rocket" in str(answer["stickers"]) and answer["themes"] == ["space", "meadow", "sea"]
    assert (await sam.ask("charts"))["children"] == answer["children"]


async def test_a_lost_answer_does_not_give_two_stickers(children, no_provider):
    _, sam, made = await children()
    await change(sam, **{"do": "chores", "child": made["Ella"], "chores": ["Teeth"]})
    await change(sam, **{"do": "often", "child": made["Ella"], "chore": "Teeth", "often": True})
    for _ in range(3):
        answer = await change(sam, **{"do": "give", "child": made["Ella"], "chore": "Teeth", "sticker": "fox", "once": "one tap"})
    assert answer["result"] == {"ok": True, "again": True} and answer["children"][0]["path"] == ["fox"]


async def test_children_are_never_compared_and_a_missed_chore_is_never_mentioned(children, no_provider):
    _, sam, made = await children("Ella", "Pip")
    await change(sam, **{"do": "chores", "child": made["Ella"], "chores": ["Teeth"]})
    answer = await sam.ask("charts")
    assert [each["name"] for each in answer["children"]] == ["Ella", "Pip"]  # as they were set up
    assert not {"missed", "total", "best", "rank", "score", "streak"} & {key for each in answer["children"] for key in each} and "missed" not in str(answer["children"])


@pytest.mark.parametrize("body, no", [
    ({"do": "give", "child": "nobody"}, "no_such_child"), ({"do": "give"}, "no_such_child"), ({"do": "give", "child": ["x"]}, "no_such_child"), ({"do": "wipe", "child": "ELLA"}, "not_clear"), ({"do": ["give"], "child": "ELLA"}, "not_clear"),
    ({"do": "give", "child": "ELLA", "chore": "Teeth", "sticker": "../../secret"}, "failed"), ({"do": "give", "child": "ELLA", "chore": "Teeth", "sticker": BOAT}, "failed"), ({"do": "give", "child": "ELLA", "chore": "Teeth", "sticker": "fox", "day": "2999-01-01"}, "failed"),
    ({"do": "chores", "child": "ELLA", "chores": "Teeth"}, "not_clear"), ({"do": "chores", "child": "ELLA", "chores": [5]}, "not_clear"), ({"do": "chores", "child": "ELLA", "chores": []}, "failed"),
    ({"do": "presents", "child": "ELLA", "presents": [{"name": "x", "goal": 999}]}, "not_clear"), ({"do": "presents", "child": "ELLA", "presents": None}, "not_clear"), ({"do": "theme", "child": "ELLA", "theme": "gore"}, "failed"),
])
async def test_what_makes_no_sense(children, no_provider, body, no):
    _, sam, made = await children()
    await change(sam, **{"do": "chores", "child": made["Ella"], "chores": ["Teeth"]})
    if body.get("child") == "ELLA":
        body = {**body, "child": made["Ella"]}
    assert await why(change(sam, **body)) == no
    assert (await sam.ask("charts"))["children"][0]["path"] == []


# --- the family's own stickers ----------------------------------------------------------


async def test_a_sticker_is_sent_picked_and_shown_on_the_frame(hass, children, no_provider, hass_client):
    it, sam, made = await children()
    ella, home = made["Ella"], hass.data[frames.FRAMES]
    await change(sam, **{"do": "chores", "child": ella, "chores": ["Teeth"]})
    answer = await change(sam, **_sticker())
    assert answer["own"] == [{"id": BOAT, "name": "Grandad's boat"}]
    before = await home.picture(ella, "phone")
    await change(sam, **{"do": "give", "child": ella, "chore": "Teeth", "sticker": BOAT})
    assert await home.picture(ella, "phone") != before
    with_boat = frames.mark_of(home.child(ella))
    # A phone gets it back as it'll look, with its white edge, and so does somebody signed in
    raw = pretend.un64((await sam.ask("charts", {"do": "picture", "id": BOAT}))["picture"])
    drawn = Image.open(BytesIO(raw)).convert("RGBA")
    assert drawn.size == (236, 236) and drawn.getpixel((0, 0))[3] == 0 and drawn.getpixel((118, 118))[0] > 150
    edge = next(drawn.getpixel((x, 118)) for x in range(236) if drawn.getpixel((x, 118))[3] > 250)
    assert min(edge[:3]) > 190
    web = await hass_client()
    assert await (await web.get(f"/api/inglenook/stickers/own/{BOAT}")).read() == raw
    assert (await web.get("/api/inglenook/stickers/own/own-something-else")).status == 404
    # Taken away, it's a star, and the frame draws itself again
    await change(sam, **{"do": "forget_sticker", "id": BOAT})
    assert frames.mark_of(home.child(ella)) != with_boat and home.child(ella)["path"] == [BOAT] and home.child(ella)["liked"] == []
    assert not list(own_stickers.folder(hass).glob("*"))
    await home.picture(ella, "screen")


async def test_only_one_a_grown_up_has_looked_at(children, no_provider):
    _, sam, _ = await children()
    for approved in (False, None, "yes", 1):
        assert await why(change(sam, **_sticker(approved=approved))) == "not_approved"
    assert (await sam.ask("charts"))["own"] == []


def _bomb(wide, high):
    """A tiny file that says it's enormous."""
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(bytes(4_000_000), 9)) + part(b"IEND", b"")


def _wordy():
    """A small picture with a gigabyte of nothing in its notes."""
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    squeeze = zlib.compressobj(9)
    notes = b"".join(squeeze.compress(bytes(1_000_000)) for _ in range(150)) + squeeze.flush()
    raw = _png()
    return raw[:33] + part(b"zTXt", b"note\0\0" + notes) + raw[33:]


def _other(kind):
    out = BytesIO()
    Image.new("RGB", (50, 50), "red").save(out, kind)
    return out.getvalue()


@pytest.mark.parametrize("raw, no", [
    (b"", "not_a_picture"), (b"not a picture", "not_a_picture"), (b"<svg onload='alert(1)'/>", "not_a_picture"), (_other("JPEG"), "not_a_picture"), (_other("GIF"), "not_a_picture"), (_png()[:200], "not_a_picture"),
    (_bomb(60000, 60000), "not_a_picture"), (_bomb(9000, 9000), "too_big"), (_bomb(513, 10), "too_big"), (_png((600, 600)), "too_big"), (_png((8, 8)), "too_small"), (_png(colour=(0, 0, 0, 0)), "empty"), (_png() + bytes(182_000), "too_big"), (_wordy(), "not_a_picture"),
], ids=["nothing", "words", "svg", "jpeg", "gif", "cut short", "bomb", "smaller bomb", "too wide", "too large", "tiny", "clear", "padded", "wordy"])
async def test_what_is_not_a_sticker(hass, children, no_provider, raw, no):
    _, sam, _ = await children()
    assert await why(change(sam, **_sticker(raw))) == no
    assert (await sam.ask("charts"))["own"] == [] and not list(own_stickers.folder(hass).glob("*"))


@pytest.mark.parametrize("its", ["fox", "own-", "own-short", "own-../../../secrets", "own-AAAAAAAAAAAA", "own-aaaaaaaa/b", "own-" + "a" * 41, "", None, 5, ["own-aaaaaaaa"], "own-aaaaaaaa\n"])
async def test_a_name_that_leads_somewhere_else(children, no_provider, its):
    _, sam, _ = await children()
    for do in ("sticker", "forget_sticker", "picture"):
        assert await why(change(sam, **_sticker(its=its, do=do))) == "not_clear"


async def test_what_is_hidden_in_a_picture_is_lost(hass, children, no_provider):
    from PIL.PngImagePlugin import PngInfo

    _, sam, _ = await children()
    notes = PngInfo()
    notes.add_text("GPS", "12 Larkfield Road")
    await change(sam, **_sticker(_png(pnginfo=notes)))
    (kept,) = own_stickers.folder(hass).glob("*")
    assert b"Larkfield" not in kept.read_bytes() and kept.name == f"{BOAT}.webp"


async def test_sixty_and_no_more(hass, children, no_provider, monkeypatch):
    _, sam, _ = await children()
    monkeypatch.setattr(own_stickers, "MOST", 2)
    await change(sam, **_sticker(its="own-aaaaaaaa"))
    await change(sam, **_sticker(its="own-bbbbbbbb"))
    assert await why(change(sam, **_sticker(its="own-cccccccc"))) == "full"
    assert (await change(sam, **_sticker(its="own-aaaaaaaa", name="Changed")))["own"][0]["name"] == "Changed"


async def test_they_go_with_inglenook(hass, children, no_provider, hass_storage):
    it, sam, _ = await children()
    await change(sam, **_sticker())
    assert frame_picture.is_sticker(BOAT)
    await hass.config_entries.async_remove(it.entry.entry_id)
    await hass.async_block_till_done()
    assert not own_stickers.folder(hass).exists() and not [key for key in hass_storage if "own_stickers" in key] and not frame_picture.is_sticker(BOAT)


async def test_the_sheet_on_the_screen_lists_them(children, no_provider, hass, hass_ws_client):
    _, sam, _ = await children()
    await change(sam, **_sticker())
    socket = await hass_ws_client(hass)
    await socket.send_json_auto_id({"type": "inglenook/stickers"})
    assert (await socket.receive_json())["result"]["own"] == [{"id": BOAT, "name": "Grandad's boat"}]


@pytest.mark.parametrize("how", ["leave", "home", "home, with phones off"])
async def test_they_stay_until_the_last_adults_phone_has_gone(hass, children, no_provider, how):
    """So getting a new phone doesn't lose them."""
    it, sam, _ = await children()
    jo, pip = await it.phone("Jo"), await it.phone("Pip", adult=False)
    await change(sam, **_sticker())

    async def take_back(phone):
        if how == "leave":
            await phone.ask("leave")
        else:
            its = next(each for each in it.entry.subentries.values() if each.unique_id == phone.kept["phone"])
            hass.config_entries.async_remove_subentry(it.entry, its.subentry_id)
        await hass.async_block_till_done()

    if how.endswith("off"):
        hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "phone_link": {"on": False}})
        await hass.async_block_till_done()
    await take_back(sam)
    assert frame_picture.is_sticker(BOAT) and list(own_stickers.folder(hass).glob("*"))
    await take_back(jo)
    assert not frame_picture.is_sticker(BOAT) and not list(own_stickers.folder(hass).glob("*")) and pip.linked
