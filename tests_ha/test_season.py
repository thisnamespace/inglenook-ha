"""The board under a picture that goes with the week, through a real Home Assistant.
Everything here is invented."""
from datetime import date, timedelta
from io import BytesIO

import pytest
from homeassistant.components.calendar import CalendarEvent
from homeassistant.util import dt as dt_util
from PIL import Image
from test_day import FakeCalendar, home  # noqa: F401  (a fixture)
from test_picture import WEEK, _board, _event, _later
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import picture
from custom_components.inglenook.season import KINDS, theme

SEASON = {**PICKED, "look": "season"}


class Birthdays(FakeCalendar):
    async def async_get_events(self, hass, start_date, end_date):
        day = dt_util.as_local(start_date).date() + timedelta(days=2)
        return [CalendarEvent(start=day, end=day + timedelta(days=1), summary=title) for title in self._titles]


async def test_a_corkboard_unless_the_owner_picks_the_other(screen, no_provider):  # noqa: F811
    ask, *_ = await screen()
    assert (await ask())["result"]["look"] is None


async def test_a_birthday_changes_the_picture(hass, screen, no_provider):  # noqa: F811
    ask, *_ = await screen({**SEASON, "calendars": ["calendar.family", "calendar.birthdays"], "special_days": ["birthday"]})
    await hass.data["calendar"].async_add_entities([Birthdays("Birthdays", "Pip's 5th birthday")])
    look = (await ask())["result"]["look"]
    in_two_days = (dt_util.now().date() + timedelta(days=2)).isoformat()
    assert look["party"] and look["title"] == "Pip\u2019s birthday week"
    assert look["days"] == {in_two_days: {"kind": "birthday", "name": "Pip\u2019s birthday"}}
    assert "5th" not in str(look)


async def test_a_calendar_that_isnt_on_the_screen_changes_nothing(hass, screen, no_provider):  # noqa: F811
    """So nothing gets out by way of the picture."""
    ask, *_ = await screen({**SEASON, "special_days": ["birthday"]})
    await hass.data["calendar"].async_add_entities([Birthdays("Birthdays", "Pip's birthday")])
    look = (await ask())["result"]["look"]
    assert (look["party"], look["title"], look["days"]) == (False, "This week", {})


@pytest.mark.parametrize("latitude, scene", [(51.5, "summer"), (-33.9, "winter")])
async def test_the_season_goes_by_where_home_is(hass, screen, freezer, latitude, scene, no_provider):  # noqa: F811
    ask, *_ = await screen(SEASON)
    hass.config.latitude = latitude
    now = dt_util.now()
    freezer.move_to(now.replace(year=now.year + 1, month=7, day=6))
    hass.config.latitude = latitude
    from custom_components.inglenook import board

    entry = hass.config_entries.async_entries("inglenook")[0]
    assert (await board.async_board(hass, entry))["look"]["scene"] == scene


async def test_the_picture_for_a_tv_has_it_too(hass, screen, hass_client, no_provider):  # noqa: F811
    await screen({**SEASON, "picture": True})
    await _later(hass)
    raw = await (await (await hass_client()).get(f"/api/image_proxy/{WEEK}")).read()
    plain = Image.open(BytesIO(raw)).convert("RGB")
    assert plain.size == (3840, 2160) and plain.getpixel((60, 1500)) == pytest.approx((248, 250, 251), abs=4)  # not cork


def _look(first=date(2027, 1, 11), **more):
    return {"scene": "winter", "party": False, "title": "This week", "days": {}, **more}


@pytest.mark.parametrize("first, party", [(date(2027, 1, 11), True), (date(2027, 3, 22), False), (date(2027, 6, 7), True), (date(2027, 10, 28), False), (date(2027, 12, 20), False), (date(2027, 4, 5), False)])
def test_every_scene_can_be_drawn(first, party):
    board = _board([_event("Swimming")], ["Fish pie"], look={**theme(first, {}, country="GB"), "party": party})
    assert Image.open(BytesIO(picture.draw(board))).size == (3840, 2160)


@pytest.mark.parametrize("more", [
    {"events": [_event("x" * 200, None, "y" * 200)] * 30, "meals": ["z" * 300] * 5},
    {"events": [_event("\U0001f389\U0001f389"), _event("Дентист")]},
    {"chores": [{"name": "", "items": [{"text": "a " * 90}] * 40}] * 6},
    {"has_meals": False, "chores": [{"name": "Chores", "items": []}]},
])
def test_nothing_in_a_calendar_can_break_this_one(more):
    marks = {f"2027-01-{11 + number}": {"kind": kind, "name": "n" * 60} for number, kind in enumerate(KINDS)}
    board = _board(**more, look=_look(party=True, title="t" * 90, days=marks))
    assert Image.open(BytesIO(picture.draw(board))).size == (3840, 2160)
