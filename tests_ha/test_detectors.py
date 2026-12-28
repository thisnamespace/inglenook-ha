"""From a detector to the phones, through a real Home Assistant. No AI, ever."""
import asyncio
from datetime import timedelta

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from speakers import Clock, area, put_speakers_in
from test_questions import _setup_hidden

from custom_components.inglenook import alerts, detectors
from custom_components.inglenook.aloud import ALARM_SOUND
from custom_components.inglenook.const import CONF_CHILDREN, CONF_SAFETY, CONF_YOUNGER, DOMAIN
from custom_components.inglenook.safety import LEAVE_OUT, PHONES, SAY_ALOUD, SMOKE, TELL_FOR, WAKE_FOR, WATER

BOTH = ["mobile_app_mum", "mobile_app_dad"]
GOING = "The smoke alarm in the Hall is going off. Go home or call home now."
pytestmark = pytest.mark.usefixtures("no_provider")


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(alerts, "TRY_AGAIN", 0.02)
    monkeypatch.setattr(detectors, "_CALM", 1)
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
    await asyncio.sleep(1.5)
    assert len(phones.got) == 2


async def test_one_that_comes_and_goes_tells_people_once(hass, home):
    phones, _ = await home()
    smoke = detector(hass, "one", "smoke", "Hall")
    for _ in range(6):
        now(hass, smoke, "on")
        await asyncio.sleep(0.2)
        now(hass, smoke, "off")
        await asyncio.sleep(0.2)
    assert phones.said == [GOING] * 2  # both phones once, and not told it was over


async def test_one_that_starts_again_is_always_told(hass, home):
    """It was once ignored for five minutes after stopping, and then for good."""
    phones, _ = await home()
    smoke = detector(hass, "one", "smoke", "Hall")
    for time in (1, 2, 3):
        now(hass, smoke, "on")
        await until(lambda: phones.said.count(GOING) == 2 * time)  # noqa: B023
        now(hass, smoke, "off")
        await until(lambda: phones.said.count("The smoke alarm in the Hall has stopped.") == 2 * time)  # noqa: B023


async def test_a_phone_that_says_seen_is_not_told_again(hass, home, monkeypatch):
    monkeypatch.setattr(detectors, "_AGAIN", 1)
    phones, _ = await home()
    smoke = detector(hass, "one", "smoke", "Hall")
    now(hass, smoke, "on")
    still = "The smoke alarm in the Hall is still going off. Go home or call home now."
    await until(lambda: still in phones.said)
    hass.bus.async_fire("mobile_app_notification_action", {"action": f"INGLENOOK_SEEN_{smoke}"})
    await asyncio.sleep(0.1)
    told = len(phones.got)
    await asyncio.sleep(2.2)
    assert len(phones.got) == told


async def test_a_night_volume_is_too_quiet_for_smoke(hass, home):
    phones, there = await home("Kitchen")
    speaker = er.async_get(hass).async_get(there["Kitchen"].entity_id)
    player = er.async_get(hass).async_get_or_create("media_player", "homevoice", "p", device_id=speaker.device_id).entity_id
    hass.states.async_set(player, "idle", {"volume_level": 0.1, "supported_features": 4})
    levels = []

    async def volume_set(call):
        levels.append(call.data["volume_level"])

    hass.services.async_register("media_player", "volume_set", volume_set)
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: len(levels) >= 2)
    assert levels[:2] == [0.8, 0.1]  # up for the warning, then back


async def test_they_are_watched_even_if_the_rest_will_not_start(hass, home, monkeypatch):
    phones, _ = await home()
    entry = hass.config_entries.async_entries(DOMAIN)[0]

    async def breaks(*_):
        raise RuntimeError("no screen today")

    monkeypatch.setattr("custom_components.inglenook.board.async_open_screen", breaks)
    assert not await hass.config_entries.async_reload(entry.entry_id)
    now(hass, detector(hass, "one", "smoke", "Hall"), "on")
    await until(lambda: phones.said.count(GOING) == 2)
    watching = hass.data[detectors.DETECTORS]
    await hass.config_entries.async_remove(entry.entry_id)
    assert detectors.DETECTORS not in hass.data and not watching._stops


async def test_a_heat_alarm_counts(hass, home):
    phones, _ = await home()
    now(hass, detector(hass, "one", "heat", "Kitchen"), "on")
    await until(lambda: phones.got)
    assert phones.got[0][1:3] == ("Heat alarm going off", "The heat alarm in the Kitchen is going off. Go home or call home now.")


async def test_the_owner_is_told_when_nobody_would_be(hass, home):
    issues = ir.async_get(hass)
    await home(**{PHONES: []})
    assert issues.async_get_issue(DOMAIN, "no_phones")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    for chosen, wrong in ((["mobile_app_old"], "phone_gone"), (BOTH, None)):
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_SAFETY: {PHONES: chosen}})
        await hass.async_block_till_done()
        assert {i for i in ("no_phones", "phone_gone") if issues.async_get_issue(DOMAIN, i)} == ({wrong} if wrong else set())
    assert "mobile_app_old" not in str(issues.issues.get((DOMAIN, "phone_gone")))


@pytest.mark.parametrize("answer, told", [(201, 1), (500, 6), (429, 6)])
async def test_a_push_that_is_turned_away_is_noticed(hass, aioclient_mock, answer, told, no_provider):
    """Home Assistant's own app code, which logs a refused push and calls it sent."""
    aioclient_mock.post("https://push.test/send", status=answer, json={"errorMessage": "no"} if answer == 500 else {})
    entry = MockConfigEntry(
        domain="mobile_app", title="Sam's phone",
        data={
            "app_data": {"push_token": "x", "push_url": "https://push.test/send"}, "app_id": "a", "app_name": "a", "app_version": "1",
            "device_id": "d", "device_name": "Sams", "manufacturer": "Other", "model": "m", "os_name": "o", "os_version": "1",
            "supports_encryption": False, "user_id": "u", "webhook_id": "w",
        },
    )
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "mobile_app", {})
    await hass.async_block_till_done()
    assert hass.services.has_service("notify", "mobile_app_sams")
    assert await alerts.async_tell(hass, "mobile_app_sams", "T", "M", alerts.LOUD) is (answer == 201)
    before = aioclient_mock.call_count
    await alerts.async_keep_telling(hass, "mobile_app_sams", "T", "M", alerts.LOUD)
    assert aioclient_mock.call_count - before == told


async def test_an_emergency_somebody_calls_out_is_tried_again_too(hass, home):
    phones = Phones(hass)
    phones.dead = set(BOTH)
    say, _ = await _setup_hidden(hass, {CONF_SAFETY: {PHONES: BOTH}})
    assert "I couldn't get an alert to the adults at home" in await say("she's not breathing")
    phones.dead = set()
    await until(lambda: len(phones.got) == 2)


async def test_still_going(hass, home, monkeypatch):
    monkeypatch.setattr(detectors, "_AGAIN", 1)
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
