"""The framed board and who's on its hooks, through a real Home Assistant. Everything here
is invented."""
from datetime import timedelta
from io import BytesIO

import pytest
from homeassistant.util import dt as dt_util
from PIL import Image
from test_day import home  # noqa: F401  (a fixture)
from test_picture import WEEK, _board, _later
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import picture
from custom_components.inglenook.links import MAY

FRAMED = {**PICKED, "look": "framed", "hooks": ["person.sam", "person.jo", "person.ella"]}


@pytest.fixture
async def family(hass, screen, hass_admin_user):  # noqa: F811
    """Sam is signed in here. Jo has a sign-in that isn't this one, and Ella has none."""
    async def start(picked=FRAMED, sam="home", jo="home", ella="home"):
        ask, *_ = await screen(picked)
        hass.states.async_set("person.sam", sam, {"friendly_name": "Sam", "user_id": hass_admin_user.id})
        hass.states.async_set("person.jo", jo, {"friendly_name": "Jo", "user_id": "somebody-else"})
        hass.states.async_set("person.ella", ella, {"friendly_name": "Ella"})

        async def names():
            return [each["name"] for each in (await ask())["result"]["hooks"]]

        return ask, names

    return start


async def test_the_look_and_its_sign(family, no_provider):
    ask, _ = await family()
    look = (await ask())["result"]["look"]
    assert look["framed"] and look["title"] == "Our week"


async def test_each_grown_up_says_yes_for_themselves(family, no_provider):
    ask, names = await family()
    assert await names() == []  # nobody has yet, so not even Ella
    assert (await ask("/hook"))["result"] == {"on": False}
    assert (await ask("/hook", on=True))["result"] == {"on": True}
    assert await names() == ["Sam", "Ella"]  # and nobody can say it for Jo
    assert (await ask("/hook", on=False))["result"] == {"on": False}
    assert await names() == []


async def test_nobody_can_name_somebody_else(family, no_provider):
    ask, names = await family()
    assert not (await ask("/hook", on=True, person="person.jo"))["success"]
    assert await names() == []


async def test_a_yes_is_kept_and_goes_with_everything_else(hass, family, hass_storage, no_provider):
    ask, names = await family()
    await ask("/hook", on=True)
    entry = hass.config_entries.async_entries("inglenook")[0]
    key = f"inglenook.{entry.entry_id}.hooks"
    assert hass_storage[key]["data"] == {"people": ["person.sam"]}
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await names() == ["Sam", "Ella"]
    await hass.config_entries.async_remove(entry.entry_id)
    assert key not in hass_storage


async def test_they_come_down_when_the_last_grown_up_goes(hass, family, hass_admin_user, no_provider):
    ask, names = await family()
    await ask("/hook", on=True)
    hass.states.async_set("person.sam", "not_home", {"friendly_name": "Sam", "user_id": hass_admin_user.id})
    assert await names() == []


async def test_only_on_the_framed_board_and_only_who_was_picked(family, no_provider):
    ask, names = await family({**FRAMED, "look": "season"})
    assert (await ask("/hook", on=True))["result"] == {"on": None}
    assert await names() == [] and (await ask())["result"]["soon"] == []


@pytest.mark.parametrize("others", [["person.ella"], ["person.jo"]])
async def test_somebody_who_wasnt_picked_isnt_asked(family, others, no_provider):
    ask, names = await family({**FRAMED, "hooks": others})
    assert (await ask("/hook", on=True))["result"] == {"on": None}
    assert await names() == []


async def test_coming_home_is_heard_but_not_every_step(hass, family, hass_admin_user, hass_ws_client, no_provider):
    await family(sam="not_home")
    socket = await hass_ws_client(hass)
    await socket.send_json_auto_id({"type": "inglenook/board/listen"})
    await socket.receive_json()
    await socket.receive_json()
    who = {"friendly_name": "Sam", "user_id": hass_admin_user.id}
    hass.states.async_set("person.sam", "not_home", {**who, "latitude": 1.5})
    hass.states.async_set("person.sam", "home", who)
    await hass.async_block_till_done()
    assert (await socket.receive_json())["event"] == {"changed": True}
    await socket.send_json_auto_id({"type": "inglenook/board/hook"})
    assert "event" not in await socket.receive_json()  # once, and not twice


