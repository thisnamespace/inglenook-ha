"""Guests on their own phones, through a real Home Assistant with the guests' page running on
its own port. What somebody might try comes first. Everyone here is invented."""
import asyncio
import socket as sockets
from datetime import timedelta

import aiohttp
import pytest
from guest_house import ALLERGIES, NANAS, PLACES, SETTINGS, Phone, add, door, entry_of, furnish, settle
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.helpers import area_registry as ar, entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_frames import Lamp
from test_links import _make as make_wall_link, _open as open_wall
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import guest_desk, guest_door, guests
from custom_components.inglenook.const import DOMAIN

pytestmark = pytest.mark.usefixtures("no_provider")


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture(autouse=True)
def places(monkeypatch):
    """Where each phone is, as the connection itself would say."""
    real = guest_door._address
    monkeypatch.setattr(guest_door, "_address", lambda transport: PLACES.get(real(transport), real(transport)))


@pytest.fixture
async def visit(hass, screen, hass_ws_client):  # noqa: F811
    """The house, a grown-up signed in, and as many phones as a test wants."""
    phones = []

    async def start(**more):
        await screen(PICKED)
        house = await furnish(hass)
        areas = ar.async_get(hass)
        rooms = [areas.async_get_or_create("Kitchen").id]
        await settle(hass, climate_min=16, climate_max=21, guests={**SETTINGS, "rooms": rooms, "shared_rooms": rooms, **more})
        grown_up = await hass_ws_client(hass)

        async def ask(what="", client=grown_up, **also):
            await client.send_json_auto_id({"type": f"inglenook/guests{what}", **also})
            while (said := await client.receive_json())["type"] != "result":
                pass
            return said

        house.ask = ask
        house.phone = lambda *args, **also: phones.append(Phone(hass, *args, **also)) or phones[-1]

        async def code(kind="babysitter", label="Jo", until="tonight", **also):
            return (await ask("/make", kind=kind, label=label, until=until, **also))["result"]

        async def let_in(kind="babysitter", place="127.0.0.1", **also):
            phone = house.phone(place)
            await phone.knock((await code(kind, **also))["code"])
            (waiting,) = (await ask())["result"]["waiting"]
            assert (await ask("/answer", request=waiting["id"], yes=True))["success"]
            return await phone.let_in()

        house.code, house.let_in = code, let_in
        return house

    yield start
    for phone in phones:
        await phone.leave()
        await phone.web.close()


# --- getting in -----------------------------------------------------------------


@pytest.mark.parametrize("said", [{}, {"key": "x" * 43}, {"key": None}, {"key": ["a"]}, {"key": {"a": 1}}, {"ticket": "x"}, {"hello": 1}])
async def test_without_a_key_there_is_nothing(visit, monkeypatch, said):
    house = await visit()
    await house.let_in()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    phone = await house.phone().connect()
    await phone.socket.send_json(said)
    assert await phone.hears() == guest_door.NOT_KNOWN and phone.heard == []


@pytest.mark.parametrize("raw", ["[]", "{", "null", "[" * 1500, '"key"'])
async def test_rubbish_gets_nothing_either(visit, monkeypatch, raw):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    phone = await house.phone().connect()
    await phone.socket.send_str(raw)
    assert await phone.hears() == guest_door.NOT_KNOWN


async def _at_once(_seconds):
    """In place of the pause after a wrong key."""


async def test_a_code_alone_is_not_enough(visit):
    """Not until somebody says yes, and there's no key before that."""
    house = await visit()
    phone = house.phone()
    number = await phone.knock((await house.code())["code"])
    (waiting,) = (await house.ask())["result"]["waiting"]
    assert waiting["number"] == number and waiting["label"] == "Jo" and len(number) == 4
    assert (await house.ask())["result"]["guests"] == []
    assert "key" not in str([list(each) for each in phone.heard])
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(phone.inbox.get(), 0.3)
    assert (await house.ask("/answer", request=waiting["id"], yes=True))["success"]
    await phone.let_in()
    assert (await phone.visit())["label"] == "Jo"


async def test_a_no_is_a_no(visit):
    house = await visit()
    phone = house.phone()
    await phone.knock((await house.code())["code"])
    (waiting,) = (await house.ask())["result"]["waiting"]
    assert (await house.ask("/answer", request=waiting["id"], yes=False))["result"]["waiting"] == []
    assert await phone.hears() == guest_door.REFUSED
    # Changing their mind takes another code
    assert (await house.ask("/answer", request=waiting["id"], yes=True))["error"]["code"] == "not_found"
    await phone.connect(ticket=phone.ticket)
    assert await phone.hears() == guest_door.REFUSED


