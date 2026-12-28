"""Coming home, through a real Home Assistant with real speaker entities."""
from datetime import datetime, timedelta

import pytest
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from speakers import Clock, area, put_speakers_in
from test_day import FakeCalendar
from test_detectors import detector
from test_questions import _setup_hidden

from custom_components.inglenook.const import CONF_ALOUD, CONF_CONTROLS, CONF_SCREEN, CONF_WELCOME
from custom_components.inglenook.controls import DAY, DEFAULT_CONTROLS

pytestmark = pytest.mark.usefixtures("no_provider")
DOOR = "binary_sensor.front_door"


@pytest.fixture
async def house(hass, monkeypatch):
    clock = Clock(monkeypatch)
    clock.move_to(datetime(2027, 1, 12, 17, 30, tzinfo=dt_util.get_default_time_zone()))

    async def start(hour=17, day=False, **more):
        clock.move_to(datetime(2027, 1, 12, hour, 30, tzinfo=dt_util.get_default_time_zone()))
        assert await async_setup_component(hass, "calendar", {})
        await hass.data["calendar"].async_add_entities([FakeCalendar("Dinners", "Fish pie")])
        detector(hass, "front_door", "door", "Hall")
        options = {
            CONF_ALOUD: {CONF_WELCOME: [DOOR]}, CONF_SCREEN: {"meals": ["calendar.dinners"]},
            CONF_CONTROLS: [*DEFAULT_CONTROLS, *([DAY] if day else [])],
        }
        await _setup_hidden(hass, options)
        there = await put_speakers_in(hass, "Hall", "Kitchen", **more)

        async def person(name, state, after=0):
            clock.tick(timedelta(minutes=after))
            hass.states.async_set(f"person.{name.lower()}", state, {"friendly_name": f"{name} Smith"}, timestamp=clock.at.timestamp())
            await hass.async_block_till_done(wait_background_tasks=True)

        async def door(after=0):
            clock.tick(timedelta(minutes=after))
            for state in ("off", "on"):
                hass.states.async_set(DOOR, state, {"device_class": "door"})
            await hass.async_block_till_done(wait_background_tasks=True)

        return there, person, door

    return start


async def test_somebody_comes_home(house):
    there, person, door = await house()
    await person("Sam", "not_home")
    await person("Sam", "home", after=60)
    assert there["Hall"].words == []  # still on the drive
    await door(after=2)
    assert there["Hall"].words == ["Good evening, Sam. Welcome home."]
    assert there["Kitchen"].words == []
    await door(after=2)
    assert len(there["Hall"].words) == 1


async def test_the_phone_notices_late(house):
    there, person, door = await house()
    await person("Sam", "Work")
    await door(after=60)
    assert there["Hall"].words == []
    await person("Sam", "home", after=1)
    assert there["Hall"].words == ["Good evening, Sam. Welcome home."]


async def test_together_and_what_is_for_dinner(house):
    there, person, door = await house(day=True)
    for name in ("Sam", "Ella"):
        await person(name, "not_home")
    await person("Sam", "home", after=60)
    await person("Ella", "home", after=1)
    await door()
    assert there["Hall"].words == ["Good evening, Sam and Ella. Welcome home. It's Fish pie tonight."]


@pytest.mark.parametrize(
    "steps",
    [
        [("door", 0)],  # a visitor
        [("home", 60)],  # nobody in the hall yet
        [("home", 5), ("door", 0)],  # a phone that lost its place
        [("home", 60), ("door", 20)],  # they've been in for a while
        [("home", 60), ("not_home", 1), ("door", 1)],  # only passing
    ],
)
async def test_when_nobody_is_greeted(house, steps):
    there, person, door = await house()
    await person("Sam", "home")
    await person("Sam", "not_home")
    for what, after in steps:
        await (door(after=after) if what == "door" else person("Sam", what, after=after))
    assert there["Hall"].words == []


async def test_a_restart_is_not_coming_home(hass, house):
    there, person, door = await house(hour=12)
    await person("Sam", "unavailable")
    await person("Sam", "home", after=60)
    await door()
    hass.states.async_set(DOOR, "unavailable", {"device_class": "door"})
    await person("Ella", "not_home")
    await person("Ella", "home", after=60)
    hass.states.async_set(DOOR, "on", {"device_class": "door"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert there["Hall"].words == []


async def test_popping_out_again(house):
    there, person, door = await house(hour=12)
    await person("Sam", "not_home")
    for _ in range(2):
        await person("Sam", "home", after=20)
        await door()
        await person("Sam", "not_home", after=5)
    assert len(there["Hall"].words) == 1


async def test_not_late_at_night(house):
    there, person, door = await house(hour=21)
    await person("Sam", "not_home")
    await person("Sam", "home", after=60)
    await door()
    assert there["Hall"].words == []


async def test_not_while_there_is_a_code_to_type(hass, house):
    there, person, door = await house()
    await person("Sam", "not_home")
    hass.states.async_set("alarm_control_panel.house", "pending")
    await person("Sam", "home", after=60)
    await door()
    assert there["Hall"].words == []


async def test_not_through_a_cloud_voice(hass, house):
    there, person, door = await house(cloud=True)
    await person("Sam", "not_home")
    await person("Sam", "home", after=60)
    await door()
    assert there["Hall"].played == []
    assert area(hass, "Hall")


async def test_a_stop_on_the_way_home_still_counts_as_away(house):
    there, person, door = await house()
    await person("Sam", "home")
    await person("Sam", "Work", after=1)
    await person("Sam", "not_home", after=60)
    await person("Sam", "home", after=6)
    await door(after=1)
    assert there["Hall"].words == ["Good evening, Sam. Welcome home."]


async def test_a_busy_speaker_says_it_a_moment_later(hass, house):
    there, person, door = await house()
    await person("Sam", "not_home")
    await person("Sam", "home", after=60)
    before = hass.states.get(there["Hall"].entity_id)
    hass.states.async_set(there["Hall"].entity_id, "listening", before.attributes)
    await door(after=1)
    assert there["Hall"].words == []
    hass.states.async_set(there["Hall"].entity_id, "idle", before.attributes)
    await door(after=1)
    assert there["Hall"].words == ["Good evening, Sam. Welcome home."]
