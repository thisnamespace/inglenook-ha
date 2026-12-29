"""The picture of the week, through a real Home Assistant. Invented people and events."""
from datetime import timedelta
from io import BytesIO

import pytest
from homeassistant.util import dt as dt_util
from PIL import Image, ImageChops
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_pins import DAY, pinned  # noqa: F401  (a fixture)
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import picture

WEEK = "image.inglenook_week"


def _event(title, time="10:00", *who):
    return {"time": time, "title": title, "who": list(who or ["Ella"])}


def _board(events=(), meals=(), **more):
    days = [{"date": f"2027-01-{11 + n}", "events": [], "meals": []} for n in range(7)]
    days[0] |= {"events": list(events), "meals": list(meals)}
    return {"days": days, "has_meals": True, "chores": [], "shopping": [], "pins": None, **more}


def _seen(raw):
    return Image.open(BytesIO(raw)).convert("RGB")


def _where_they_differ(one, two):
    return ImageChops.difference(_seen(one), _seen(two)).convert("L").point(lambda v: 255 * (v > 40)).getbbox()


async def _later(hass, seconds=31):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


def test_it_fills_a_4k_screen_and_a_tv_can_read_it():
    raw = picture.draw(_board([_event("Swimming")]))
    drawn = Image.open(BytesIO(raw))
    assert (drawn.size, drawn.format, drawn.mode) == ((3840, 2160), "JPEG", "RGB")
    assert not drawn.info.get("progressive") and not drawn.getexif()


def test_an_event_goes_on_its_own_day():
    left, _, right, _ = _where_they_differ(picture.draw(_board()), picture.draw(_board([_event("Swimming")])))
    assert 100 < left and right < 640  # Monday's card and nobody else's


@pytest.mark.parametrize(
    "board",
    [
        _board(),
        _board([_event("x" * 200, None, "y" * 200)] * 30, ["z" * 300] * 5),
        _board([_event("\U0001f389\U0001f389"), _event("Дентист")]),
        _board(chores=[{"name": "", "items": [{"text": "a " * 90}] * 40}] * 6),
        _board(chores=[{"name": "Chores", "items": []}], has_meals=False),
    ],
)
def test_nothing_in_a_calendar_can_break_it(board):
    assert _seen(picture.draw(board)).size == (3840, 2160)


def test_what_does_not_fit_is_counted():
    font = picture._font("reenie-beanie", 80)
    assert picture._lines("Swimming", font, 400, 2) == ["Swimming"]
    assert picture._lines("Football \U0001f389 club", font, 400, 2) == ["Football club"]
    assert picture._lines("\U0001f389", font, 400, 2) == ["Something on"]
    (word,) = picture._lines("y" * 200, font, 400, 1)
    assert word.endswith("…") and font.getlength(word) <= 400
    long = picture._lines("A haircut for everybody at the usual place in town", font, 400, 2)
    assert len(long) == 2 and long[1].endswith("…") and all(font.getlength(line) <= 400 for line in long)


async def test_home_assistant_has_the_picture(hass, screen, no_provider, hass_client):  # noqa: F811
    await screen({**PICKED, "picture": True})
    await _later(hass)
    state = hass.states.get(WEEK)
    assert state.state not in ("unknown", "unavailable")
    reply = await (await hass_client()).get(f"/api/image_proxy/{WEEK}")
    assert reply.status == 200 and _seen(await reply.read()).size == (3840, 2160)


async def test_only_someone_signed_in_or_its_own_link_can_fetch_it(hass, screen, no_provider, hass_client_no_auth):  # noqa: F811
    await screen({**PICKED, "picture": True})
    await _later(hass)
    web = await hass_client_no_auth()
    assert (await web.get(f"/api/image_proxy/{WEEK}")).status in (401, 403)
    assert (await web.get(hass.states.get(WEEK).attributes["entity_picture"])).status == 200


async def test_it_changes_only_when_something_on_it_does(hass, screen, no_provider):  # noqa: F811
    ask, _, _ = await screen({**PICKED, "picture": True})
    await _later(hass)
    first = hass.states.get(WEEK).state
    await _later(hass, 700)
    await _later(hass, 1400)
    assert hass.states.get(WEEK).state == first
    await ask("/tick", list="todo.chores", uid="a", done=True)
    await hass.async_block_till_done()
    assert hass.states.get(WEEK).state == first  # it waits, in case there's more
    await _later(hass, 1500)
    assert hass.states.get(WEEK).state != first


async def test_a_calendar_that_cannot_be_read_leaves_the_last_picture(hass, screen, no_provider):  # noqa: F811
    _, family, chores = await screen({**PICKED, "picture": True})
    await _later(hass)
    first = hass.states.get(WEEK).state

    async def broken(*_):
        raise RuntimeError

    family.async_get_events = broken
    chores.list = []
    chores.async_write_ha_state()
    await _later(hass, 700)
    assert hass.states.get(WEEK).state == first


async def test_a_pinned_flyer_is_on_it(hass, pinned, no_provider, hass_client):  # noqa: F811
    _, pin, *_ = await pinned(picture=True)
    web = await hass_client()
    await _later(hass)
    before = await (await web.get(f"/api/image_proxy/{WEEK}")).read()
    await pin(day=(dt_util.now().date() + DAY).isoformat())
    await _later(hass, 700)
    after = await (await web.get(f"/api/image_proxy/{WEEK}")).read()
    assert _where_they_differ(before, after)[1] > 1400  # underneath the week


@pytest.mark.parametrize("more", [{}, {"picture": True, "on": False}])
async def test_there_is_none_until_it_is_switched_on(hass, screen, no_provider, more):  # noqa: F811
    await screen({**PICKED, **more})
    await _later(hass)
    assert hass.states.get(WEEK) is None


def test_a_name_with_nothing_in_it_does_not_break_it():
    board = _board([_event("\u200b", "10:00", "")], chores=[{"name": "", "items": [{"text": ""}]}])
    assert picture.draw(board)


async def test_yesterdays_picture_does_not_stay_up_for_one_broken_list(hass, screen, no_provider, monkeypatch):  # noqa: F811
    from custom_components.inglenook import board as boards

    await screen({**PICKED, "picture": True, "shopping": ["todo.gone"]})
    seen = []
    real = boards.async_board

    async def tomorrow(*given):
        now = await real(*given)
        days = [{**day, "date": f"2030-01-0{n + 1}"} for n, day in enumerate(now["days"])]
        seen.append(now["shopping"][0]["items"])
        return {**now, "days": days}

    entity = hass.data["image"].get_entity("image.inglenook_week")
    await entity._look()
    first = entity._board
    assert first and first["shopping"][0]["items"] == []  # better with a gap than not at all
    monkeypatch.setattr(boards, "async_board", tomorrow)
    await entity._look()
    assert entity._board["days"][0]["date"] == "2030-01-01" and seen == [None]