async def test_a_code_works_once_even_for_two_phones_at_once(visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    code = (await house.code())["code"]
    one, two = house.phone("127.0.0.1"), house.phone("127.0.0.2")
    told = await asyncio.gather(one.knock(code), two.knock(code))
    assert sorted(type(each).__name__ for each in told) == ["int", "str"]
    assert guest_door.BAD_CODE in told and len((await house.ask())["result"]["waiting"]) == 1
    assert await house.phone().knock(code) == guest_door.BAD_CODE


async def test_an_old_code_is_no_use(hass, visit, monkeypatch, freezer):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    code = (await house.code())["code"]
    freezer.tick(timedelta(minutes=10, seconds=1))
    assert await house.phone().knock(code) == guest_door.BAD_CODE
    # One that nobody answered goes too
    phone = house.phone()
    await phone.knock((await house.code())["code"])
    freezer.tick(timedelta(minutes=10, seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    assert await phone.hears() == guest_door.BAD_CODE
    assert (await house.ask())["result"]["waiting"] == []


async def test_each_check_holds_by_itself(hass, visit, freezer):
    """Before anything has had the chance to tidy up after the time."""
    house = await visit()
    kept = hass.data[guests.GUESTS]
    knock, _ = await kept.knock((await house.code())["code"], NANAS)
    assert await kept.collect(knock) is None  # nobody has said yes
    phone, code = await house.let_in(), (await house.code())["code"]
    guest = kept.find(phone.key)
    assert guest and kept.guest(guest, NANAS) and kept.guest(guest, "192.168.1.51") is None
    freezer.tick(timedelta(days=2))
    assert kept.find(phone.key) is None and kept.guest(guest, NANAS) is None
    assert await kept.knock(code, NANAS) is None


async def test_guessing_codes_is_stopped(hass, visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    guesser = house.phone("127.0.0.2")
    for _ in range(guests.MOST_WRONG):
        assert await guesser.knock("AAAA-AAAA") == guest_door.BAD_CODE
    code = (await house.code())["code"]
    assert await guesser.knock(code) == guest_door.BAD_CODE  # right at last, and too late
    assert len(await house.phone("127.0.0.1").knock(code)) == 4  # nobody else is held up by it


async def test_only_so_many_codes_and_guests(visit, monkeypatch):
    house = await visit()
    for _ in range(guests.MOST_CODES):
        assert await house.code()
    assert (await house.ask("/make", kind="friend", label="Pip", until="tonight"))["error"]["code"] == "not_allowed"


async def test_a_code_that_is_not_wanted_is_forgotten(visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    made = await house.code()
    assert (await house.ask("/forget", code=made["id"]))["success"]
    assert await house.phone().knock(made["code"]) == guest_door.BAD_CODE


async def test_who_may_let_somebody_in(hass, visit, hass_ws_client, hass_admin_user, hass_read_only_access_token):
    house = await visit()
    phone = house.phone()
    await phone.knock((await house.code())["code"])
    (waiting,) = (await house.ask())["result"]["waiting"]
    sam = await hass.auth.async_create_user("Sam", group_ids=[GROUP_ID_USER])
    token = hass.auth.async_create_access_token(await hass.auth.async_create_refresh_token(sam, "http://home.test/"))
    client = await hass_ws_client(hass, token)
    tries = [("/make", {"kind": "friend", "label": "Pip", "until": "week"}), ("/answer", {"request": waiting["id"], "yes": True}), ("/remove", {"guest": "x"}), ("/forget", {"code": "x"}), ("/listen", {})]
    for what, more in tries:
        assert (await house.ask(what, client, **more))["error"]["code"] == "unauthorized", what
    assert (await house.ask("", client))["result"] == {"may": False}  # and nothing about who's here
    # The owner picks them, and they can
    hass.states.async_set("person.sam", "home", {"user_id": sam.id})
    await settle(hass, guests={"who_lets_in": ["person.sam"]})
    assert (await house.ask("", client))["result"]["may"] is True
    hass_admin_user.groups = []
    assert (await house.ask())["result"] == {"may": False}
    assert (await house.ask("/make", client, kind="friend", label="Pip", until="tonight"))["success"]


async def test_a_phone_that_went_to_sleep_can_carry_on_waiting(visit):
    house = await visit()
    phone = house.phone()
    number = await phone.knock((await house.code())["code"])
    await phone.leave()
    thief = house.phone("127.0.0.2")
    await thief.connect(ticket=phone.ticket)
    assert await thief.hears() == guest_door.NOT_KNOWN  # the ticket's no use from elsewhere
    (waiting,) = (await house.ask())["result"]["waiting"]
    await house.ask("/answer", request=waiting["id"], yes=True)
    await phone.connect(ticket=phone.ticket)
    assert (await phone.hears("waiting"))["number"] == number
    await phone.let_in()
    assert (await phone.visit())["label"] == "Jo"
    await phone.connect(ticket=phone.ticket)
    assert await phone.hears() == guest_door.NOT_KNOWN  # one key for one yes


# --- where from -------------------------------------------------------------------


@pytest.mark.parametrize("place", ["127.0.0.3", "127.0.0.4", "127.0.0.5"])
async def test_nobody_outside_gets_a_word(visit, place):
    """The internet, the family's own private network, and a tunnel on this machine."""
    house = await visit()
    phone = house.phone(place)
    for path in ("/", "/guest.js", "/socket"):
        with pytest.raises(aiohttp.ClientError):
            await phone.web.get(phone.at + path)
    inside = await house.let_in()
    phone.key = inside.key
    with pytest.raises(aiohttp.ClientError):
        await phone.visit()


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "Via"])
async def test_a_header_about_where_it_is_never_helps(visit, header):
    house = await visit()
    outside = house.phone("127.0.0.3")
    with pytest.raises(aiohttp.ClientError):
        await outside.web.get(outside.at, headers={header: NANAS})
    # From inside, it means something passed it on and nobody knows where it began
    inside = await house.let_in()
    async with inside.web.get(inside.at, headers={header: "192.168.1.9"}) as reply:
        assert reply.status == 404
    assert await inside.turned_away(**{header: "192.168.1.9"}) == 404


async def test_a_key_somebody_overheard_needs_another_yes(visit):
    house = await visit()
    nana = await house.let_in()
    thief = house.phone("127.0.0.2", key=nana.key)
    await thief.connect(key=nana.key)
    number = (await thief.hears("waiting"))["number"]
    assert {each["type"] for each in thief.heard} == {"ticket", "waiting"}
    (waiting,) = (await house.ask())["result"]["waiting"]
    assert waiting["again"] is True and waiting["number"] == number
    await house.ask("/answer", request=waiting["id"], yes=False)
    assert await thief.hears() == guest_door.REFUSED
    await thief.connect(key=nana.key)
    assert await thief.hears() == guest_door.REFUSED  # and can't go on asking
    assert (await house.ask())["result"]["waiting"] == []
    assert (await nana.visit())["label"] == "Jo"  # who isn't troubled by any of it


async def test_a_phone_the_router_has_moved(visit):
    house = await visit()
    nana = await house.let_in()
    moved = house.phone("127.0.0.2", key=nana.key)
    await moved.connect(key=nana.key)
    await moved.hears("waiting")
    (waiting,) = (await house.ask())["result"]["waiting"]
    await house.ask("/answer", request=waiting["id"], yes=True)
    await moved.let_in()
    assert moved.key == nana.key and (await moved.visit())["label"] == "Jo"
    assert len((await house.ask())["result"]["guests"]) == 1


async def test_another_site_in_the_same_browser_is_turned_away(visit):
    house = await visit()
    phone = await house.let_in()
    for origin in ("http://bad.example", "null", "", phone.at.replace("127.0.0.1", "localhost")):
        assert await phone.turned_away(Origin=origin) == 403, origin


# --- what's on the port -----------------------------------------------------------


async def test_nothing_of_home_assistants_is_on_the_port(hass, visit, hass_access_token):
    house = await visit()
    phone = await house.let_in()
    paths = [
        "/auth/authorize", "/auth/providers", "/auth/token", "/api/", "/api/states", "/api/websocket", "/api/config", "/lovelace", "/family-screen", "/manifest.json",
        "/frontend_latest/core.js", "/local/x", "/inglenook/screen", "/api/inglenook/screen", "/inglenook_screen/board.js", "/index.html", "/guest_rules.py",
        "/../guest_rules.py", "/%2e%2e/guest_rules.py", "/guest.js/../../const.py", "/page.html", "//", "/onboarding.html", "/robots.txt",
        *sorted({str(each.get_info().get("path") or each.get_info().get("formatter")) for each in hass.http.app.router.resources()} - {"None", "/"})[:80],
    ]
    for path in paths:
        for method in ("GET", "POST"):
            reply = await phone.web.request(method, phone.at + path, headers={"Authorization": f"Bearer {hass_access_token}"}, allow_redirects=False)
            words = await reply.text()
            assert reply.status in (404, 405) and "Location" not in reply.headers and words == "", (method, path, reply.status)


async def test_the_page_and_its_headers(visit):
    house = await visit()
    phone = house.phone()
    for path, kind in (("/", "text/html"), ("/guest.js", "text/javascript"), ("/guest.css", "text/css"), ("/nothing", None)):
        reply = await phone.web.get(phone.at + path)
        words = await reply.text()
        assert reply.status == (200 if kind else 404) and (kind is None or reply.content_type == kind)
        rules = reply.headers["Content-Security-Policy"]
        assert "default-src 'none'" in rules and "frame-ancestors 'none'" in rules and "unsafe" not in rules
        assert reply.headers["Referrer-Policy"] == "no-referrer" and reply.headers["Cache-Control"] == "no-store"
        assert reply.headers["X-Content-Type-Options"] == "nosniff" and reply.headers["X-Frame-Options"] == "DENY"
        assert "aiohttp" not in str(reply.headers) and "Set-Cookie" not in reply.headers
        for private in ("07700", "blue-kettle", "peanut", "Larkfield"):
            assert private.lower() not in words.lower()


async def test_it_can_not_be_swamped(hass, visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door, "_SAY_WHO_WITHIN", 0.3)
    nana = await house.let_in()
    assert (await nana.visit())["label"] == "Jo"
    # One device can't have every place, and what has nothing to say is dropped
    phone = house.phone("127.0.0.2")
    many = [asyncio.open_connection("127.0.0.1", door(hass).port, local_addr=("127.0.0.2", 0)) for _ in range(20)]
    opened = await asyncio.gather(*many)
    await asyncio.sleep(0.1)
    kept = [each for each in door(hass)._runner.server.connections if guest_door._address(each.transport) == "192.168.1.51"]
    assert len(kept) == guest_door.MOST_EACH
    for _, writer in opened:
        writer.close()
    await asyncio.sleep(0.1)
    await phone.connect()
    assert await phone.hears() == 1008  # it never said who it was
    # Too much at once, in a word or in many
    await phone.connect()
    await phone.socket.send_str("x" * 5000)
    assert await phone.hears() == 1009
    async with phone.web.get(phone.at, headers={"X-Long": "x" * 6000}) as long:
        assert long.status == 400
    assert await nana.ask("light", "light.kitchen_lamp", on=False) is True


async def test_a_page_that_never_stops_asking_is_slowed(visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door, "_MOST_ASKED", 5)
    phone = await house.let_in()
    await phone.visit()
    done = [await phone.ask("light", "light.kitchen_lamp", on=bool(n % 2)) for n in range(7)]
    assert done == [True] * 5 + [False] * 2


async def test_a_port_in_use_is_said_and_everything_else_carries_on(hass, visit):
    house = await visit()
    with sockets.socket() as taken:
        taken.bind(("0.0.0.0", 0))
        taken.listen()
        await settle(hass, guests={"port": taken.getsockname()[1]})
        assert ir.async_get(hass).async_get_issue(DOMAIN, "guest_port")
        assert door(hass) is None and hass.states.get("conversation.inglenook")
        assert (await house.ask())["result"]["open"] is False
        assert (await house.ask("/make", kind="friend", label="Pip", until="tonight"))["error"]["code"] == "not_found"
    await settle(hass, guests={"port": 0})
    assert ir.async_get(hass).async_get_issue(DOMAIN, "guest_port") is None and door(hass)


async def test_a_certificate_that_can_not_be_read_never_means_no_encryption(hass, visit, tmp_path):
    await visit()
    await settle(hass, guests={"certificate": str(tmp_path / "none.pem"), "certificate_key": str(tmp_path / "none.key")})
    assert door(hass) is None and ir.async_get(hass).async_get_issue(DOMAIN, "guest_certificate")


async def test_with_a_certificate_it_is_encrypted(hass, visit, tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "guests.example.com")])
    now = dt_util.utcnow()
    made = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - timedelta(1)).not_valid_after(now + timedelta(1)).sign(key, hashes.SHA256())
    (tmp_path / "a.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "a.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    house = await visit()
    await settle(hass, guests={"certificate": str(tmp_path / "a.pem"), "certificate_key": str(tmp_path / "a.key")})
    assert (await house.code())["address"].startswith("https://guests.example.com:")
    phone = house.phone()
    async with phone.web.get(phone.at.replace("http:", "https:"), ssl=False) as page:
        assert page.status == 200 and "Your visit" in await page.text()
    with pytest.raises(aiohttp.ClientError):
        await house.phone("127.0.0.3").web.get(phone.at.replace("http:", "https:"), ssl=False)


async def test_off_until_it_is_switched_on(hass, screen, hass_ws_client):  # noqa: F811
    await screen(PICKED)
    assert door(hass) is None and guests.GUESTS not in hass.data
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "inglenook/guests"})
    assert (await client.receive_json())["result"] == {"may": False}


