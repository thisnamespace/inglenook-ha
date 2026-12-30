"""Linking a phone, and everything somebody might try, through a real Home Assistant with its
web server running. Everybody here is invented."""
import asyncio
import gzip
import json
from collections import defaultdict, deque
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pretend import OverTheWeb, ago, linked, pretend, soon, why  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)
from yarl import URL

from custom_components.inglenook import home_link_door as door
from custom_components.inglenook import link_message as message
from custom_components.inglenook.const import CONF_CHILDREN, CONF_PHONES, DOMAIN, PHONE
from custom_components.inglenook.link_shared import LINK

MILK = {"parts": ["shopping"], "shopping": [{"id": "milk", "at": "2026-01-01T00:00:00Z", "text": "Oat milk"}]}
WORKS = ("things", "control", "ready", "secure", "automations")


@pytest.fixture
def expected_lingering_timers():
    return True


def _phones(it):
    return [each for each in it.entry.subentries.values() if each.subentry_type == PHONE]


async def _settings(hass, it, **change):
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, **change})
    await hass.async_block_till_done()


def _stored(hass_storage):
    return {key for key in hass_storage if "home_link" in key}


# --- linking ------------------------------------------------------------------------------


async def test_a_phone_is_linked_only_after_the_yes(hass, linked, no_provider):
    it = await linked()
    code, sam = await it.code(), OverTheWeb(it.web)
    said = pretend.read_code(code.text)
    assert set(said) == {"inglenook", "v", "name", "address", "seal", "sign", "code", "until"} and said["address"] == "http://192.168.1.10:8123"
    assert len(code.text) <= 1000 and len(pretend.un64(said["code"])) == 16
    assert await sam.link(code.text, "Sam's tablet") == {"name": said["name"], "voice": "Mary"}
    # Until then it's answered as usual, and shows nothing, hears nothing and works nothing
    assert (await sam.ask("fridge", MILK))["accepted"]["shopping"] == 1
    assert (await sam.ask("changes"))["changes"] == [] and await sam.ask("things") == {"on": False}
    for kind in WORKS[1:]:
        assert await why(sam.ask(kind)) == (403, "not_allowed")
    assert not _phones(it) and "Oat milk'" not in str((await it.board())["shopping"][1:])
    assert await code.answer("yes") == "linked"
    (its,) = _phones(it)
    assert its.title == "Sam: Sam's tablet" and its.unique_id == sam.kept["phone"] and not its.data["kinds"] and not its.data["things"]
    assert "phones.shopping" in str(await it.board()) or "Oat milk" in str(await it.board())
    assert (await sam.ask("fridge", MILK))["again"] == []


async def test_no_or_closing_the_window_or_waiting_deletes_it(hass, linked, no_provider, freezer):
    it = await linked()
    flows = hass.config_entries.subentries
    code, sam = await it.code(), OverTheWeb(it.web)
    await sam.link(code.text)
    assert await code.answer("no") == "not_linked"
    assert await why(sam.ask("fridge")) == (403, "not_linked")

    code = await it.code()
    await sam.link(code.text)
    flows.async_abort(code.flow)
    assert await why(sam.ask("fridge")) == (403, "not_linked")

    code = await it.code()
    await sam.link(code.text)
    freezer.tick(timedelta(minutes=5, seconds=1))
    assert await why(sam.ask("fridge")) == (403, "not_linked")
    assert (await flows.async_configure(code.flow, {}))["reason"] == "too_late"
    assert not _phones(it) and not hass.data[LINK]._phones


async def test_whoever_reads_the_code_first_gets_nothing_and_the_real_phone_says_so(hass, linked, no_provider):
    it = await linked()
    code, thief, sam = await it.code(), OverTheWeb(it.web), OverTheWeb(it.web)
    await thief.link(code.text, "Sam's phone")
    assert await why(sam.link(code.text, "Sam's phone")) == (403, "code_ended")
    assert await code.answer("no") == "not_linked"
    assert await why(thief.ask("things")) == (403, "not_linked") and not _phones(it)


async def test_two_phones_with_one_code_at_the_same_moment(hass, linked, no_provider):
    it = await linked()
    code, phones = await it.code(), [OverTheWeb(it.web) for _ in range(5)]
    found = await asyncio.gather(*(each.link(code.text) for each in phones), return_exceptions=True)
    assert sum(isinstance(each, dict) for each in found) == 1 and all(each.why == "code_ended" for each in found if not isinstance(each, dict))


