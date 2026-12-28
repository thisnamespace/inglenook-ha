"""From a detector to the phones, through a real Home Assistant. No AI, ever."""
import asyncio
from datetime import timedelta

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from speakers import Clock, area, put_speakers_in
from test_questions import _setup_hidden

from custom_components.inglenook import detectors
from custom_components.inglenook.aloud import ALARM_SOUND
from custom_components.inglenook.const import CONF_CHILDREN, CONF_SAFETY, CONF_YOUNGER, DOMAIN
from custom_components.inglenook.safety import LEAVE_OUT, PHONES, SAY_ALOUD, SMOKE, TELL_FOR, WAKE_FOR, WATER

BOTH = ["mobile_app_mum", "mobile_app_dad"]
pytestmark = pytest.mark.usefixtures("no_provider")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(detectors, "_TRY_AGAIN", 0.02)
    monkeypatch.setattr(detectors, "_BETWEEN", 0.02)


class Phones:
    def __init__(self, hass):
        self.got, self.dead = [], set()
        for phone in BOTH:
            hass.services.async_register("notify", phone, self._take)

    async def _take(self, call):
        if call.service in self.dead:
            raise HomeAssistantError("no internet")
        self.got.append((call.service, call.data["title"], call.data["message"], "critical" in str(call.data["data"])))

    @property
    def said(self):
        return [message for _, _, message, _ in self.got]


def detector(hass, name, kind, room=None, state="off", domain="binary_sensor"):
    entity_id = f"{domain}.{name}"
    er.async_get(hass).async_get_or_create(domain, "test", name, suggested_object_id=name)
    if room:
        er.async_get(hass).async_update_entity(entity_id, area_id=area(hass, room))
    hass.states.async_set(entity_id, state, {"friendly_name": name.replace("_", " ").capitalize(), **({"device_class": kind} if kind else {})})
    return entity_id


def now(hass, entity_id, state):
    hass.states.async_set(entity_id, state, hass.states.get(entity_id).attributes)


async def until(check):
    for _ in range(300):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("It never happened")


@pytest.fixture
async def home(hass):
    async def start(*rooms, **settings):
        phones = Phones(hass)
        options = {CONF_SAFETY: {PHONES: BOTH, **settings}, CONF_CHILDREN: {CONF_YOUNGER: [area(hass, "Nursery")]}}
        await _setup_hidden(hass, options)
        there = await put_speakers_in(hass, *rooms) if rooms else {}
        return phones, there

    yield start
    if detectors.DETECTORS in hass.data:
        await hass.data[detectors.DETECTORS].async_stop()


async def test_smoke_reaches_both_phones_and_every_room(hass, home):
    phones, there = await home("Kitchen", "Nursery")
    smoke = detector(hass, "smoke_1", "smoke", "Kitchen")
    now(hass, smoke, "on")
    await until(lambda: len(phones.got) == 2 and all(len(s.played) == 3 for s in there.values()))
    assert sorted(phones.got) == [
        (phone, "Smoke alarm going off", "The smoke alarm in the Kitchen is going off. Go home or call home now.", True)
        for phone in sorted(BOTH)
    ]
    assert there["Kitchen"].words[0].startswith("The smoke alarm in the Kitchen is going off. Get everyone out now")
    assert there["Nursery"].words[0].startswith("The smoke alarm in the Kitchen is going off. Get out now, and shout")
    assert ALARM_SOUND in there["Kitchen"].played[0].preannounce_media_id
    now(hass, smoke, "off")
    await until(lambda: len(phones.got) == 4)
    assert phones.got[-1][2:] == ("The smoke alarm in the Kitchen has stopped.", False)


@pytest.mark.parametrize(
    "kind, title, said",
    [
        ("carbon_monoxide", "Carbon monoxide alarm going off", "The carbon monoxide alarm in the Hall is going off."),
        ("gas", "Gas alarm going off", "The gas alarm in the Hall is going off."),
        ("moisture", "Water leak", "The leak sensor in the Hall has found water."),
    ],
)
async def test_each_kind(hass, home, kind, title, said):
    phones, _ = await home()
    now(hass, detector(hass, "one", kind, "Hall"), "on")
    await until(lambda: len(phones.got) == 2)
    assert phones.got[0][1] == title and phones.got[0][2].startswith(said) and phones.got[0][3]


async def test_the_burglar_alarm_is_not_shouted_about(hass, home):
    phones, there = await home("Kitchen")
    panel = detector(hass, "house", None, state="armed_away", domain="alarm_control_panel")
    now(hass, panel, "pending")
    now(hass, panel, "triggered")
    await until(lambda: len(phones.got) == 2)
    assert phones.said[0] == "The burglar alarm is going off. Go home or call home now."
    await asyncio.sleep(0.05)
    assert there["Kitchen"].played == []
    now(hass, panel, "disarmed")
    await until(lambda: len(phones.got) == 4)