# --- what a guest may see ------------------------------------------------------------


async def test_a_babysitters_page(hass, visit):
    house = await visit()
    page = await (await house.let_in()).visit()
    assert page["emergency"] is None  # nobody has said which country this is
    assert page["call"] == [{"name": "Jo", "number": "07700 900123", "note": "Next door", "dial": "07700900123"}]
    assert page["bedtimes"] == [{"name": "Pip", "time": "19:00", "note": "One story"}, {"name": "Ella", "time": "20:15", "note": ""}]
    assert page["allergies"] == ALLERGIES  # to the letter
    assert [each["title"] for each in page["today"]] == ["Swimming lesson"] and page["meals"] == ["Fish pie"]
    assert page["wifi"] == {"name": "Larkfield guests", "password": "blue-kettle-42"}
    ((room,), (sounds,)) = page["lights"], page["music"]
    assert room["room"] == "Kitchen" and [each["name"] for each in room["things"]] == ["Kitchen lamp"]
    assert [(each["name"], each["title"]) for each in sounds["things"]] == [("Kitchen speaker", "Clair de Lune")]
    (hall,) = page["heating"]
    assert (hall["to"], hall["low"], hall["high"], hall["now"], hall["until"]) == (18, 16, 21, 17.4, None)
    assert "week" not in page and page["ask"] == (await hass.auth.async_get_owner() or (await hass.auth.async_get_users())[0]).name