def test_a_wall_screen_can_never_say_yes_for_anybody():
    assert "inglenook/board/hook" not in MAY


async def test_where_a_phone_is_never_reaches_the_page(hass, family, hass_admin_user, no_provider):
    ask, _ = await family()
    await ask("/hook", on=True)
    hass.states.async_set("person.jo", "not_home", {"friendly_name": "Jo", "latitude": 51.23456, "longitude": -1.98765})
    said = str((await ask())["result"])
    assert "51.2" not in said and "latitude" not in said and "person." not in str((await ask())["result"]["hooks"])


async def test_the_picture_for_a_tv_has_the_look_and_no_hooks(hass, family, hass_client, no_provider):
    ask, _ = await family({**FRAMED, "picture": True})
    await ask("/hook", on=True)
    await _later(hass)
    raw = await (await (await hass_client()).get(f"/api/image_proxy/{WEEK}")).read()
    assert Image.open(BytesIO(raw)).size == (3840, 2160)
    from custom_components.inglenook.image import _SHOWN

    assert "hooks" not in _SHOWN and "soon" in _SHOWN


def _look(**more):
    return {"framed": True, "scene": "winter", "party": False, "title": "Our week", "days": {}, **more}


def _photo():
    out = BytesIO()
    Image.new("RGB", (640, 480), "teal").save(out, "JPEG")
    return out.getvalue()


@pytest.mark.parametrize("more, photos", [
    ({}, 0), ({"soon": [{"date": "2027-01-22", "title": "Science fair " * 12}] * 5}, 0), ({"chores": [], "shopping": [], "has_meals": False}, 0),
    ({"pins": [{"title": "Party", "day": "2027-01-13"}, {"title": "", "day": None}]}, 2),
    ({"look": _look(title="A very long birthday week indeed " * 4, days={"2027-01-11": {"kind": "birthday", "name": "Pip\u2019s birthday"}})}, 0),
])
def test_drawing_it_with_much_or_little(more, photos):
    raw = picture.draw({**_board(look=_look()), "soon": [], **more}, [_photo()] * photos)
    drawn = Image.open(BytesIO(raw))
    assert drawn.size == (3840, 2160) and len(raw) < 4_000_000


def test_what_it_shows_is_what_it_was_given():
    plain = {**_board(look=_look()), "soon": []}
    drawn = picture.draw(plain)
    many = [{"id": "a", "name": "Chores", "items": [{"uid": str(n), "text": f"Job {n}"} for n in range(40)]}]
    for more in ({"soon": [{"date": "2027-01-22", "title": "Science fair"}]}, {"chores": many}, {"shopping": many}, {"look": _look(title="Easter week")}):
        assert picture.draw({**plain, **more}) != drawn


@pytest.mark.parametrize("look, days", [("framed", 42), ("season", 7), ("cork", 7)])
async def test_coming_up_reads_ahead_only_for_this_board(hass, family, look, days, no_provider):
    from test_day import FakeCalendar
    from homeassistant.components.calendar import CalendarEvent

    asked = []

    class Later(FakeCalendar):
        async def async_get_events(self, hass, start_date, end_date):
            asked.append((end_date - start_date).days)
            day = dt_util.as_local(start_date).date() + timedelta(days=9)
            return [CalendarEvent(start=day, end=day + timedelta(days=1), summary="Science fair")]

    ask, _ = await family({**FRAMED, "look": look, "calendars": ["calendar.later"]})
    await hass.data["calendar"].async_add_entities([Later("Later", "")])
    said = (await ask())["result"]
    assert [each["title"] for each in said["soon"]] == (["Science fair"] if look == "framed" else []) and asked == [days]
    assert not any(day["events"] for day in said["days"])


def test_a_day_isnt_named_twice_on_a_tv():
    from custom_components.inglenook.season_picture import besides

    events = [{"time": None, "title": title} for title in ("Diwali", "Pip's 5th birthday", "Bin day")] + [{"time": "18:00", "title": "Diwali"}]
    def left(kind, name):
        return [each["title"] for each in besides(events, {"kind": kind, "name": name})]
    assert left("festival", "Diwali") == ["Pip's 5th birthday", "Bin day", "Diwali"]
    assert left("birthday", "Pip\u2019s birthday") == ["Diwali", "Bin day", "Diwali"]
    assert besides(events, None) == events