async def test_one_phone_that_cannot_be_reached_is_tried_again(hass, home):
    phones, _ = await home()
    phones.dead = {"mobile_app_dad"}
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: phones.got)
    assert phones.got[0][0] == "mobile_app_mum"
    phones.dead = set()
    await until(lambda: len(phones.got) == 2)
    assert phones.got[1][0] == "mobile_app_dad"


async def test_one_already_going_off_when_it_starts(hass, home):
    detector(hass, "one", "smoke", "Hall", state="on")
    phones, _ = await home()
    await until(lambda: len(phones.got) == 2)


async def test_one_that_drops_off_the_network_has_not_stopped(hass, home):
    phones, _ = await home()
    smoke = detector(hass, "one", "smoke", "Hall")
    now(hass, smoke, "on")
    await until(lambda: len(phones.got) == 2)
    now(hass, smoke, "unavailable")  # burnt, perhaps
    await asyncio.sleep(1.1)
    assert len(phones.got) == 2


async def test_one_that_comes_and_goes_tells_people_once(hass, home):
    phones, _ = await home()
    smoke = detector(hass, "one", "smoke", "Hall")
    for _ in range(3):
        now(hass, smoke, "on")
        await asyncio.sleep(1.1)
        now(hass, smoke, "off")
        await asyncio.sleep(1.1)
    assert phones.said.count("The smoke alarm in the Hall is going off. Go home or call home now.") == 2  # both phones, once


async def test_still_going(hass, home, monkeypatch):
    monkeypatch.setattr(detectors, "_REMIND", 1)
    phones, _ = await home()
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: "The smoke alarm in the Hall is still going off. Go home or call home now." in phones.said)


async def test_what_the_home_chooses(hass, home):
    tray = detector(hass, "tray", "moisture", "Utility")
    group = detector(hass, "all_smoke", "smoke")
    hass.states.async_set(group, "off", {"device_class": "smoke", "entity_id": ["binary_sensor.one"]})
    door, one = detector(hass, "door", "door", "Hall"), detector(hass, "one", "smoke", "Hall")
    gas, leak = detector(hass, "gas", "gas", "Hall"), detector(hass, "sink", "moisture", "Hall")
    phones, there = await home("Kitchen", **{WAKE_FOR: [SMOKE], TELL_FOR: [WATER], SAY_ALOUD: False, LEAVE_OUT: [tray]})
    for each in (tray, group, door, gas, one, leak):
        now(hass, each, "on")
    await until(lambda: len(phones.got) == 4)
    await asyncio.sleep(0.05)
    assert {(message, loud) for _, _, message, loud in phones.got} == {
        ("The smoke alarm in the Hall is going off. Go home or call home now.", True),
        ("The leak sensor in the Hall has found water.", False),
    }
    assert there["Kitchen"].played == []


async def test_a_detector_that_is_not_working(hass, home, monkeypatch):
    clock = Clock(monkeypatch)
    clock.at = dt_util.utcnow()
    phones, _ = await home()
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "1")})
    smoke, battery = detector(hass, "one", "smoke", "Hall"), detector(hass, "one_battery", None, domain="sensor")
    for each in (smoke, battery):
        er.async_get(hass).async_update_entity(each, device_id=device.id)
    hass.states.async_set(battery, "9", {"device_class": "battery"})
    gone = detector(hass, "two", "smoke", "Loft", state="unavailable")
    for minutes in (30, 60, 60):
        clock.tick(timedelta(minutes=minutes))
        async_fire_time_changed(hass, dt_util.utcnow())
        await asyncio.sleep(0.05)
        if minutes == 30:  # too soon to say about one that may only be restarting
            assert set(phones.said) == {"The smoke alarm in the Hall is low on battery."}
    assert sorted(set(phones.said)) == [
        "The smoke alarm in the Hall is low on battery.",
        "The smoke alarm in the Loft hasn't been heard from for a while.",
    ]
    assert len(phones.got) == 4 and not any(loud for *_, loud in phones.got)
    assert hass.states.get(gone).state == "unavailable"


async def test_it_works_when_the_rest_of_inglenook_has_stopped(hass, home):
    """A cloud voice stops everything else. Not this."""
    phones, _ = await home()
    there = await put_speakers_in(hass, "Kitchen", cloud=True)
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: len(phones.got) == 2 and there["Kitchen"].played)
    assert there["Kitchen"].words == []  # the sound, and no words through the cloud


async def test_the_test_button(hass, home):
    assert await async_setup_component(hass, "button", {})
    phones, _ = await home()
    button = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{hass.config_entries.async_entries(DOMAIN)[0].entry_id}-test-alert")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert len(phones.got) == 2 and phones.got[0][1] == "Test alert" and phones.got[0][3]
    phones.dead = {"mobile_app_dad"}
    with pytest.raises(HomeAssistantError, match="mobile_app_dad"):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)


async def test_no_phones_chosen(hass, home, caplog):
    phones, there = await home("Kitchen", **{PHONES: []})
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: there["Kitchen"].played)
    assert phones.got == [] and "no phone has been chosen" in caplog.text