async def test_the_number_for_an_emergency_is_the_countrys_or_the_owners(hass, visit):
    house = await visit()
    hass.config.country = "GB"
    phone = await house.let_in()
    assert (await phone.visit())["emergency"] == {"number": "999", "dial": "999"}
    await settle(hass, safety={"emergency_number": "112"})
    assert (await phone.visit())["emergency"]["number"] == "112"


async def test_nothing_a_guest_should_not_know_is_on_it(hass, visit):
    """Not who's in, chores, shopping, another calendar, a camera or the TV."""
    house = await visit()
    hass.states.async_set("person.ella", "not_home", {"friendly_name": "Ella"})
    hass.states.async_set("camera.front", "idle", {"friendly_name": "Front camera"})
    page = str(await (await house.let_in()).visit())
    for private in ("not_home", "person.", "camera", "Lay the table", "Oat milk", "Secret", "Private Film", "Bedroom", "Boiler", "lock.", "Front door", "Garage"):
        assert private not in page, private


async def test_trips_are_never_on_it(hass, visit):
    house = await visit(babysitter=["today", "week"])
    family = next(each for each in hass.data["calendar"].entities if each.entity_id == "calendar.family")
    family._titles = ("Flight to Rome", "Swimming lesson", "Surprise party for Jo", "Hotel")
    page = await (await house.let_in()).visit()
    assert [each["title"] for each in page["today"]] == ["Swimming lesson"] and len(page["week"]) == 6
    for private in ("Rome", "Hotel", "Surprise"):
        assert private not in str(page)


