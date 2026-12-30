"""Company logos for a linked phone, through a real Home Assistant and a real web server with a
certificate. Every company is invented, and so is where they are."""
import asyncio
import logging
import ssl
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from homeassistant.util import dt as dt_util
from PIL import Image
from pretend import linked, pretend, why  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import logo_fetch, logo_rules, logos
from custom_components.inglenook.const import CONF_PHONES
from custom_components.inglenook.link_seal import from_text
from custom_components.inglenook.link_shared import LINK


@pytest.fixture
def expected_lingering_timers():
    return True


def _picture(colour="#c03020", side=180):
    made = Image.new("RGB", (side, side), "white")
    made.paste(colour, (20, 20, side // 2, side // 2))
    out = BytesIO()
    made.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
async def websites(tmp_path, socket_enabled):
    """What's on the internet, all on one machine. Names say where each site is."""
    its = SimpleNamespace(asked=[], pages={}, where={}, looked_up=[], closing=asyncio.Event())
    key, now = ec.generate_private_key(ec.SECP256R1()), dt_util.utcnow()
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "invented")])
    names = x509.SubjectAlternativeName([x509.DNSName(each) for each in ("acorn.example", "*.acorn.example", "harbour.example", "*.harbour.example", "inside.example", "sneaky.example", "elsewhere.example", "slow.example", "plain.example")])
    made = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - timedelta(1)).not_valid_after(now + timedelta(400))
        .add_extension(names, False).add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256())
    )
    (tmp_path / "a.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    serving = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    serving.load_cert_chain(tmp_path / "a.pem")

    async def answer(request):
        its.asked.append((f"{request.host}{request.path}", dict(request.headers)))
        said = its.pages.get(f"{request.host}{request.path}")
        if said == "wait":
            await its.closing.wait()
            return web.Response(status=503)
        if said == "endless":
            reply = web.StreamResponse(headers={"Content-Type": "text/html"})
            await reply.prepare(request)
            while not its.closing.is_set():
                await reply.write(b"x" * 65536)
            return reply
        if said is None:
            return web.Response(status=404)
        if isinstance(said, str) and said.startswith(("http", "//")):
            return web.Response(status=302, headers={"Location": said})
        body, kind, more = said if isinstance(said, tuple) else (said, "text/html" if isinstance(said, str) else "image/png", {})
        return web.Response(body=body.encode() if isinstance(body, str) else body, content_type=kind, headers={"Set-Cookie": "who=you", **more})

    app = web.Application()
    app.router.add_get("/{any:.*}", answer)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=serving)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]

    async def look_up(host, _port, **_):
        its.looked_up.append(host)
        return [(2, 1, 6, "", (address, port)) for address in its.where.get(host, ["127.0.0.1"])]

    really = logo_rules.is_public
    trusting = ssl.create_default_context(cafile=str(tmp_path / "a.pem"))
    with (
        patch.object(asyncio.get_running_loop(), "getaddrinfo", look_up),
        patch.object(logo_rules, "is_public", lambda address: address == "127.0.0.1" or really(address)),  # this one machine is the internet
        patch.object(logo_fetch, "client_context", lambda: trusting),
        patch.multiple(logos, SETTLE=0, BETWEEN=0),
    ):
        yield its
    its.closing.set()
    await runner.cleanup()


ACORN, HARBOUR = _picture(), _picture("#2050a0")
LIST = [{"id": "acorn", "site": "acorn.example"}, {"id": "nowhere", "site": "elsewhere.example"}, {"id": "harbour", "site": "www.harbour.example"}]


def _two(websites):
    websites.pages |= {"acorn.example/": '<link rel="apple-touch-icon" href="/a.png">', "acorn.example/a.png": ACORN, "harbour.example/favicon.ico": HARBOUR}


async def _all_tried(hass):
    working = hass.data[LINK].extras._logos._working
    await asyncio.wait_for(asyncio.shield(working), 20)


def _drawn(said):
    out = {}
    for each in said["logos"]:
        with Image.open(BytesIO(from_text(each["png"]))) as made:
            assert made.format == "PNG" and max(made.size) <= 128
            out[each["id"]] = made.convert("RGB").getpixel((30, 30))
    return out