async def test_the_same_phone_may_ask_again_if_the_answer_was_lost(hass, linked, no_provider, freezer):
    it = await linked()
    code, sam = await it.code(), OverTheWeb(it.web)
    await sam.link(code.text)
    assert (await sam.ask("link", sam.link_body("x")))["voice"]
    assert await why(sam.ask("link", sam.link_body("x"), n=1)) == (409, "counter")
    sam.kept["n"] = 5
    before = dict(sam.kept)
    sam.kept["sign"] = pretend.b64(b"x" * 32)  # the same phone, with other keys
    assert await why(sam.ask("link", sam.link_body("x"))) == (403, "code_ended")
    sam.kept = before
    assert await code.answer("yes") == "linked"
    # Until the code runs out it may still ask, and nobody else may
    assert await sam.ask("link", sam.link_body("x"))
    assert await why(OverTheWeb(it.web).link(code.text)) == (403, "code_ended")
    freezer.tick(timedelta(minutes=5, seconds=1))
    assert await why(sam.ask("link", sam.link_body("x"))) == (403, "code_ended")


@pytest.mark.parametrize("change", [{"code": pretend.b64(b"x" * 16)}, {"code": None}, {"code": 5}, {"seal": pretend.b64(bytes(32))}, {"seal": "x"}, {"seal": None}, {"sign": pretend.b64(b"y" * 32)}, {"sign": pretend.b64(bytes(32))}])
async def test_a_wrong_code_or_keys_that_arent(hass, linked, no_provider, change):
    it = await linked()
    code, sam = await it.code(), OverTheWeb(it.web)
    sam.begin(pretend.read_code(code.text))
    status, error = await why(sam.ask("link", {**sam.link_body("x"), **change}))
    assert (status, error) in ((403, "code_ended"), (400, "bad_message"))
    assert await sam.ask("link", sam.link_body("x"))  # and that didn't use it up


async def test_a_code_that_has_run_out_and_a_newer_one(hass, linked, no_provider, freezer):
    it = await linked()
    first, sam = await it.code(), OverTheWeb(it.web)
    second = await it.code()
    assert await why(sam.link(first.text)) == (403, "code_ended")
    freezer.tick(timedelta(minutes=5, seconds=1))
    assert await why(sam.link(second.text)) == (403, "code_ended")


async def test_a_wrong_clock_doesnt_use_up_the_code(hass, linked, no_provider):
    it = await linked()
    code, sam = await it.code(), OverTheWeb(it.web)
    sam.begin(pretend.read_code(code.text))
    raw = sam.write("link", sam.link_body("x"), t=ago(minutes=11))
    with pytest.raises(pretend.HomeSaidNo) as no:
        sam.read("link", *await sam.post("link", raw))
    assert (no.value.status, no.value.why) == (400, "clock")
    assert await sam.ask("link", sam.link_body("x"))


async def test_a_child_cant_be_linked_as_an_adult(hass, linked, no_provider):
    it = await linked(**{CONF_CHILDREN: {"younger_names": ["Pip"]}})
    flows = hass.config_entries.subentries
    form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "user"})
    form = await flows.async_configure(form["flow_id"], {"person": " pip ", "adult": True})
    assert form["errors"] == {"adult": "a_child"}
    assert (await flows.async_configure(form["flow_id"], {"person": "Pip", "adult": False}))["step_id"] == "scan"


async def test_no_more_than_twenty_and_off_until_its_switched_on(hass, linked, no_provider):
    it = await linked()
    await it.phone()
    kept = hass.data[LINK]
    kept._phones.update({f"x{n}": next(iter(kept._phones.values())) for n in range(19)})
    flows = hass.config_entries.subentries
    form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "user"})
    assert (await flows.async_configure(form["flow_id"], {"person": "Jo", "adult": True}))["reason"] == "too_many"
    await _settings(hass, it, **{CONF_PHONES: {"on": False}})
    assert (await flows.async_init((it.entry.entry_id, PHONE), context={"source": "user"}))["reason"] == "phones_off"