async def test_a_grandparent_and_a_friend_have_what_was_ticked(visit):
    house = await visit(friend=["wifi", "lights", "bedtimes", "allergies", "today", "call"], grandparent=["today", "allergies"])
    seen = set(await (await house.let_in("friend")).visit())
    assert {"wifi", "lights"} <= seen and not seen & {"music", "heating", "bedtimes", "allergies", "today", "meals", "call", "emergency"}
    seen = set(await (await house.let_in("grandparent", "127.0.0.2")).visit())
    assert "today" in seen and not seen & {"allergies", "lights", "wifi", "meals"}


async def test_a_friend_never_has_a_childs_room(hass, visit):
    house = await visit()
    kitchen = ar.async_get(hass).async_get_area_by_name("Kitchen").id
    await settle(hass, children={"younger_rooms": [kitchen]})
    friend = await house.let_in("friend")
    assert (await friend.visit())["lights"] == []
    assert await friend.ask("light", "light.kitchen_lamp", on=False) is False
    sitter = await house.let_in("babysitter", "127.0.0.2")
    await sitter.visit()
    assert await sitter.ask("light", "light.kitchen_lamp", on=False) is True


async def test_it_hears_when_something_changes(visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    await house.lamp.async_turn_off()
    assert (await phone.hears("live"))["lights"][0]["things"][0]["on"] is False


# --- what a guest may do ---------------------------------------------------------------


async def test_what_they_may_do_works(visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    assert await phone.ask("light", "light.kitchen_lamp", on=True, level=40) is True and house.lamp._attr_brightness == 102
    assert await phone.ask("light", "light.kitchen_lamp", on=False) is True and house.lamp._attr_is_on is False
    for press in ("pause", "play", "next", "previous"):
        assert await phone.ask("music", "media_player.kitchen_speaker", press=press) is True
    assert await phone.ask("music", "media_player.kitchen_speaker", press="volume", level=20) is True
    assert len(house.speaker.did) == 5


async def test_nothing_outside_the_rooms_that_were_picked(hass, visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    for entity_id in ("light.bedroom_lamp", "light.boiler_light", "light.nothing"):
        assert await phone.ask("light", entity_id, on=True) is False, entity_id
    for entity_id in ("media_player.bedroom_speaker", "media_player.kitchen_tv"):
        assert await phone.ask("music", entity_id, press="pause") is False, entity_id
    # One that has been moved out since the page was drawn
    er.async_get(hass).async_update_entity("light.kitchen_lamp", area_id=ar.async_get(hass).async_get_area_by_name("Bedroom").id)
    assert await phone.ask("light", "light.kitchen_lamp", on=False) is False
    assert house.bedroom._attr_is_on is False and house.bedroom_speaker.did == house.tv.did == []


async def test_no_lock_door_camera_or_switch_by_name(hass, visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    calls = []
    hass.bus.async_listen("call_service", lambda event: calls.append(event.data))
    kitchen = ar.async_get(hass).async_get_area_by_name("Kitchen").id
    for entity_id in ("lock.front_door", "cover.garage", "switch.siren", "camera.front", "alarm_control_panel.home", "climate.kitchen", "scene.x", "script.x"):
        entity = er.async_get(hass).async_get_or_create(entity_id.split(".")[0], "test", entity_id, suggested_object_id=entity_id.split(".")[1])
        er.async_get(hass).async_update_entity(entity.entity_id, area_id=kitchen)
        async_expose_entity(hass, conversation.DOMAIN, entity.entity_id, True)
        for do, more in (("light", {"on": True}), ("light", {"on": False}), ("music", {"press": "play"}), ("warmer", {}), ("heat", {"to": 20}), ("as_before", {}), ("unlock", {}), ("call_service", {"service": "unlock"})):
            assert await phone.ask(do, entity_id, **more) is False, (do, entity_id)
    await hass.async_block_till_done()
    assert calls == []


async def test_a_group_with_something_from_another_room_in_it(hass, visit):
    house = await visit()

    class Group(Lamp):
        def __init__(self, name, *members):
            super().__init__(name)
            self._attr_extra_state_attributes = {"entity_id": list(members)}

    await add(hass, "light", "Kitchen", Group("All here", "light.kitchen_lamp"), Group("Everywhere", "light.kitchen_lamp", "light.bedroom_lamp"), Group("Odd", "lock.front_door"))
    await add(hass, "light", "Kitchen", Group("Nested", "light.everywhere"))
    phone = await house.let_in()
    names = [each["name"] for each in (await phone.visit())["lights"][0]["things"]]
    assert names == ["All here", "Kitchen lamp"]
    for entity_id in ("light.everywhere", "light.odd", "light.nested"):
        assert await phone.ask("light", entity_id, on=True) is False
    assert await phone.ask("light", "light.all_here", on=True) is True


async def test_what_was_not_ticked_can_not_be_asked_for(visit):
    house = await visit(babysitter=["today"])
    phone = await house.let_in()
    assert not set(await phone.visit()) & {"lights", "music", "heating", "wifi", "call"}
    assert await phone.ask("light", "light.kitchen_lamp", on=False) is False
    assert await phone.ask("music", "media_player.kitchen_speaker", press="pause") is False
    assert await phone.ask("warmer", "climate.hall") is False
    assert house.lamp._attr_is_on is True and house.speaker.did == house.hall.did == []


async def test_something_that_fails_says_so_and_the_page_is_put_right(hass, visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    house.speaker.broken = True
    assert await phone.ask("music", "media_player.kitchen_speaker", press="pause") is False
    assert (await phone.hears("live"))["music"][0]["things"][0]["playing"] is True


async def test_a_wall_link_and_a_guest_are_not_the_same(hass, visit, hass_ws_client, hass_client_no_auth, monkeypatch):
    house = await visit()
    phone = await house.let_in()
    _, _, wall_key, _ = await make_wall_link(hass, hass_ws_client)
    web = await hass_client_no_auth()
    # A wall's link can't reach the grown-ups' half, or the guests' page
    wall = await open_wall(web, wall_key)
    await wall.receive_json()
    for number, what in enumerate(("", "/listen", "/make", "/answer", "/remove", "/forget"), 1):
        await wall.send_json({"id": number, "type": f"inglenook/guests{what}", "label": "x", "kind": "friend", "until": "week", "request": "x", "yes": True, "guest": "x", "code": "x"})
        assert (await wall.receive_json())["error"]["code"] == "not_allowed", what
    await wall.send_json({"id": 9, "do": "light", "type": "light", "on": True})
    assert (await wall.receive_json())["error"]["code"] == "not_allowed"
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    stranger = await house.phone().connect(key=wall_key)
    assert await stranger.hears() == guest_door.NOT_KNOWN
    # And a guest's key opens no wall screen, nor anything of the board's
    assert (await (await open_wall(web, phone.key)).receive(timeout=4)).data == 4003
    await phone.visit()
    for what in ("inglenook/board", "inglenook/guests/make", "subscribe_events", "call_service"):
        assert await phone.ask(what, "light.kitchen_lamp", type=what) is False
    assert (await web.get("/api/states", headers={"Authorization": f"Bearer {phone.key}"})).status == 401


# --- how it ends -------------------------------------------------------------------------


async def test_it_ends_when_it_said_it_would(hass, visit, monkeypatch, freezer):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    phone = await house.let_in()
    page = await phone.visit()
    end = dt_util.parse_datetime(page["until"])
    assert end - dt_util.utcnow() <= timedelta(hours=26)
    freezer.move_to(end + timedelta(seconds=1))
    # Asked for before anything has noticed the time
    assert await phone.ask("light", "light.kitchen_lamp", on=False) == guest_door.ENDED and house.lamp._attr_is_on
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert (await house.ask())["result"]["guests"] == []
    assert await phone.visit() == guest_door.NOT_KNOWN


async def test_an_open_page_closes_itself_at_the_end(hass, visit, freezer):
    house = await visit()
    phone = await house.let_in()
    page = await phone.visit()
    freezer.move_to(dt_util.parse_datetime(page["until"]) + timedelta(seconds=1))
    async_fire_time_changed(hass, dt_util.utcnow())
    assert await phone.hears() == guest_door.ENDED


async def test_taking_it_back_closes_the_page_at_once(hass, visit, monkeypatch):
    house = await visit()
    monkeypatch.setattr(guest_door.asyncio, "sleep", _at_once)
    nana = await house.let_in("grandparent", label="Nana")
    jo = await house.let_in("babysitter", "127.0.0.2", label="Jo")
    await nana.visit()
    await jo.visit()
    kept = (await house.ask())["result"]["guests"]
    assert {each["label"]: each["open"] for each in kept} == {"Nana": True, "Jo": True}
    gone = next(each["id"] for each in kept if each["label"] == "Nana")
    assert [each["label"] for each in (await house.ask("/remove", guest=gone))["result"]["guests"]] == ["Jo"]
    assert await nana.hears() == guest_door.ENDED
    assert await nana.visit() == guest_door.NOT_KNOWN
    assert await jo.ask("light", "light.kitchen_lamp", on=False) is True  # nobody else's


async def test_the_list_says_when_a_page_was_last_open_and_nothing_else(hass, visit, hass_storage, caplog):
    house = await visit()
    phone = await house.let_in()
    assert (await house.ask())["result"]["guests"][0]["seen"] is None
    await phone.visit()
    await phone.ask("light", "light.kitchen_lamp", on=False)
    await phone.leave()
    await asyncio.sleep(0.1)
    (kept,) = (await house.ask())["result"]["guests"]
    assert kept["seen"] and kept["open"] is False and set(kept) == {"id", "label", "kind", "until", "seen", "open"}
    (stored,) = [value["data"] for name, value in hass_storage.items() if name.endswith(".guests")]
    (record,) = stored.values()
    assert set(record) == {"label", "kind", "key", "address", "until", "by", "seen"}
    assert phone.key not in str(hass_storage) and phone.key not in caplog.text and phone.ticket not in caplog.text


async def test_it_lasts_through_a_restart_and_a_changed_setting(hass, visit):
    house = await visit()
    phone = await house.let_in()
    await phone.visit()
    await settle(hass, guests={"wifi_name": "New name"})
    assert await phone.hears() == 1001  # not "ended", so it comes back
    assert (await phone.visit())["wifi"]["name"] == "New name"
    assert await hass.config_entries.async_reload(entry_of(hass).entry_id)
    assert (await phone.visit())["label"] == "Jo"


async def test_switching_guests_off_or_removing_it_all(hass, visit, hass_storage):
    house = await visit()
    phone = await house.let_in()
    at = phone.at
    await phone.visit()
    await settle(hass, guests={"on": False})
    assert await phone.hears() == 1001 and door(hass) is None
    with pytest.raises(aiohttp.ClientError):
        await phone.web.get(at)
    await hass.config_entries.async_remove(entry_of(hass).entry_id)
    await hass.async_block_till_done()
    assert not [name for name in hass_storage if name.endswith((".guests", ".guest_heat"))]


async def test_the_code_and_its_square(hass, visit):
    house = await visit()
    made = await house.code("friend", until="date", day=(dt_util.now().date() + timedelta(3)).isoformat())
    assert made["address"] == f"http://guests.example.com:{door(hass).port}/" and made["seconds"] == 600
    assert len(made["squares"]) == len(made["squares"][0]) >= 25 and set("".join(made["squares"])) == {"0", "1"}
    assert guest_desk._squares(f"{made['address']}#{made['code'].replace('-', '')}") == made["squares"]
    for day in (dt_util.now().date() + timedelta(60), dt_util.now().date() - timedelta(2)):
        assert (await house.ask("/make", kind="friend", label="Pip", until="date", day=day.isoformat()))["error"]["code"] == "invalid_format"
    for wrong in ({"kind": "plumber"}, {"label": "   "}, {"until": "for ever"}, {"label": "x" * 80}):
        assert not (await house.ask("/make", **{"kind": "friend", "label": "Pip", "until": "tonight", **wrong}))["success"]


async def test_the_settings(hass, visit):
    await visit()
    entry = entry_of(hass)

    async def save(**more):
        form = await hass.config_entries.options.async_init(entry.entry_id)
        section = next(value for key, value in form["data_schema"].schema.items() if key == "guests")
        typed = section.schema({"port": 8140})
        done = await hass.config_entries.options.async_configure(form["flow_id"], {"screen": PICKED, "climate_min": 16, "climate_max": 21, **more.pop("rest", {}), "guests": {**typed, **more}})
        await hass.async_block_till_done()
        return done.get("errors") or done["type"]

    assert await save(rest={"screen": {**PICKED, "on": False}}) == {"base": "guests_need_screen"}
    form = await hass.config_entries.options.async_init(entry.entry_id)
    no_limits = await hass.config_entries.options.async_configure(form["flow_id"], {"screen": PICKED, "guests": {"on": True, "port": 8140, "babysitter": ["heating"]}})
    assert no_limits["errors"] == {"base": "guests_need_limits"}
    kitchen = ar.async_get(hass).async_get_area_by_name("Kitchen").id
    assert await save(shared_rooms=[kitchen], rest={"children": {"older_rooms": [kitchen]}}) == {"base": "guests_childs_room"}
    assert await save(address="http://guests.example.com") == {"base": "guests_address"}
    assert await save(certificate="/ssl/a.pem") == {"base": "guests_certificate"}
    assert await save(allergies="x" * 2001) == {"base": "guests_allergies"}
    assert await save(port=hass.http.server_port) == {"base": "guests_port"} or hass.http.server_port < 1024
    assert await save(on=False, bedtimes=[{"name": "Pip", "time": "19:00:00"}]) == "create_entry"
    assert entry.options["guests"]["bedtimes"] == [{"name": "Pip", "time": "19:00:00"}]