async def test_the_whole_set_is_fetched_once_and_collected(hass, linked, websites, no_provider):  # noqa: F811
    _two(websites)
    it = await linked()
    sam, jo = await it.phone(kinds=["logos"]), await it.phone("Jo", kinds=["logos"])
    assert (await sam.ask("things"))["also"] == ["logos"]
    assert await sam.ask("logos", {"list": LIST}) == {"ready": 0, "of": 3}
    await _all_tried(hass)
    said = await sam.ask("logos", {"from": 0})
    assert (said["ready"], said["of"]) == (2, 3) and "next" not in said
    assert _drawn(said) == {"acorn": (192, 48, 32), "harbour": (32, 80, 160)}
    # Another phone's asking gets the same ones, and nobody's website is asked again
    before = len(websites.asked)
    assert await jo.ask("logos", {"list": LIST}) == {"ready": 2, "of": 3}
    await sam.ask("logos", {"list": LIST})
    assert len(websites.asked) == before
    # What the companies were told
    for _, said_to in websites.asked:
        assert not {"Cookie", "Referer", "Authorization"} & set(said_to) and "nglenook" not in str(said_to) and "HomeAssistant" not in str(said_to)


async def test_they_are_kept_through_a_restart_and_left_out_of_a_backup(hass, linked, websites):  # noqa: F811
    _two(websites)
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    await sam.ask("logos", {"list": LIST})
    await _all_tried(hass)
    before = len(websites.asked)
    assert await hass.config_entries.async_reload(it.entry.entry_id)
    assert (await sam.ask("logos", {"from": 0}))["ready"] == 2 and len(websites.asked) == before
    folder = logos._folder(hass, it.entry.entry_id)
    assert folder.parent.name == ".cache" and len(list(folder.glob("*.png"))) == 2


async def test_a_page_at_a_time(hass, linked, websites):  # noqa: F811
    _two(websites)
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    await sam.ask("logos", {"list": LIST})
    await _all_tried(hass)
    with patch.object(logos, "MOST_PAGE", 700):
        first = await sam.ask("logos", {"from": 0})
        assert [each["id"] for each in first["logos"]] == ["acorn"] and first["next"] == 2
        second = await sam.ask("logos", {"from": first["next"]})
    assert [each["id"] for each in second["logos"]] == ["harbour"] and "next" not in second
    assert (await sam.ask("logos", {"from": 999}))["logos"] == []


async def test_only_a_phone_that_was_ticked(hass, linked, websites):  # noqa: F811
    _two(websites)
    it = await linked()
    plain, child = await it.phone(), await it.phone("Ella", adult=False, kinds=["logos"])
    for each in (plain, child):
        for body in ({"list": LIST}, {"from": 0}, {"find": ["acorn.example"]}):
            assert await why(each.ask("logos", body)) == (403, "not_allowed")
    assert websites.looked_up == []


async def test_one_that_is_not_on_the_list_is_got_and_forgotten(hass, linked, websites, caplog):  # noqa: F811
    _two(websites)
    caplog.set_level(logging.DEBUG)
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    said = await sam.ask("logos", {"find": ["www.harbour.example", "elsewhere.example", "nas.local", "192.168.1.1", 7]})
    assert _drawn(said) == {"www.harbour.example": (32, 80, 160)} and set(said) == {"logos"}
    await hass.async_block_till_done()
    folder = logos._folder(hass, it.entry.entry_id)
    assert not folder.exists()
    ours = [each for each in caplog.records if each.name.startswith(("custom_components", "homeassistant", "aiohttp"))]
    assert "harbour" not in " ".join(each.getMessage() for each in ours) and "elsewhere" not in " ".join(each.getMessage() for each in ours)
    assert "harbour" not in str(vars(hass.data[LINK].extras._logos))
    # And again is fetched again, since nothing remembers it
    before = len(websites.asked)
    await sam.ask("logos", {"find": ["harbour.example"]})
    assert len(websites.asked) > before


@pytest.mark.parametrize("address", ["192.168.1.1", "127.0.0.2", "169.254.169.254", "100.64.0.10", "::1", "fd00::1", "::ffff:192.168.1.1"])
async def test_a_name_that_leads_into_the_home_is_never_connected_to(hass, linked, websites, address):  # noqa: F811
    websites.pages["inside.example/favicon.ico"] = ACORN
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    for where in ([address], ["127.0.0.1", address]):  # one good address beside it doesn't help
        websites.where["inside.example"] = where
        assert await sam.ask("logos", {"find": ["inside.example"]}) == {"logos": []}
    assert "inside.example" in websites.looked_up and websites.asked == []