async def test_the_keys_are_nowhere_home_assistant_shows(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    about = str(it.entry.as_dict()) + str([dict(each.data) for each in _phones(it)])
    assert not any(sam.kept[key] in about for key in ("seal", "sign", "code")) and sam.kept["home"]["seal"] not in about
    assert "z98" not in repr(door.Offer("Sam", True, "z98", b"z98", 0))


# --- what must be refused -------------------------------------------------------------------


async def test_played_back_out_of_turn_and_after_a_restart(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    raw = sam.write("fridge", MILK, t=ago())
    sam.read("fridge", *await sam.post("fridge", raw))
    status, said = await sam.post("fridge", raw)
    assert status == 409 and json.loads(said) == {"error": "counter", "last": sam.kept["n"]}
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert (await sam.post("fridge", raw))[0] == 409
    raw = sam.write("fridge", MILK, t=ago())
    assert sorted(status for status, _ in await asyncio.gather(*(sam.post("fridge", raw) for _ in range(6)))) == [200, *[409] * 5]


async def test_the_counter_is_saved_before_its_acted_on(hass, linked, no_provider, hass_storage):
    it = await linked()
    sam = await it.phone()
    with patch.object(door.Link, "_act", side_effect=ValueError):
        assert await why(sam.ask("fridge", MILK)) == (400, "bad_message")
    kept = hass_storage[f"inglenook.{it.entry.entry_id}.home_link"]["data"]["phones"]
    assert kept[sam.kept["phone"]]["n"] == sam.kept["n"]


async def test_altered_moved_or_signed_by_somebody_else(hass, linked, no_provider):
    it = await linked()
    sam, jo = await it.phone(), await it.phone("Jo")
    raw = json.loads(sam.write("fridge", MILK, t=ago()))
    box = pretend.un64(raw["box"])
    for more in (
        {"n": raw["n"] + 1}, {"t": ago(seconds=5)}, {"phone": jo.kept["phone"]}, {"sig": pretend.b64(bytes(64))}, {"sig": "x"}, {"box": pretend.b64(box[:-1] + bytes([box[-1] ^ 1]))}, {"box": ""},
        {"sig": json.loads(jo.write("fridge", MILK, n=raw["n"], t=raw["t"]))["sig"]},
    ):
        status, said = await sam.post("fridge", json.dumps({**raw, **more}))
        assert (status, json.loads(said)) == (400, {"error": "bad_message"}), more
    status, said = await sam.post("changes", json.dumps(raw))
    assert (status, json.loads(said)["error"]) == (400, "bad_message")  # not the kind in the path
    status, said = await sam.post("changes", json.dumps({**raw, "kind": "changes"}))
    assert (status, json.loads(said)["error"]) == (400, "bad_message")
    assert (await sam.post("fridge", json.dumps(raw)))[0] == 200  # and none of that used up its number


async def test_one_phone_that_never_stops(hass, linked, no_provider, monkeypatch):
    it = await linked()
    sam, jo = await it.phone(), await it.phone("Jo")
    monkeypatch.setattr(door, "MOST_A_MINUTE", 5)
    hass.data[LINK]._lately = defaultdict(lambda: deque(maxlen=5))
    raw = json.loads(jo.write("changes", {}, t=ago()))
    for _ in range(9):  # somebody else's, that aren't really from Jo, don't count against her
        await sam.post("changes", json.dumps({**raw, "sig": pretend.b64(bytes(64))}))
    for _ in range(5):
        await sam.ask("changes")
    assert await why(sam.ask("changes")) == (429, "slow_down") and await jo.ask("changes")


async def test_the_clock_and_the_version(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    for minutes, fine in ((9, True), (-9, True), (11, False), (-11, False)):
        status, said = await sam.post("changes", sam.write("changes", {}, t=ago(minutes=minutes)))
        assert (status == 200) is fine and (fine or json.loads(said) == {"error": "clock"})
    raw = json.loads(sam.write("changes", {}))
    status, said = await sam.post("changes", json.dumps({**raw, "v": 2}))
    assert (status, json.loads(said)) == (426, {"error": "version"})


async def test_an_answer_is_homes_and_for_that_message(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    raw = sam.write("changes", {}, t=ago())
    status, came = await sam.post("changes", raw)
    seen = json.loads(came)
    sam.read("changes", status, came)
    for more in ({"n": seen["n"] + 1}, {"kind": "fridge"}, {"t": ago(minutes=1)}, {"sig": pretend.b64(bytes(64))}):
        with pytest.raises(pretend.NotFromHome):
            sam.read("changes", 200, json.dumps({**seen, **more}).encode())
    sam.kept["n"] += 1  # an answer to message 7, given to message 8
    with pytest.raises(pretend.NotFromHome):
        sam.read("changes", status, came)


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b"{", b"\xff\xfe", b'{"v":1}', b"[" * 5000, b'{"v":1,"kind":"fridge","phone":5}'])
async def test_nonsense(hass, linked, no_provider, body, caplog):
    it = await linked()
    await it.phone()
    for kind in message.KINDS:
        status = (await it.web.post(pretend.PATH + kind, data=body)).status
        assert status in (400, 403), kind
    assert "Traceback" not in caplog.text


async def test_nonsense_that_is_properly_signed(hass, linked, no_provider, caplog):
    it = await linked()
    sam = await it.phone()
    for body in ([], None, 5, "x", {"parts": 5}, {"parts": [[]], "events": {}}, {"since": "x"}, {"since": -1}, {"since": 1e400}, {"put": 5, "for": {}}, {"put": [[]], "for": [5, None]}, {"act": []}, {"do": "x"}):
        for kind in ("fridge", "changes", "steps", *WORKS):
            status, _ = await sam.post(kind, sam.write(kind, body, t=ago()))
            assert status in (200, 400, 403, 413), (kind, body)
    assert "Traceback" not in caplog.text and await sam.ask("changes")


async def test_too_big_and_a_stranger_before_any_work(hass, linked, no_provider):
    it = await linked()
    await it.phone()

    async def dribble():
        for _ in range(80):
            yield b"x" * 8192

    for kind, body in (("fridge", b"x" * (384 * 1024 + 1)), ("link", b"x" * (8 * 1024 + 1)), ("fridge", dribble())):
        reply = await it.web.post(pretend.PATH + kind, data=body)
        assert (reply.status, await reply.json()) == (413, {"error": "too_big"})
    lists = b'{"a":[' + b"[]," * 80_000 + b"[]]}"
    with patch.object(message, "read_json") as read:
        for kind in ("fridge", "link", "secure"):
            assert (await it.web.post(pretend.PATH + kind, data=lists)).status in (400, 403, 413)
    assert not read.called


async def test_each_answer_closes_the_door_behind_it(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    for body in (sam.write("changes", {}), b"{}"):
        assert (await it.web.post(pretend.PATH + "changes", data=body)).headers["Connection"].lower() == "close"
    assert (await it.web.post(pretend.PATH + "changes", data=b"{}", headers={"Content-Encoding": "deflate"})).status in (400, 415)


async def test_idle_connections_dont_shut_a_phone_out(hass, linked, no_provider, socket_enabled):
    it = await linked()
    sam, idle = await it.phone(), []
    for _ in range(40):
        _reader, writer = await asyncio.open_connection("127.0.0.1", it.web.server.port)
        writer.write(b"POST /api/inglenook/phone/link HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\n{")
        idle.append(writer)
    await asyncio.sleep(0.3)
    for _ in range(3):
        assert "last" in await sam.ask("changes")
    assert sum(map(len, hass.data[door.READING].values())) <= door.MOST_FROM_ONE
    for writer in idle:
        writer.close()


@pytest.mark.parametrize("address, fine", [
    ("192.168.1.9", True), ("10.0.0.4", True), ("100.64.0.1", True), ("100.127.255.254", True), ("::ffff:192.168.1.9", True), ("::ffff:100.100.1.1", True),
    ("100.128.0.1", False), ("100.63.255.255", False), ("203.0.113.9", False), ("::ffff:203.0.113.9", False), ("2001:db8::1", False), ("", False), (None, False),
])
async def test_from_outside_the_home(hass, linked, no_provider, address, fine):
    request = SimpleNamespace(headers={}, url=URL("http://home.local:8123/x"), transport=SimpleNamespace(get_extra_info=lambda _name: None if address is None else (address, 5)))
    assert door.from_home(hass, request) is fine


@pytest.mark.parametrize("header", ["X-Real-IP", "Forwarded", "Via", "CF-Connecting-IP", "x-forwarded-host", "X-Forwarded-For"])
async def test_anything_that_was_passed_on(hass, linked, no_provider, header):
    it = await linked()
    sam = await it.phone()
    raw = sam.write("changes", {}, t=ago())
    assert (await sam.post("changes", raw, headers={header: "192.168.1.9"}))[0] in (400, 403)
    assert (await sam.post("changes", raw))[0] == 200


async def test_by_its_name_on_the_internet_or_through_the_cloud(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    hass.config.external_url = "https://home.example.com"
    status, said = await sam.post("changes", sam.write("changes", {}), headers={"Host": "home.example.com"})
    assert (status, json.loads(said)) == (403, {"error": "outside"})
    with patch.object(door, "is_cloud_connection", return_value=True):
        assert await why(sam.ask("changes")) == (403, "outside")


async def test_a_link_opens_nothing_else(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    for key in (sam.kept["phone"], sam.kept["sign"], sam.kept["home"]["sign"]):
        for address in ("/api/states", "/api/config", "/api/inglenook/pins/x"):
            assert (await it.web.get(address, headers={"Authorization": f"Bearer {key}"})).status == 401
    for kind in message.KINDS:
        assert (await it.web.get(pretend.PATH + kind)).status == 405


# --- whose, and taking one back ----------------------------------------------------------------


async def test_a_childs_phone(hass, linked, no_provider):
    it = await linked()
    pip, sam = await it.phone("Pip", adult=False), await it.phone()
    assert (await pip.ask("fridge", {"parts": ["events"], "events": [{"id": "a", "title": "Chess club", "who": ["Pip"], **soon()}]}))["accepted"]["events"] == 1
    assert "Chess club" in str(await it.board()) and await pip.ask("things") == {"on": False}
    await sam.ask("fridge", MILK)
    await it.ask("/tick", list="phones.shopping", uid="milk", done=True)
    assert await pip.ask("changes", {"since": 3}) == {"changes": [], "last": 3, "more": False}
    for kind in WORKS[1:]:
        assert await why(pip.ask(kind)) == (403, "not_allowed")
    flows = hass.config_entries.subentries
    its = next(each for each in _phones(it) if each.unique_id == pip.kept["phone"])
    form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "reconfigure", "subentry_id": its.subentry_id})
    assert form["reason"] == "a_childs"


async def test_somebody_named_as_a_child_since(hass, linked, no_provider):
    it = await linked()
    ella = await it.phone("Ella", kinds=["light"], things=["lock.front"])
    link = hass.data[LINK]
    assert link._phone(ella.kept["phone"]).may.things
    await _settings(hass, it, **{CONF_CHILDREN: {"older_names": ["ella"]}})
    who = hass.data[LINK]._phone(ella.kept["phone"])
    assert who.child and not who.may.kinds and not who.may.things and await why(ella.ask("ready")) == (403, "not_allowed")


@pytest.mark.parametrize("how", ["home", "phone", "off, then home"])
async def test_taken_back(hass, linked, no_provider, hass_storage, how):
    it = await linked()
    sam, jo = await it.phone(), await it.phone("Jo")
    await sam.ask("fridge", MILK)
    assert "Oat milk" in str(hass.data[LINK]._shared)
    its = next(each for each in _phones(it) if each.unique_id == sam.kept["phone"])
    if how == "phone":
        assert await sam.ask("leave") == {"deleted": True}
    else:
        if how != "home":
            await _settings(hass, it, **{CONF_PHONES: {"on": False}})
            assert (await sam.post("changes", sam.write("changes", {})))[0] == 404
        hass.config_entries.async_remove_subentry(it.entry, its.subentry_id)
    await hass.async_block_till_done()
    if how == "off, then home":
        await _settings(hass, it, **{CONF_PHONES: {"on": True}})
    assert [each.unique_id for each in _phones(it)] == [jo.kept["phone"]]
    assert await why(sam.ask("fridge", MILK)) == (403, "not_linked") and await jo.ask("changes")
    assert "Oat milk" not in str([hass_storage[key]["data"] for key in _stored(hass_storage)]) and sam.kept["phone"] not in str(hass_storage)


async def test_switched_off_deletes_what_was_sent_and_asks_for_it_again(hass, linked, no_provider, hass_storage):
    it = await linked()
    sam = await it.phone()
    await sam.ask("fridge", MILK)
    await _settings(hass, it, **{CONF_PHONES: {"on": False}})
    assert _stored(hass_storage) == {f"inglenook.{it.entry.entry_id}.home_link"}
    await _settings(hass, it, **{CONF_PHONES: {"on": True}})
    assert (await sam.ask("fridge", {"parts": ["shopping", "events"]}))["again"] == ["shopping"]
    assert (await sam.ask("fridge", MILK))["again"] == []


async def test_removing_inglenook_removes_every_trace(hass, linked, no_provider, hass_storage):
    it = await linked()
    sam = await it.phone()
    await sam.ask("fridge", MILK)
    old, beside = hass.data[LINK], door._beside(hass, it.entry.entry_id)
    assert _stored(hass_storage) and beside.exists()
    await hass.config_entries.async_remove(it.entry.entry_id)
    await hass.async_block_till_done()
    await old._save_links()
    await old._save_shared()  # and one that was half done brings nothing back
    assert not _stored(hass_storage) and not beside.exists() and (await sam.post("changes", b"{}"))[0] == 404


@pytest.mark.parametrize("how", ["reload", "off", "removed"])
async def test_a_message_held_open_while_that_happens(hass, linked, no_provider, hass_storage, how):
    it = await linked()
    sam, gate = await it.phone(), asyncio.Event()
    raw = sam.write("fridge", MILK, t=ago())

    async def held():
        yield raw[:20]
        await gate.wait()
        yield raw[20:]

    waiting = asyncio.create_task(it.web.post(pretend.PATH + "fridge", data=held()))
    await asyncio.sleep(0.1)
    if how == "reload":
        await hass.config_entries.async_reload(it.entry.entry_id)
        await hass.async_block_till_done()
        assert (await sam.post("fridge", raw))[0] == 200  # the real one arrives
    elif how == "off":
        await _settings(hass, it, **{CONF_PHONES: {"on": False}})
    else:
        await hass.config_entries.async_remove(it.entry.entry_id)
        await hass.async_block_till_done()
    before = _stored(hass_storage)
    gate.set()
    assert (await waiting).status == (409 if how == "reload" else 404)
    await hass.async_block_till_done()
    assert _stored(hass_storage) == before


async def test_after_a_backup_is_put_back_nothing_can_be_controlled(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone(kinds=["light"], things=["lock.front"])
    beside = door._beside(hass, it.entry.entry_id)
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    issues = ir.async_get(hass)
    assert _phones(it)[0].data["things"] == {"lock.front": None} and not issues.async_get_issue(DOMAIN, door.RESTORED)  # a restart isn't one
    beside.unlink()
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert not _phones(it)[0].data["kinds"] and not _phones(it)[0].data["things"] and issues.async_get_issue(DOMAIN, door.RESTORED)
    assert await sam.ask("changes")  # it's still linked, and what it shows still works
    # Looking at what it may control is what puts it right
    flows = hass.config_entries.subentries
    form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "reconfigure", "subentry_id": _phones(it)[0].subentry_id})
    assert (await flows.async_configure(form["flow_id"], {"kinds": ["music", "light"]}))["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert _phones(it)[0].data["kinds"] == ["light", "music"] and not issues.async_get_issue(DOMAIN, door.RESTORED)


# --- passing on steps -----------------------------------------------------------------------------


async def test_steps_are_passed_on_and_never_kept(hass, linked, no_provider, hass_storage):
    it = await linked()
    sam, jo, pip = await it.phone(), await it.phone("Jo"), await it.phone("Pip", adult=False)
    its = {"v": 1, "mailbox": "5f0c1e6a9b2d47388c11d0aa42be7f93", "n": 1, "until": ago(hours=-8), "key": "k" * 43, "box": "c" * 40}
    assert await sam.ask("steps", {"put": [its], "for": []}) == {"put": [its["mailbox"]], "found": []}
    assert await jo.ask("steps", {"for": [its["mailbox"]]}) == {"put": [], "found": [its]}
    assert await pip.ask("steps", {"for": [its["mailbox"]]}) == {"put": [], "found": []}
    shown = str(await it.board()) + str(hass_storage) + str([each.as_dict() for each in hass.states.async_all()])
    assert its["mailbox"] not in shown and its["box"] not in shown
    assert await why(sam.ask("steps", {"put": [its] * 33})) == (413, "too_big")
    await sam.ask("leave")
    assert (await jo.ask("steps", {"for": [its["mailbox"]]}))["found"] == []


# --- the address in the code -------------------------------------------------------------------------


@pytest.mark.parametrize("url, found", [("http://192.168.1.10:8123", True), ("http://homeassistant.local:8123", True), ("http://100.64.0.10:8123", True), ("https://home.example.com", False), ("http://[fd00::1]:8123", False), ("http://box.ts.net:8123", False), ("http://homeassistant:8123", False)])
async def test_only_an_address_the_app_will_take(hass, linked, no_provider, url, found):
    await linked()
    hass.config.internal_url = url
    assert (url in await door.async_addresses(hass)) is found


async def test_a_private_address_goes_in_as_the_second(hass, linked, no_provider):
    it = await linked()
    with patch.object(door, "async_addresses", return_value=["http://192.168.1.10:8123", "http://100.64.0.10:8123"]), patch("custom_components.inglenook.link_flow.async_addresses", return_value=["http://192.168.1.10:8123", "http://100.64.0.10:8123"]):
        flows = hass.config_entries.subentries
        form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "user"})
        for picked, away in (("http://192.168.1.10:8123", "http://100.64.0.10:8123"), ("http://100.64.0.10:8123", None)):
            form = await flows.async_init((it.entry.entry_id, PHONE), context={"source": "user"})
            shown = await flows.async_configure(form["flow_id"], {"person": "Sam", "adult": True, "address": picked})
            said = pretend.read_code(shown["description_placeholders"]["code"])
            assert said["address"] == picked and said.get("away") == away


def test_the_times_are_the_contracts():
    assert dt_util.parse_datetime(ago()).utcoffset() == timedelta(0) and ago().endswith("Z")


async def test_only_the_storage_put_back_brings_nobody_back(hass, linked, no_provider, hass_storage):
    """A copy of .storage alone, from before a phone was taken back."""
    import copy

    it = await linked()
    sam = await it.phone(kinds=["light"])
    key = f"inglenook.{it.entry.entry_id}.home_link"
    before, its = copy.deepcopy(hass_storage[key]), _phones(it)[0]
    hass.config_entries.async_remove_subentry(it.entry, its.subentry_id)
    await hass.async_block_till_done()
    assert await why(sam.ask("things")) == (403, "not_linked")
    assert await hass.config_entries.async_unload(it.entry.entry_id)
    hass_storage[key] = before
    hass.config_entries.async_add_subentry(it.entry, its)
    await hass.config_entries.async_setup(it.entry.entry_id)
    await hass.async_block_till_done()
    assert await sam.ask("things") == {"on": False} and ir.async_get(hass).async_get_issue(DOMAIN, door.RESTORED)


async def test_the_power_going_between_the_mark_and_the_ticks(hass, linked, no_provider):
    """The ticks are kept with Home Assistant's own settings, which it saves a second later."""
    it = await linked()
    sam = await it.phone(kinds=["light"])
    ticks = _phones(it)[0].data
    door._beside(hass, it.entry.entry_id).unlink()
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    hass.config_entries.async_update_subentry(it.entry, _phones(it)[0], data=ticks)  # as if that had never been saved
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert await sam.ask("things") == {"on": False}


async def test_a_code_is_no_use_to_a_phone_taken_back_since(hass, linked, no_provider):
    it = await linked()
    code, sam = await it.code(), OverTheWeb(it.web)
    await sam.link(code.text)
    assert await code.answer("yes") == "linked"
    hass.config_entries.async_remove_subentry(it.entry, _phones(it)[0].subentry_id)
    await hass.async_block_till_done()
    assert await why(sam.ask("link", sam.link_body("x"))) == (403, "code_ended")


@pytest.mark.parametrize("then", ["left", "removed"])
async def test_if_the_rest_cant_be_set_up_no_phone_gets_in(hass, linked, no_provider, then):
    it = await linked()
    sam = await it.phone()
    with patch("custom_components.inglenook.aloud.async_ready", side_effect=RuntimeError):
        await hass.config_entries.async_reload(it.entry.entry_id)
        await hass.async_block_till_done()
    if then == "removed":
        await hass.config_entries.async_remove(it.entry.entry_id)
        await hass.async_block_till_done()
    assert (await sam.post("things", sam.write("things", {}, t=ago())))[0] == 404


async def test_a_yes_that_comes_too_late(hass, linked, no_provider, freezer):
    """The question was left on the screen, and answered after the phone had been let go."""
    it = await linked()
    flows, code, sam = hass.config_entries.subentries, await it.code(), OverTheWeb(it.web)
    await sam.link(code.text)
    assert (await flows.async_configure(code.flow, {}))["step_id"] == "asked"
    freezer.tick(timedelta(minutes=5, seconds=1))
    assert (await flows.async_configure(code.flow, {"next_step_id": "yes"}))["reason"] == "too_late"
    assert not _phones(it) and await why(sam.ask("changes")) == (403, "not_linked")


async def test_an_older_question_answered_after_a_newer_code(hass, linked, no_provider):
    it = await linked()
    flows, code, thief = hass.config_entries.subentries, await it.code(), OverTheWeb(it.web)
    await thief.link(code.text)
    assert (await flows.async_configure(code.flow, {}))["step_id"] == "asked"
    await it.code("Jo")
    assert (await flows.async_configure(code.flow, {"next_step_id": "yes"}))["reason"] == "too_late" and not _phones(it)


async def test_nothing_is_unpacked(hass, linked, no_provider):
    it = await linked()
    sam = await it.phone()
    raw = sam.write("changes", {}, t=ago())
    assert (await sam.post("changes", gzip.compress(raw), headers={"Content-Encoding": "gzip"}))[0] == 400
    assert (await sam.post("changes", raw))[0] == 200


async def test_a_host_that_cant_be_one(hass, linked, no_provider, caplog):
    it = await linked()
    sam = await it.phone()
    hass.config.external_url = "https://home.example.com"
    assert (await sam.post("changes", sam.write("changes", {}), headers={"Host": "x:99999999"}))[0] in (400, 403)
    assert "Traceback" not in caplog.text


async def test_letting_go_of_one_whose_time_is_up():
    async with asyncio.timeout(None) as mine:
        pass
    door._let_go(mine)


async def test_the_moment_phones_are_switched_off(hass, linked, no_provider):
    """Before anything has been told to stop."""
    it = await linked()
    sam, link = await it.phone(), hass.data[LINK]
    raw = sam.write("changes", {}, t=ago())
    object.__setattr__(it.entry, "options", {**it.entry.options, CONF_PHONES: {"on": False}})
    assert (await link.async_handle("changes", raw)).status == 429


@pytest.mark.parametrize("typed, first", [
    ("192.168.50.7:8123", "http://192.168.50.7:8123"), ("homeassistant.local:8123", "http://homeassistant.local:8123"),
    # Not ones the app would take, or that another phone could reach
    ("localhost:8123", None), ("127.0.0.1:8123", None), ("home.example.com", None), ("8.8.8.8:8123", None),
])
async def test_the_code_has_the_address_the_administrator_is_using(hass, linked, hass_client, typed, first):  # noqa: F811
    """In a container, home knows only the container's own address, and no phone can reach that."""
    it = await linked()
    hass.config.internal_url = None
    hass.config.api.local_ip = "172.19.0.3"
    where, asked = "/api/config/config_entries/subentries/flow", {"handler": [it.entry.entry_id, "phone"]}
    web = await hass_client()
    form = await (await web.post(where, json=asked, headers={"Host": typed})).json()
    offered = next((each for each in form["data_schema"] if each["name"] == "address"), None)
    inner = f"http://172.19.0.3:{hass.config.api.port}"
    assert (offered or {}).get("default") == first and (offered is None or inner in offered["selector"]["select"]["options"])
    made = await (await web.post(f"{where}/{form['flow_id']}", json={"person": "Sam", "adult": True, **({"address": first} if first else {})}, headers={"Host": typed})).json()
    assert json.loads(made["description_placeholders"]["code"])["address"] == (first or inner)


async def test_one_that_was_typed_in_settings_comes_first_and_a_passed_on_one_is_not_used(hass, linked, hass_client):  # noqa: F811
    it = await linked()  # its address in the settings is 192.168.1.10
    web, where = await hass_client(), "/api/config/config_entries/subentries/flow"

    async def offered(**headers):
        form = await (await web.post(where, json={"handler": [it.entry.entry_id, "phone"]}, headers=headers)).json()
        return next(([each["default"], *each["selector"]["select"]["options"]] for each in form["data_schema"] if each["name"] == "address"), [])

    said = await offered(Host="192.168.50.7:8123")
    assert said[0] == "http://192.168.1.10:8123" and "http://192.168.50.7:8123" in said
    assert "http://192.168.50.7:8123" not in await offered(Host="192.168.50.7:8123", Via="1.1 somewhere")