async def test_the_address_that_was_looked_at_is_the_one_used(hass, linked, websites):  # noqa: F811
    """A name that says somewhere public first, and the router the next time it's asked."""
    websites.pages["sneaky.example/favicon.ico"] = ACORN
    answers = iter([["127.0.0.1"]] + [["192.168.1.1"]] * 9)
    websites.where = SimpleNamespace(get=lambda *_: next(answers))
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    assert await sam.ask("logos", {"find": ["sneaky.example"]}) == {"logos": []}
    assert [where for where, _ in websites.asked] == ["sneaky.example/"]  # once, while it was public


@pytest.mark.parametrize("to", ["https://elsewhere.example/", "http://acorn.example/", "https://acorn.example:8123/", "https://192.168.1.1/", "https://homeassistant.local/", "//elsewhere.example/", "https://acorn.example@elsewhere.example/"])
async def test_it_is_not_sent_anywhere_else(hass, linked, websites, to):  # noqa: F811
    websites.pages |= {"acorn.example/": to, "acorn.example/favicon.ico": to, "acorn.example/apple-touch-icon.png": to, "elsewhere.example/": ACORN, "elsewhere.example/favicon.ico": ACORN}
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    assert await sam.ask("logos", {"find": ["acorn.example"]}) == {"logos": []}
    assert set(websites.looked_up) == {"acorn.example"}


async def test_it_may_be_sent_on_within_the_site(hass, linked, websites):  # noqa: F811
    websites.pages |= {"acorn.example/": "https://www.acorn.example/uk/", "www.acorn.example/uk/": '<link rel="icon" href="//img.acorn.example/i.png">', "img.acorn.example/i.png": ACORN, "harbour.example/": "https://harbour.example/"}
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    assert list(_drawn(await sam.ask("logos", {"find": ["acorn.example", "harbour.example"]}))) == ["acorn.example"]  # and never round in a circle
    assert sum(where == "harbour.example/" for where, _ in websites.asked) == 5


async def test_what_a_website_sends_is_not_trusted(hass, linked, websites):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    for said in (
        ("<svg xmlns='http://www.w3.org/2000/svg'/>", "image/png", {}), (ACORN[:200], "image/png", {}), (b"\0" * (logo_rules.MOST_FETCHED + 10), "image/png", {}),
        (ACORN, "image/png", {"Content-Encoding": "gzip"}), ("", "image/png", {}),
    ):
        websites.pages["acorn.example/favicon.ico"] = said
        assert await sam.ask("logos", {"find": ["acorn.example"]}) == {"logos": []}
    # A very long page is read only as far as its top, and still has its icon
    websites.pages |= {"acorn.example/": '<link rel="icon" href="/i.png">' + "x" * 900_000, "acorn.example/i.png": ACORN}
    assert list(_drawn(await sam.ask("logos", {"find": ["acorn.example"]}))) == ["acorn.example"]


async def test_one_that_never_stops_is_cut_short(hass, linked, websites):  # noqa: F811
    websites.pages |= {"harbour.example/": "endless", "harbour.example/favicon.ico": HARBOUR, "acorn.example/": "endless", "acorn.example/apple-touch-icon.png": "endless", "acorn.example/favicon.ico": "endless"}
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    assert list(_drawn(await sam.ask("logos", {"find": ["harbour.example", "acorn.example"]}))) == ["harbour.example"]


async def test_a_slow_one_does_not_hold_up_the_rest(hass, linked, websites):  # noqa: F811
    _two(websites)
    websites.pages["slow.example/"] = "wait"
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    with patch.object(logos, "FIND_WITHIN", 1):
        began = asyncio.get_running_loop().time()
        said = await sam.ask("logos", {"find": ["slow.example", "acorn.example"]})
        assert list(_drawn(said)) == ["acorn.example"] and asyncio.get_running_loop().time() - began < 5


async def test_a_certificate_for_somebody_else_is_no_good(hass, linked, websites):  # noqa: F811
    asyncio.get_running_loop().set_exception_handler(lambda *_: None)  # the pretend website's own complaint
    websites.pages["stranger.example/favicon.ico"] = ACORN
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    assert await sam.ask("logos", {"find": ["stranger.example"]}) == {"logos": []} and websites.asked == []


async def test_only_so_many_an_hour(hass, linked, websites):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    with patch.object(logos, "MOST_AN_HOUR", 3):
        await sam.ask("logos", {"find": ["acorn.example", "elsewhere.example"]})
        assert await why(sam.ask("logos", {"find": ["harbour.example", "slow.example"]})) == (429, "slow_down")
        await sam.ask("logos", {"find": ["harbour.example"]})


async def test_a_message_of_the_wrong_shape(hass, linked, websites):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    for wrong in ({}, {"list": {}}, {"list": [{}] * 401}, {"from": -1}, {"from": "0"}, {"from": True}, {"find": "acorn.example"}, {"find": ["a.example"] * 11}, {"from": 0, "find": ["a.example"]}):
        assert await why(sam.ask("logos", wrong)) == (400, "bad_message"), wrong
    assert websites.looked_up == []


async def test_what_did_not_work_is_tried_again_another_day_and_an_old_one_is_kept(hass, linked, websites, freezer):  # noqa: F811
    _two(websites)
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    await sam.ask("logos", {"list": LIST})
    await _all_tried(hass)
    websites.pages["elsewhere.example/favicon.ico"] = ACORN
    before = len(websites.asked)
    await sam.ask("logos", {"from": 0})
    assert len(websites.asked) == before
    freezer.tick(timedelta(days=1, minutes=1))
    await sam.ask("logos", {"from": 0})
    await _all_tried(hass)
    assert (await sam.ask("logos", {"from": 0}))["ready"] == 3
    # Three months on they're all looked for again. One site is down, and one has changed
    del websites.pages["harbour.example/favicon.ico"]
    websites.pages["acorn.example/a.png"] = _picture("#208040")
    freezer.tick(timedelta(days=91))
    await sam.ask("logos", {"from": 0})
    await _all_tried(hass)
    assert _drawn(await sam.ask("logos", {"from": 0})) == {"acorn": (32, 128, 64), "nowhere": (192, 48, 32), "harbour": (32, 80, 160)}


async def test_unticked_taken_back_or_switched_off_they_go(hass, linked, websites):  # noqa: F811
    _two(websites)
    it = await linked()
    sam, jo = await it.phone(kinds=["logos"]), await it.phone("Jo", kinds=["logos"])
    await sam.ask("logos", {"list": LIST[:1]})
    await jo.ask("logos", {"list": LIST[2:]})
    await _all_tried(hass)
    if (await jo.ask("logos", {"from": 0}))["ready"] == 0:  # it was asked for as the first was being finished
        await _all_tried(hass)
    folder = logos._folder(hass, it.entry.entry_id)
    assert len(list(folder.glob("*.png"))) == 2
    (sub,) = [each for each in it.entry.subentries.values() if each.unique_id == sam.kept["phone"]]
    hass.config_entries.async_update_subentry(it.entry, sub, data={**sub.data, "kinds": []})
    await hass.async_block_till_done()
    assert await why(sam.ask("logos", {"from": 0})) == (403, "not_allowed")
    assert len(list(folder.glob("*.png"))) == 1 and "acorn" not in (folder / "list.json").read_text()
    await jo.ask("leave")
    await hass.async_block_till_done()
    assert not folder.exists()
    ella = await it.phone("Jo", kinds=["logos"])
    await ella.ask("logos", {"list": LIST[:1]})
    await _all_tried(hass)
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {"on": False}})
    await hass.async_block_till_done()
    assert not folder.exists()


async def test_nothing_is_written_once_it_is_closed(hass, linked, websites):  # noqa: F811
    websites.pages["acorn.example/"] = "wait"
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    await sam.ask("logos", {"list": LIST})
    async with asyncio.timeout(5):
        while not websites.asked:
            await asyncio.sleep(0.01)
    assert await hass.config_entries.async_remove(it.entry.entry_id)
    await hass.async_block_till_done()
    await asyncio.sleep(0.2)
    assert not logos._folder(hass, it.entry.entry_id).exists() and len(websites.asked) == 1


async def test_a_broken_file_only_means_starting_again(hass, linked, websites):  # noqa: F811
    _two(websites)
    it = await linked()
    sam = await it.phone(kinds=["logos"])
    await sam.ask("logos", {"list": LIST})
    await _all_tried(hass)
    folder = logos._folder(hass, it.entry.entry_id)
    for broken in ("", "[]", '{"lists": {"a": 1}, "tried": {}}', '{"lists": {}, "tried": {"a": 1}}'):
        (folder / "list.json").write_text(broken)
        assert await hass.config_entries.async_reload(it.entry.entry_id)
        assert await sam.ask("logos", {"from": 0}) == {"logos": [], "ready": 0, "of": 0}
        folder.mkdir(exist_ok=True)
