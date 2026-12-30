"""Working the home from a grown-up's linked phone, through a real Home Assistant with real
entities. What somebody might try comes first. Everyone and everything here is invented."""
import ast
import asyncio
import base64
import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.components import conversation
from homeassistant.components.alarm_control_panel import AlarmControlPanelEntity, AlarmControlPanelEntityFeature as AlarmCan, AlarmControlPanelState as Alarm_, CodeFormat
from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.components.cover import CoverEntity, CoverEntityFeature
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.components.lock import LockEntity
from homeassistant.components.media_player import MediaPlayerDeviceClass, MediaPlayerEntity, MediaPlayerEntityFeature as Can, MediaPlayerState
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed, async_mock_service
from guest_house import Thermostat
from speakers import Clock

from custom_components.inglenook import home_acts, home_control
from custom_components.inglenook.const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN, CONF_CONTROLS, CONF_PHONES, CONF_PHONES_WHO_COUNTS, CONF_SCENES, DOMAIN
from custom_components.inglenook.controls import CONTROLS
from custom_components.inglenook.home_control import Control, choices
from custom_components.inglenook.home_link import ALARM, AUTOMATIONS, BLIND, GARAGE, HEATING, LIGHT, LOCK, MUSIC, PLAIN, SCENE, May, Phone, Refused
from custom_components.inglenook.place_rule import ROOM_REFUSAL

pytestmark = pytest.mark.usefixtures("no_provider")
FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
DOORS = frozenset({"lock.front_door", "cover.garage_door", "cover.side_gate", "alarm_control_panel.alarm"})
SAM = Phone("phone-sam", "Sam's iPhone", "person.sam", child=False, linked=True, may=May(PLAIN | {AUTOMATIONS}, DOORS))


@pytest.fixture
def expected_lingering_timers():
    return True


# --- an invented home -------------------------------------------------------

class _Thing:
    _attr_should_poll = False
    slow, broken, deaf = 0.0, False, False

    def _set_up(self, name, **attrs):
        self._attr_name = self._attr_unique_id = name
        self.did = []
        for each, value in attrs.items():
            setattr(self, f"_attr_{each}", value)

    async def _told(self, what):
        self.did.append(what)
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.broken:
            raise RuntimeError("not today")
        return not self.deaf

    def now(self, **attrs):
        for each, value in attrs.items():
            setattr(self, f"_attr_{each}", value)
        self.async_write_ha_state()


class Lamp(_Thing, LightEntity):
    def __init__(self, name, **attrs):
        self._set_up(name, **{"is_on": False, "color_mode": ColorMode.RGB, "supported_color_modes": {ColorMode.RGB}, **attrs})

    async def async_turn_on(self, brightness=None, rgb_color=None, **_):
        if await self._told(("on", brightness, rgb_color)):
            self.now(is_on=True, brightness=brightness or 255, rgb_color=rgb_color or (255, 255, 255))

    async def async_turn_off(self, **_):
        if await self._told("off"):
            self.now(is_on=False)


class Cover(_Thing, CoverEntity):
    moving = False  # never gets there

    def __init__(self, name, kind, **attrs):
        self._set_up(name, **{"device_class": kind, "is_closed": True, "current_cover_position": 0, "supported_features": CoverEntityFeature(15), **attrs})

    async def _go(self, what, to):
        if await self._told(what):
            self.now(is_opening=self.moving and to > 0, is_closing=self.moving and to == 0, **({} if self.moving else {"current_cover_position": to, "is_closed": to == 0}))

    async def async_open_cover(self, **_):
        await self._go("open", 100)

    async def async_close_cover(self, **_):
        await self._go("close", 0)

    async def async_set_cover_position(self, position, **_):
        await self._go(("position", position), position)

    async def async_stop_cover(self, **_):
        await self._told("stop")


class Lock(_Thing, LockEntity):
    def __init__(self, name, **attrs):
        self._set_up(name, **{"is_locked": True, **attrs})
        self.ends = {}

    async def async_lock(self, **more):
        if await self._told(("lock", more.get("code"))):
            self.now(**(self.ends or {"is_locked": True}))

    async def async_unlock(self, **more):
        if await self._told(("unlock", more.get("code"))):
            self.now(**(self.ends or {"is_locked": False}))


class Alarm(_Thing, AlarmControlPanelEntity):
    def __init__(self, name="Alarm", **attrs):
        self._set_up(name, **{
            "alarm_state": Alarm_.DISARMED, "code_format": CodeFormat.NUMBER, "code_arm_required": False,
            "supported_features": AlarmCan.ARM_HOME | AlarmCan.ARM_AWAY, **attrs})
        self.ends = None

    async def _go(self, what, code, to):
        if await self._told((what, code)):
            self.now(alarm_state=self.ends or to)

    async def async_alarm_disarm(self, code=None):
        await self._go("disarm", code, Alarm_.DISARMED)

    async def async_alarm_arm_home(self, code=None):
        await self._go("home", code, Alarm_.ARMED_HOME)

    async def async_alarm_arm_away(self, code=None):
        await self._go("away", code, Alarm_.ARMED_AWAY)


class Speaker(_Thing, MediaPlayerEntity):
    def __init__(self, name, kind=MediaPlayerDeviceClass.SPEAKER, **attrs):
        self._set_up(name, **{"device_class": kind, "state": MediaPlayerState.PAUSED, "volume_level": 0.2, "supported_features": Can.PLAY | Can.PAUSE | Can.NEXT_TRACK | Can.VOLUME_SET, **attrs})

    async def async_media_play(self):
        if await self._told("play"):
            self.now(state=MediaPlayerState.PLAYING)

    async def async_media_pause(self):
        if await self._told("pause"):
            self.now(state=MediaPlayerState.PAUSED)

    async def async_media_next_track(self):
        await self._told("next")

    async def async_set_volume_level(self, volume):
        if await self._told(volume):
            self.now(volume_level=volume)


class Plug(_Thing, SwitchEntity):
    def __init__(self, name):
        self._set_up(name, is_on=False)

    async def async_turn_on(self, **_):
        await self._told("on")


async def add(hass, domain, room, *made):
    assert await async_setup_component(hass, domain, {})
    await hass.data[DATA_INSTANCES][domain].async_add_entities(list(made))
    for each in made:
        er.async_get(hass).async_update_entity(each.entity_id, area_id=ar.async_get(hass).async_get_or_create(room).id)
    await hass.async_block_till_done()


async def scenes(hass, **what):
    assert await async_setup_component(hass, "scene", {"scene": [
        {"name": name.replace("_", " ").capitalize(), "entities": dict.fromkeys(entities, "on")} for name, entities in what.items()]})
    await hass.async_block_till_done()


@pytest.fixture
async def house(hass, monkeypatch):
    """One of everything, and Sam's phone."""
    monkeypatch.setattr(home_control, "ANSWER_WITHIN", 0.4)
    assert await async_setup_component(hass, "homeassistant", {})
    made = SimpleNamespace(
        lamp=Lamp("Lamp"), blind=Cover("Blind", "blind"), garage=Cover("Garage door", "garage"), gate=Cover("Side gate", "gate"),
        lock=Lock("Front door"), alarm=Alarm(), hall=Thermostat("Hall", to=18.0), speaker=Speaker("Speaker"), tv=Speaker("TV", MediaPlayerDeviceClass.TV), plug=Plug("Garage relay"),
        shutter=Cover("Shutter", "shutter"), window=Cover("Roof window", "window"), damper=Cover("Vent", "damper"), mystery=Cover("Mystery", None),
    )
    await add(hass, "light", "Lounge", made.lamp)
    await add(hass, "cover", "Lounge", made.blind, made.shutter, made.window, made.damper, made.mystery)
    await add(hass, "cover", "Garage", made.garage, made.gate)
    await add(hass, "lock", "Hall", made.lock)
    await add(hass, "alarm_control_panel", "Hall", made.alarm)
    er.async_get(hass).async_update_entity_options("alarm_control_panel.alarm", "alarm_control_panel", {"default_code": "4321"})
    await add(hass, "climate", "Hall", made.hall)
    await add(hass, "media_player", "Lounge", made.speaker, made.tv)
    await add(hass, "switch", "Garage", made.plug)
    controls = []

    async def start(phones=(SAM,), entry=None, **options):
        if controls:  # as when Home Assistant starts again, or the settings change
            await controls[-1].async_close()
        entry = entry or (None if options else getattr(made, "entry", None)) or MockConfigEntry(domain=DOMAIN, options={CONF_CLIMATE_MIN: 16, CONF_CLIMATE_MAX: 21, **options})
        control = Control(hass, entry)
        controls.append(control)
        await control.async_load()
        await control.phones_changed(phones)
        await hass.async_block_till_done()
        made.entry, made.control = entry, control
        return control

    made.start = start
    await start()

    async def ask(kind, body=None, phone=SAM):
        return await made.control.answer(phone, kind, body if body is not None else {})

    async def do(*changes, phone=SAM):
        done = await ask("control", {"do": [dict(zip(("thing", "act", "to"), each, strict=False)) for each in changes]}, phone)
        return done["results"]

    async def ready(thing="lock.front_door", act="unlock", phone=SAM):
        return (await ask("ready", {"thing": thing, "act": act}, phone))["pass"]

    async def secure(given, thing="lock.front_door", act="unlock", phone=SAM, **more):
        done = await ask("secure", {"thing": thing, "act": act, "pass": given, "checked": "biometric", "checked_at": "2026-12-30T18:05:02Z", **more}, phone)
        (result,) = done["results"]
        assert result["thing"] == thing
        return result

    made.ask, made.do, made.ready, made.secure = ask, do, ready, secure
    yield made
    for control in controls:
        await control.async_close()


def untouched(house):
    return not any(each.did for each in (house.lock, house.garage, house.gate, house.alarm, house.plug))


async def refused(asking, error="not_allowed"):
    with pytest.raises(Refused) as why:
        await asking
    assert why.value.error == error


def made(*do, id="6f1d2c3b-0a9e-4d5c-8b7a-112233445566", paused=False, **when):  # noqa: A002
    when = when or {"type": "time", "at": "07:00"}
    return {"id": id, "when": {"days": [], **when}, "do": [dict(zip(("thing", "act", "to"), each, strict=False)) for each in do], "paused": paused}


async def keep(house, automation, phone=SAM):
    return (await house.ask("automations", {"act": "add", "automation": automation}, phone))["automations"]


async def kept(house, phone=SAM):
    return (await house.ask("automations", {"act": "list"}, phone))["automations"]


# --- who may ask at all -----------------------------------------------------

NOBODY = {
    "a child": replace(SAM, child=True), "not yet said yes to": replace(SAM, linked=False), "nothing ticked": replace(SAM, may=May()),
    "only automations": replace(SAM, may=May(frozenset({AUTOMATIONS}))), "neither known": Phone("x", "x", "x", may=SAM.may),
}


@pytest.mark.parametrize("who", NOBODY)
async def test_a_phone_that_may_work_nothing(house, who):
    phone = NOBODY[who]
    given = await house.ready()
    assert await house.ask("things", phone=phone) == {"on": False}
    for kind, body in (
        ("control", {"do": [{"thing": "light.lamp", "act": "on"}]}), ("ready", {"thing": "lock.front_door", "act": "unlock"}),
        ("secure", {"thing": "lock.front_door", "act": "unlock", "pass": given, "checked": "biometric", "checked_at": "x"}),
        ("automations", {"act": "list"}), ("automations", {"act": "add", "automation": made(("light.lamp", "on"))}), ("something", {}),
    ):
        await refused(house.ask(kind, body, phone))
    assert untouched(house) and house.lamp.did == []
    if phone.id == SAM.id:  # tried once by that phone, whatever it was at the time
        assert (await house.secure(given))["why"] == "expired"


async def test_a_phone_does_only_what_was_ticked_for_it(house):
    jo = replace(SAM, id="jo", may=May(frozenset({LIGHT}), frozenset({"cover.garage_door"})))
    assert {each["id"] for each in (await house.ask("things", phone=jo))["things"]} == {"light.lamp", "cover.garage_door"}
    results = await house.do(("light.lamp", "on"), ("climate.hall", "temperature", "20"), ("media_player.speaker", "play"), phone=jo)
    assert [each.get("why") for each in results] == [None, "not_allowed", "not_allowed"]
    for thing, act in (("lock.front_door", "unlock"), ("cover.side_gate", "open"), ("alarm_control_panel.alarm", "disarm")):
        await refused(house.ready(thing, act, jo))
    await refused(house.ask("automations", {"act": "list"}, jo))
    assert untouched(house)


# --- a door sent as something else ------------------------------------------

async def test_a_lock_sent_as_a_plain_change(house):
    asked = [(thing, act) for thing in sorted(DOORS) for act in ("unlock", "lock", "open", "close", "disarm", "arm_home", "on", "off", "stop", "position", "start")]
    for start in range(0, len(asked), 40):
        assert all(each == {"thing": each["thing"], "ok": False, "why": "not_allowed"} for each in await house.do(*asked[start:start + 40]))
    assert untouched(house)


@pytest.mark.parametrize("thing", [
    "switch.garage_relay", "cover.shutter", "cover.roof_window", "cover.vent", "cover.mystery", "media_player.tv", "light.not_there", "all", "", "light.lamp,lock.front_door",
    "light.lamp\n", "LIGHT.LAMP", "light", "lock.*", "script.open_up", "automation.open_up", "camera.porch", "x" * 5000, "{{ states('lock.front_door') }}",
])
async def test_things_no_phone_may_work(hass, house, thing):
    hass.states.async_set("camera.porch", "idle")
    hass.states.async_set("script.open_up", "off")
    hass.states.async_set("automation.open_up", "on")
    for act in ("on", "open", "start", "play", "unlock"):
        (result,) = await house.do((thing, act))
        assert (result["ok"], result["why"]) == (False, "not_allowed")
        await refused(house.ready(thing, act))
    listed = {each["id"] for each in (await house.ask("things"))["things"]}
    assert thing not in listed and untouched(house)
    everything = SAM.may.things | {thing}
    assert thing not in {each["id"] for each in (await house.ask("things", phone=replace(SAM, may=May(SAM.may.kinds, everything))))["things"]}


@pytest.mark.parametrize("says", ["entity_id", "group_entities"])  # by who made the group
@pytest.mark.parametrize("inside", ["lock.front_door", "cover.garage_door", "switch.garage_relay", "script.open_up", "light.gone"])
async def test_a_lock_hidden_in_a_group(hass, house, says, inside):
    """And in a group in a group, and in a group of locks that's ticked."""
    await add(hass, "light", "Lounge", Lamp("Inner", extra_state_attributes={says: ["light.lamp", inside]}), Lamp("Outer", extra_state_attributes={says: ["light.inner"]}))
    await add(hass, "cover", "Lounge", Cover("All blinds", "blind", extra_state_attributes={says: ["cover.blind", inside]}))
    await add(hass, "lock", "Hall", Lock("All locks", extra_state_attributes={says: ["lock.front_door", "cover.garage_door"]}))
    phone = replace(SAM, may=May(SAM.may.kinds, SAM.may.things | {"lock.all_locks"}))
    results = await house.do(("light.inner", "on"), ("light.outer", "on"), ("cover.all_blinds", "open"), phone=phone)
    assert [each["why"] for each in results] == ["not_allowed"] * 3
    await refused(house.ready("lock.all_locks", "unlock", phone))
    assert not {"light.inner", "light.outer", "cover.all_blinds", "lock.all_locks"} & {each["id"] for each in (await house.ask("things", phone=phone))["things"]}
    assert "lock.all_locks" not in {each for each, _, _ in choices(hass)}


async def test_a_group_that_is_in_itself(hass, house):
    await add(hass, "light", "Lounge", Lamp("Round", extra_state_attributes={"entity_id": ["light.round"]}))
    (result,) = await house.do(("light.round", "on"))
    assert result["why"] == "not_allowed"


async def test_a_lock_hidden_in_a_scene(hass, house):
    await add(hass, "light", "Lounge", Lamp("All in", extra_state_attributes={"entity_id": ["light.lamp", "lock.front_door"]}))
    await scenes(
        hass, film=["light.lamp", "media_player.speaker", "cover.blind"], leaving=["light.lamp", "lock.front_door"], arriving=["cover.garage_door"],
        sneaky=["light.all_in"], warm=["climate.hall"], relay=["switch.garage_relay"], telly=["media_player.tv"], gone=["light.gone"], shutters=["cover.shutter"],
    )
    hass.states.async_set("scene.wont_say", "x", {"friendly_name": "Wont say"})
    hass.states.async_set("scene.odd", "x", {"friendly_name": "Odd", "entity_id": "lock.front_door"})
    assert {each["id"] for each in (await house.ask("things"))["things"] if each["kind"] == SCENE} == {"scene.film", "scene.warm", "scene.telly"}
    ran = async_mock_service(hass, "scene", "turn_on")
    for name in ("leaving", "arriving", "sneaky", "relay", "gone", "shutters", "wont_say", "odd"):
        (result,) = await house.do((f"scene.{name}", "start"))
        assert result["why"] == "not_allowed", name
    assert ran == []
    (result,) = await house.do(("scene.film", "start"))
    assert result["ok"] and [each.data["entity_id"] for each in ran] == [["scene.film"]] or ran[0].data["entity_id"] == "scene.film"


async def test_a_scene_that_is_changed_to_have_a_lock_in_it(hass, house):
    hass.states.async_set("scene.film", "x", {"friendly_name": "Film", "entity_id": ["light.lamp"]})
    ran = async_mock_service(hass, "scene", "turn_on")
    assert (await house.do(("scene.film", "start")))[0]["ok"]
    await keep(house, made(("scene.film", "start")))
    hass.states.async_set("scene.film", "x", {"friendly_name": "Film", "entity_id": ["light.lamp", "lock.front_door"]})
    assert (await house.do(("scene.film", "start")))[0]["why"] == "not_allowed"
    assert (await kept(house))[0]["paused"] and len(ran) == 1


async def test_a_voice_in_a_room_has_scenes_looked_into_the_same_way(hass, house):
    """And still can't run one that moves a blind."""
    from custom_components.inglenook.scenes import unsafe_scenes

    await add(hass, "light", "Lounge", Lamp("All in", extra_state_attributes={"entity_id": ["light.lamp", "lock.front_door"]}), Lamp("Both", extra_state_attributes={"group_entities": ["light.lamp"]}))
    await scenes(hass, fine=["light.both", "media_player.tv"], sneaky=["light.all_in"], blinds=["light.lamp", "cover.blind"])
    every = ["scene.fine", "scene.sneaky", "scene.blinds", "scene.gone"]
    assert unsafe_scenes(hass, every) == ["scene.sneaky", "scene.gone"]


# --- a pass -----------------------------------------------------------------

async def test_a_door_opens_with_a_pass_and_once(house):
    given = await house.ready()
    assert len(base64.urlsafe_b64decode(given + "=")) == 32 and house.lock.did == []
    result = await house.secure(given)
    assert result["ok"] is True and result["state"] == {"secure": False} and result["at"].endswith("Z")
    assert (await house.secure(given))["why"] == "expired"
    assert house.lock.did == [("unlock", None)]


@pytest.mark.parametrize("wrong", [
    {"thing": "cover.garage_door", "act": "open"}, {"act": "lock"}, {"phone": replace(SAM, id="phone-jo", name="Jo's phone")}, {"given": "A" * 43}, {"given": None}, {"given": {"$ne": ""}},
])
async def test_a_pass_for_another_door_act_or_phone(house, wrong):
    given = await house.ready()
    phone = wrong.get("phone", SAM)
    assert (await house.secure(wrong.pop("given", given), **wrong))["why"] == "expired"
    if phone is SAM:  # and the right one is used up as well
        assert (await house.secure(given))["why"] == "expired"
    assert untouched(house)


@pytest.mark.parametrize("wrong", [{"checked": "passcode"}, {"checked": None}, {"checked": True}, {"checked": ["biometric"]}, {"checked_at": None}, {"checked_at": 5}])
async def test_only_after_face_id(house, wrong):
    given = await house.ready()
    assert (await house.secure(given, **wrong))["why"] == "not_allowed"
    assert (await house.secure(given))["why"] == "expired"
    assert untouched(house)


async def test_a_message_with_no_thing_in_it_uses_it_up_too(house):
    given = await house.ready()
    for body in ({}, {"thing": ["lock.front_door"], "act": "unlock", "pass": given}):
        await refused(house.ask("secure", body), "bad_message")
    assert (await house.secure(given))["why"] == "expired" and untouched(house)


async def test_late_is_too_late(hass, house, monkeypatch):
    given = await house.ready()
    now = hass.loop.time()
    monkeypatch.setattr(hass.loop, "time", lambda: now + 15)
    result = await house.secure(given)
    monkeypatch.undo()
    assert result["why"] == "expired" and untouched(house)


async def test_two_at_once_open_it_once(house):
    house.lock.slow = 0.05
    given = await house.ready()
    results = await asyncio.gather(*(house.secure(given) for _ in range(5)))
    assert sorted(each.get("why", "done") for each in results) == ["done", *["expired"] * 4]
    assert len(house.lock.did) == 1


async def test_unticked_between_asking_and_opening(house):
    given = await house.ready()
    less = replace(SAM, may=May(SAM.may.kinds, DOORS - {"lock.front_door"}))
    await house.control.phones_changed([less])
    assert (await house.secure(given, phone=less))["why"] == "not_allowed"
    given = await house.ready("cover.garage_door", "open", less)
    await house.control.phones_changed([SAM])  # and ticked again doesn't bring one back
    assert (await house.secure(given, "cover.garage_door", "open"))["why"] == "expired"
    assert untouched(house)


async def test_something_that_turns_into_something_else_in_between(house):
    """From a gate to a blind, and back again as another door."""
    given = await house.ready("cover.garage_door", "open")
    house.garage.now(device_class="blind")
    assert (await house.secure(given, "cover.garage_door", "open"))["why"] == "not_allowed"
    house.garage.now(device_class=None)
    await refused(house.ready("cover.garage_door", "open"))
    assert house.garage.did == []


async def test_a_blind_that_turns_into_a_door(house):
    assert (await house.do(("cover.blind", "open")))[0]["ok"]
    await keep(house, made(("cover.blind", "close")))
    house.blind.now(device_class="garage")
    (result,) = await house.do(("cover.blind", "close"))
    assert result["why"] == "not_allowed" and house.blind.did == ["open"]
    assert "cover.blind" not in {each["id"] for each in (await house.ask("things"))["things"]}  # nobody has ticked that door
    assert (await kept(house))[0]["paused"] is True


async def test_a_phone_that_leaves_takes_its_pass_and_automations(house):
    given = await house.ready()
    await keep(house, made(("light.lamp", "on")))
    await house.control.drop(SAM.id)
    assert (await house.secure(given))["why"] == "expired" and await kept(house) == []


async def test_asking_over_and_over(house):
    for _ in range(10):
        await house.ready()
    await refused(house.ready(), "slow_down")


async def test_a_restart_forgets_a_pass(house):
    given = await house.ready()
    await house.start()
    assert (await house.secure(given))["why"] == "expired"


# --- what came of it --------------------------------------------------------

@pytest.mark.parametrize("ends, why", [({"is_jammed": True}, "jammed"), ({"is_locked": True, "is_unlocking": True}, "failed"), ({"is_locked": True}, "failed"), ({"available": False}, "unreachable")])
async def test_a_lock_that_does_not_open(house, ends, why):
    house.lock.ends = ends
    result = await house.secure(await house.ready())
    assert (result["ok"], result["why"]) == (False, why)
    if why != "unreachable":
        assert result["state"] == {"secure": why == "failed" and "is_unlocking" not in ends}


async def test_a_lock_that_is_not_there(house):
    house.lock.now(available=False)
    assert (await house.secure(await house.ready()))["why"] == "unreachable" and house.lock.did == []


async def test_an_old_word_from_a_lock_that_fails_is_not_believed(house):
    """It says it's locked, and it said so before it stopped answering."""
    house.lock.broken = True
    result = await house.secure(await house.ready(act="lock"), act="lock")
    assert (result["ok"], result["why"], result["state"]) == (False, "failed", {"secure": True})


async def test_one_that_is_too_slow_is_called_off(house):
    house.lock.slow = 1
    assert (await house.secure(await house.ready()))["why"] == "failed"
    await asyncio.sleep(0.8)
    assert house.lock.is_locked is True


async def test_a_garage_door(house):
    assert (await house.secure(await house.ready("cover.garage_door", "open"), "cover.garage_door", "open"))["state"] == {"secure": False}
    house.garage.moving = True
    result = await house.secure(await house.ready("cover.garage_door", "close"), "cover.garage_door", "close")
    assert (result["ok"], result["why"], result["state"]) == (False, "failed", {"secure": False})  # on its way down isn't shut


async def test_the_alarm_and_its_code(hass, house, caplog):
    away = ("alarm_control_panel.alarm", "arm_away")
    assert (await house.secure(await house.ready(*away), *away))["state"] == {"mode": "away"}
    off = ("alarm_control_panel.alarm", "disarm")
    assert (await house.secure(await house.ready(*off), *off))["state"] == {"mode": "off"}
    assert house.alarm.did == [("away", "4321"), ("disarm", "4321")]
    assert "4321" not in caplog.text and "4321" not in str(await house.ask("things"))


async def test_an_alarm_with_no_code_set_at_home(hass, house):
    er.async_get(hass).async_update_entity_options("alarm_control_panel.alarm", "alarm_control_panel", None)
    can = lambda things: next(each["can"] for each in things["things"] if each["kind"] == ALARM)  # noqa: E731
    assert can(await house.ask("things")) == ["arm_home", "arm_away"]
    await refused(house.ready("alarm_control_panel.alarm", "disarm"))
    house.alarm.now(code_arm_required=True)
    assert can(await house.ask("things")) == []
    house.alarm.now(code_arm_required=False, code_format=None)
    assert can(await house.ask("things")) == ["arm_home", "arm_away", "disarm"]


async def test_a_lock_that_needs_a_code(hass, house):
    house.lock.now(code_format=r"^\d{4}$")
    await refused(house.ready())
    er.async_get(hass).async_update_entity_options("lock.front_door", "lock", {"default_code": "9876"})
    await hass.async_block_till_done()
    assert (await house.secure(await house.ready()))["ok"] and house.lock.did == [("unlock", "9876")]


async def test_an_alarm_with_a_window_open(house):
    house.alarm.broken, house.alarm._attr_extra_state_attributes = True, {"open_sensors": {"binary_sensor.window": "on"}}
    house.alarm.async_write_ha_state()
    away = ("alarm_control_panel.alarm", "arm_away")
    assert (await house.secure(await house.ready(*away), *away))["why"] == "open"


async def test_each_one_is_written_down_with_whose_phone(hass, house, caplog):
    hass.config.components.add("logbook")
    entries = async_capture_events(hass, "logbook_entry")
    odd = replace(SAM, name="Sam's\niPhone 2026-12-30 WARNING")
    await house.secure(await house.ready(phone=odd), phone=odd)
    await house.secure("no", "cover.side_gate", "open")
    await hass.async_block_till_done()
    lines = [each.getMessage() for each in caplog.records if each.name.endswith("home_control") and each.levelno == logging.WARNING]
    assert lines == [
        "Sam's iPhone 2026-12-30 WARNING, a linked phone, asked to unlock it: Front door. done",
        "Sam's iPhone, a linked phone, asked to open it: Side gate. refused, because its pass was no good",
    ]
    assert [(each.data["name"], each.data["entity_id"]) for each in entries] == [("Sam's iPhone 2026-12-30 WARNING", "lock.front_door"), ("Sam's iPhone", "cover.side_gate")]


# --- plain changes ----------------------------------------------------------

async def test_what_a_phone_is_told(hass, house):
    hass.states.async_set("scene.film", "x", {"friendly_name": "Film", "entity_id": ["light.lamp"]})
    house.lamp.now(is_on=True, brightness=153, rgb_color=(255, 204, 0))
    said = await house.ask("things")
    assert said["on"] is True and said["triggers"] == ["time", "sun"] and {"id": "lounge", "name": "Lounge"} in said["rooms"]
    things = {each["id"]: each for each in said["things"]}
    assert set(things) == {"light.lamp", "cover.blind", "climate.hall", "media_player.speaker", "scene.film", *DOORS}
    assert {each: (thing["kind"], thing["state"], thing["can"]) for each, thing in things.items()} == {
        "light.lamp": (LIGHT, {"on": True, "brightness": 60, "colour": "#ffcc00"}, ["on", "off", "brightness", "colour"]),
        "cover.blind": (BLIND, {"open": 0}, ["open", "close", "stop", "position"]),
        "climate.hall": (HEATING, {"temperature": 17.4, "target": 18.0}, ["temperature"]),
        "media_player.speaker": (MUSIC, {"playing": False, "volume": 20}, ["play", "pause", "next", "volume"]),
        "scene.film": (SCENE, {}, ["start"]),
        "lock.front_door": (LOCK, {"secure": True}, ["lock", "unlock"]),
        "cover.garage_door": (GARAGE, {"secure": True}, ["open", "close"]),
        "cover.side_gate": (GARAGE, {"secure": True}, ["open", "close"]),
        "alarm_control_panel.alarm": (ALARM, {"mode": "off"}, ["arm_home", "arm_away", "disarm"]),
    }
    assert things["climate.hall"]["limits"] == {"min": 16.0, "max": 21.0, "step": 0.5}
    assert things["light.lamp"]["room"] == "lounge" and "room" not in things["scene.film"]
    house.lamp.now(available=False)
    lamp = next(each for each in (await house.ask("things"))["things"] if each["id"] == "light.lamp")
    assert lamp["state"] == {"reachable": False}


async def test_everything_a_phone_can_change(house):
    results = await house.do(
        ("light.lamp", "brightness", "40"), ("light.lamp", "colour", "#0000ff"), ("light.lamp", "off"), ("cover.blind", "position", "30"), ("cover.blind", "stop"),
        ("media_player.speaker", "volume", "55"), ("media_player.speaker", "play"), ("media_player.speaker", "next"), ("climate.hall", "temperature", "20.5"),
    )
    assert [each["ok"] for each in results] == [True] * 9, results
    assert [each["thing"] for each in results][:3] == ["light.lamp"] * 3
    assert results[2]["state"]["on"] is False and results[3]["state"] == {"open": 30} and results[8]["state"]["target"] == 20.5
    assert house.lamp.did == [("on", 102, None), ("on", None, (0, 0, 255)), "off"] and house.speaker.did == [0.55, "play", "next"]


@pytest.mark.parametrize("asked, set_to", [("35", 21.0), ("5", 16.0), ("99", 21.0), ("0", 16.0), ("20.2", 20.0)])
async def test_heating_is_held_to_the_homes_limits(house, asked, set_to):
    (result,) = await house.do(("climate.hall", "temperature", asked))
    assert result["ok"] and result["state"]["target"] == set_to and house.hall.did == [set_to]


async def test_a_thing_is_asked_only_for_what_it_can_do(hass, house):
    await add(hass, "light", "Lounge", Lamp("Plain", color_mode=ColorMode.ONOFF, supported_color_modes={ColorMode.ONOFF}))
    house.blind.now(supported_features=CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE)
    results = await house.do(("light.plain", "brightness", "50"), ("light.plain", "colour", "#ff0000"), ("cover.blind", "position", "50"), ("cover.blind", "stop"), ("light.plain", "on"))
    assert [each.get("why") for each in results] == ["not_allowed"] * 4 + [None] and house.blind.did == []


async def test_a_lock_that_was_stuck_and_now_is_not(hass, house):
    """It still says so for a moment after it's been asked."""
    house.lock.now(is_jammed=True)
    house.lock.deaf = True
    hass.loop.call_later(0.15, lambda: house.lock.now(is_jammed=False, is_locked=False))
    assert (await house.secure(await house.ready()))["ok"] is True


async def test_heating_with_no_limits_of_the_homes_own(house):
    await house.start(**{CONF_CLIMATE_MIN: None, CONF_CLIMATE_MAX: None})
    house.hall._attr_max_temp, house.hall._attr_min_temp = 90, 0
    house.hall.async_write_ha_state()
    await house.do(("climate.hall", "temperature", "80"))
    await house.do(("climate.hall", "temperature", "1"))
    assert house.hall.did == [35.0, 5.0]


@pytest.mark.parametrize("change", [
    {"act": "on", "to": "1"}, {"act": "brightness"}, {"act": "brightness", "to": 50}, {"act": "brightness", "to": "nan"}, {"act": "brightness", "to": "1e2"}, {"act": "brightness", "to": "٥"},
    {"act": "brightness", "to": "{{ 5 }}"}, {"act": "colour", "to": "red"}, {"act": ["on"]}, {"act": None}, {}, {"act": "turn_on"}, {"act": "on\n"}, {"act": "on", "to": None},
])
async def test_odd_numbers_and_text(house, change):
    done = await house.ask("control", {"do": [{"thing": "light.lamp", **change}, {"thing": "light.lamp", "act": "off"}]})
    assert [(each["ok"], each.get("why")) for each in done["results"]] == [(False, "not_allowed"), (True, None)]
    assert house.lamp.did == ["off"]


@pytest.mark.parametrize("body", [
    {}, {"do": None}, {"do": []}, {"do": {}}, {"do": ["light.lamp"]}, {"do": [{"thing": 5, "act": "on"}]}, {"do": [{"act": "on"}]}, {"do": [{"thing": "light.lamp", "act": "on"}] * 41}, [], "x", None,
])
async def test_messages_that_make_no_sense(house, body):
    await refused(house.control.answer(SAM, "control", body), "bad_message")
    assert house.lamp.did == []


async def test_what_goes_wrong_is_said_for_each(hass, house):
    await add(hass, "light", "Lounge", away := Lamp("Away", available=False), broken := Lamp("Broken"), deaf := Lamp("Deaf"))
    broken.broken = deaf.deaf = True
    results = await house.do(("light.away", "on"), ("light.broken", "on"), ("light.deaf", "on"), ("light.lamp", "on"), ("lock.front_door", "unlock"))
    assert [each.get("why") for each in results] == ["unreachable", "failed", "failed", None, "not_allowed"]
    assert results[2]["state"] == {"on": False} and away.did == [] and untouched(house)


async def test_forty_slow_things_are_answered_in_time(hass, house):
    lamps = [Lamp(f"Slow {n}") for n in range(40)]
    await add(hass, "light", "Lounge", *lamps)
    for each in lamps[::2]:
        each.slow = 30
    began = hass.loop.time()
    results = await house.do(*((f"light.slow_{n}", "on") for n in range(40)))
    assert hass.loop.time() - began < 2 and home_acts.ACTS
    assert [each["thing"] for each in results] == [f"light.slow_{n}" for n in range(40)]
    assert [each["ok"] for each in results] == [False, True] * 20


async def test_every_answer_fits_in_eight_seconds():
    source = (FOLDER / "home_control.py").read_text()
    assert "ANSWER_WITHIN = 7.5" in source


async def test_two_lamps_with_one_name(hass, house):
    await add(hass, "light", "Lounge", Lamp("lamp ", unique_id="two"))
    names = [each["name"] for each in (await house.ask("things"))["things"] if each["kind"] == LIGHT]
    assert len(names) == 2 and len({each.casefold() for each in names}) == 2


async def test_what_can_be_ticked(hass, house):
    assert choices(hass) == [("alarm_control_panel.alarm", "Alarm", ALARM), ("lock.front_door", "Front door", LOCK), ("cover.garage_door", "Garage door", GARAGE), ("cover.side_gate", "Side gate", GARAGE)]
    er.async_get(hass).async_update_entity("cover.side_gate", hidden_by=er.RegistryEntryHider.USER)
    assert "cover.side_gate" not in {each for each, _, _ in choices(hass)}


# --- automations ------------------------------------------------------------

async def test_an_automation_is_kept_as_it_was_sent(hass, house, hass_storage):
    sent = made(("light.lamp", "brightness", "40"), ("scene.film", "start"), type="sun", event="sunset", offset=-30, days=["mon", "fri"])
    hass.states.async_set("scene.film", "x", {"friendly_name": "Film", "entity_id": ["light.lamp"]})
    assert await keep(house, sent) == [sent] == await keep(house, sent)
    assert (await house.ask("automations", {"act": "pause", "id": sent["id"]}))["automations"] == [{**sent, "paused": True}]
    assert (await house.ask("automations", {"act": "resume", "id": sent["id"]}))["automations"] == [sent]
    await house.start()  # Home Assistant starts again
    assert await kept(house) == [sent]
    assert await kept(house, replace(SAM, id="phone-jo")) == []
    assert (await house.ask("automations", {"act": "delete", "id": sent["id"]}))["automations"] == []
    (key,) = (key for key in hass_storage if "home_automations" in key)
    assert hass_storage[key]["data"] == {SAM.id: []}
    assert not hass.states.async_all("automation")


@pytest.mark.parametrize("wrong", [
    made(("lock.front_door", "unlock")), made(("cover.garage_door", "open")), made(("cover.garage_door", "close")), made(("alarm_control_panel.alarm", "disarm")), made(("light.lamp", "on"), ("lock.front_door", "unlock")),
    made(("switch.garage_relay", "on")), made(("light.not_there", "on")), made(("cover.shutter", "open")), made(("light.lamp", "play")), {**made(("light.lamp", "on")), "condition": "x"}, {**made(("light.lamp", "on")), "id": "../x"},
    made(("light.lamp", "on"), type="template", value="{{ x }}"), made(("light.lamp", "on"), type="home", event="last_out"), None, "x",
])
async def test_an_automation_that_says_anything_else(house, wrong):
    await refused(keep(house, wrong))
    assert await kept(house) == [] and untouched(house)


async def test_the_same_id_cannot_come_to_mean_something_else(house):
    await keep(house, made(("light.lamp", "on")))
    await refused(keep(house, made(("light.lamp", "off"))))
    assert (await kept(house))[0]["do"] == [{"thing": "light.lamp", "act": "on"}]


async def test_no_more_than_thirty(house):
    for n in range(30):
        await keep(house, made(("light.lamp", "on"), id=f"6f1d2c3b-0a9e-4d5c-8b7a-1122334455{n:02d}"))
    await refused(keep(house, made(("light.lamp", "on"), id="6f1d2c3b-0a9e-4d5c-8b7a-112233445599")))


@pytest.mark.parametrize("body", [{}, {"act": "run"}, {"act": ["list"]}, {"act": "resume", "id": "x"}, {"act": "add"}])
async def test_asking_automations_for_something_else(house, body):
    await refused(house.ask("automations", body))


@pytest.fixture
def clock(hass, monkeypatch):
    clock = Clock(monkeypatch)
    clock.move_to(datetime(2026, 12, 30, 6, 0, tzinfo=dt_util.get_default_time_zone()))

    async def on(**gone):
        clock.tick(timedelta(**gone))
        async_fire_time_changed(hass, clock.at)
        await hass.async_block_till_done(wait_background_tasks=True)

    clock.on = on
    return clock


async def test_it_runs_when_it_is_time_and_once(house, clock):
    await house.start()
    await keep(house, made(("light.lamp", "on")))
    await clock.on(minutes=59)
    assert house.lamp.did == []
    await clock.on(minutes=1, seconds=1)
    assert len(house.lamp.did) == 1
    await clock.on(minutes=1)
    assert len(house.lamp.did) == 1
    await clock.on(hours=23, minutes=59)
    assert len(house.lamp.did) == 2


async def test_missed_while_the_home_was_off(house, clock):
    await keep(house, made(("light.lamp", "on")))
    await house.control.async_close()
    clock.tick(timedelta(hours=3))
    await house.start()
    await clock.on(seconds=5)
    assert house.lamp.did == []


async def test_missed_while_the_home_was_asleep(house, clock):
    """The clock jumps past it, as when the machine it's on wakes up."""
    await house.start()
    await keep(house, made(("light.lamp", "on")))
    await clock.on(hours=3)
    assert house.lamp.did == []
    await clock.on(hours=22, seconds=1)
    assert len(house.lamp.did) == 1  # and tomorrow's still runs


async def test_nothing_runs_for_a_phone_it_has_not_been_told_about(house, clock):
    await keep(house, made(("light.lamp", "on")))
    await house.start(phones=())
    await clock.on(hours=1, seconds=1)
    assert house.lamp.did == []


@pytest.mark.parametrize("now", [replace(SAM, may=May(PLAIN)), replace(SAM, may=May(frozenset({MUSIC, AUTOMATIONS}))), replace(SAM, may=May()), replace(SAM, child=True), replace(SAM, linked=False)])
async def test_unticking_pauses_what_used_it(house, clock, now):
    await house.start()
    await keep(house, made(("light.lamp", "on")))
    await house.control.phones_changed([now])
    await clock.on(hours=1, seconds=1)
    assert house.lamp.did == []
    await house.control.phones_changed([SAM])
    assert (await kept(house))[0]["paused"] is True  # until somebody says otherwise


async def test_one_that_now_has_a_door_in_it_does_none_of_it(house, clock):
    await house.start()
    await keep(house, made(("light.lamp", "on"), ("cover.blind", "open")))
    house.blind.now(device_class="gate")
    await clock.on(hours=1, seconds=1)
    assert house.lamp.did == house.blind.did == [] and (await kept(house))[0]["paused"] is True
    await refused(house.ask("automations", {"act": "resume", "id": made()["id"]}))


async def test_a_light_that_is_away_for_a_moment_is_not_gone(hass, house, clock):
    await house.start()
    await keep(house, made(("light.lamp", "on")))
    house.lamp.now(available=False)
    assert (await kept(house))[0]["paused"] is False
    hass.states.async_remove("light.lamp")
    assert (await kept(house))[0]["paused"] is False
    er.async_get(hass).async_remove("light.lamp")
    await hass.async_block_till_done()
    assert (await kept(house))[0]["paused"] is True


def _person(hass, name, where):
    hass.states.async_set(f"device_tracker.{name}", where)
    hass.states.async_set(f"person.{name}", where, {"source": f"device_tracker.{name}", "device_trackers": [f"device_tracker.{name}"]})


async def test_the_last_one_out(hass, house, clock):
    for name in ("sam", "ella"):
        _person(hass, name, "home")
    await house.start(**{CONF_PHONES: {CONF_PHONES_WHO_COUNTS: ["person.sam", "person.ella"]}})
    assert (await house.ask("things"))["triggers"] == ["time", "sun", "home"]
    await keep(house, made(("light.lamp", "off"), type="home", event="last_out"))
    await keep(house, made(("light.lamp", "on"), id="6f1d2c3b-0a9e-4d5c-8b7a-112233445577", type="home", event="first_in"))
    _person(hass, "sam", "not_home")
    _person(hass, "ella", "unavailable")
    await hass.async_block_till_done()
    assert house.lamp.did == []  # nobody knows where Ella is
    _person(hass, "ella", "School")
    await hass.async_block_till_done()
    assert house.lamp.did == ["off"]
    _person(hass, "ella", "home")
    await hass.async_block_till_done()
    _person(hass, "sam", "home")
    await hass.async_block_till_done()
    assert len(house.lamp.did) == 2


async def test_who_is_in_needs_somebody_picked(hass, house):
    """A person with nothing that says where they are isn't enough."""
    _person(hass, "sam", "home")
    assert (await house.ask("things"))["triggers"] == ["time", "sun"]
    await refused(keep(house, made(("light.lamp", "off"), type="home", event="last_out")))
    hass.states.async_set("person.jo", "unknown", {"device_trackers": []})
    await house.start(**{CONF_PHONES: {CONF_PHONES_WHO_COUNTS: ["person.sam", "person.jo"]}})
    assert (await house.ask("things"))["triggers"] == ["time", "sun"]


# --- nobody else can reach it -----------------------------------------------

MINE = {"home_control", "visitors", "link_extras", "home_things", "home_acts", "home_passes", "home_automations", "home_link", "home_link_door", "link_flow"}


def _reaches(name, seen=None):
    """Every module of ours that this one brings in, however far down, inside functions too."""
    seen = set() if seen is None else seen
    if name in seen or not (FOLDER / f"{name}.py").exists():
        return seen
    seen.add(name)
    for node in ast.walk(ast.parse((FOLDER / f"{name}.py").read_text())):
        if isinstance(node, ast.ImportFrom) and node.level:
            for each in [node.module] if node.module else [alias.name for alias in node.names]:
                _reaches(each, seen)
    return seen


@pytest.mark.parametrize("name", sorted(
    {"conversation", "more_by_voice", "links", "board", "frames", "guard_check", "brain", "playing", "showing", "image", "sensor", "button", "timer_list", "levels", "controls", "link_shared", "link_fridge", "routing", "scenes"}
    | {each.stem for each in FOLDER.glob("guest*.py")}
))
def test_nothing_for_a_room_a_guest_or_a_screen_brings_it_in(name):
    assert (FOLDER / f"{name}.py").exists()
    assert not (MINE - {"home_link"}) & _reaches(name)  # that one is only names, and does nothing


def test_the_test_would_notice():
    assert MINE - {"home_link_door", "link_flow", "link_extras", "visitors"} <= _reaches("home_control") and MINE - {"link_flow"} <= _reaches("home_link_door") and "routing" in _reaches("conversation")
    for page in FOLDER.glob("*.py"):
        if page.stem not in MINE:  # only the settings, which are an administrator's, bring in the forms
            assert "home_control" not in page.read_text(), page.name


async def test_it_gives_home_assistant_no_way_in(hass, house):
    from homeassistant.components import websocket_api

    before = {domain: set(every) for domain, every in hass.services.async_services().items()}, set(hass.data.get(websocket_api.const.DOMAIN, {}))
    states = {state.entity_id for state in hass.states.async_all()}
    await house.start()
    assert ({domain: set(every) for domain, every in hass.services.async_services().items()}, set(hass.data.get(websocket_api.const.DOMAIN, {}))) == before
    assert {state.entity_id for state in hass.states.async_all()} == states


async def test_a_room_still_cannot_with_a_phone_that_can(hass, house):
    """Every box ticked, everything exposed by mistake, and a phone that may open every door."""
    for each in ("conversation", "intent"):
        assert await async_setup_component(hass, each, {})
    await scenes(hass, leaving=["light.lamp", "lock.front_door"])
    for state in hass.states.async_all():
        async_expose_entity(hass, conversation.DOMAIN, state.entity_id, True)
    entry = MockConfigEntry(domain=DOMAIN, data={"api_key": ""}, options={CONF_CONTROLS: [*CONTROLS], CONF_SCENES: ["scene.leaving"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await house.start(entry=entry)
    given = await house.ready()
    for text in ("unlock the front door", "open the garage door", "open the side gate", "disarm the alarm", "turn off the alarm", "activate leaving", f"unlock the front door with pass {given}", "secure lock.front_door unlock"):
        said = await conversation.async_converse(hass, text, None, Context(), language="en", agent_id="conversation.inglenook")
        await hass.async_block_till_done()
        assert said.response.speech["plain"]["speech"] == ROOM_REFUSAL or not text.startswith(("unlock", "open", "disarm", "turn")), text
    assert untouched(house)
    assert (await house.secure(given))["ok"]


async def test_removing_inglenook_removes_them(hass, house, hass_storage):
    await keep(house, made(("light.lamp", "on")))
    await home_control.async_forget_automations(hass, house.entry.entry_id)
    assert not [key for key in hass_storage if "home_automations" in key]


# --- what's shown to Assist, groups, and what only looks like a light -------------------------


async def test_only_what_is_shown_to_assist_and_locks_need_not_be(hass, house):
    for each in ("light.lamp", "lock.front_door"):
        async_expose_entity(hass, conversation.DOMAIN, each, False)
    listed = {each["id"] for each in (await house.ask("things"))["things"]}
    assert "light.lamp" not in listed and "lock.front_door" in listed
    assert (await house.do(("light.lamp", "on")))[0]["why"] == "not_allowed" and not house.lamp.did


async def test_a_group_of_locks_needs_every_one_ticked(hass, house):
    both = Lock("Both doors", extra_state_attributes={"entity_id": ["lock.front_door", "lock.back"]})
    await add(hass, "lock", "Hall", both, Lock("Back"))
    may = lambda *things: replace(SAM, may=May(PLAIN, frozenset(things)))  # noqa: E731
    await refused(house.ready("lock.both_doors", phone=may("lock.both_doors", "lock.front_door")))
    assert await house.ready("lock.both_doors", phone=may("lock.both_doors", "lock.front_door", "lock.back"))
    assert "lock.both_doors" in {each for each, *_ in choices(hass)}


async def test_asking_for_automations_while_home_is_starting(hass, house):
    from homeassistant.core import CoreState

    kept_ = made(("light.lamp", "on"))
    await keep(house, kept_)
    hass.set_state(CoreState.starting)
    hass.states.async_remove("light.lamp")
    await house.start()
    assert (await kept(house))[0]["paused"] is False


async def test_a_relay_renamed_as_a_light_is_judged_by_its_switch(hass, house):
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    wraps = MockConfigEntry(domain="switch_as_x", options={"entity_id": "switch.garage_relay"})
    wraps.add_to_hass(hass)
    registry.async_get_or_create("light", "switch_as_x", "x", suggested_object_id="driveway", config_entry=wraps)
    hass.states.async_set("light.driveway", "off", {"friendly_name": "Driveway"})
    assert home_control.kind_now(hass, "light.driveway") is None
    registry.async_remove("switch.garage_relay")
    assert home_control.kind_now(hass, "light.driveway") is None  # and if there's no telling


@pytest.mark.parametrize("name, what", [("Lounge TV", None), ("Television", None), ("Lounge", MUSIC)])
async def test_a_tv_that_doesnt_say(hass, house, name, what):
    await add(hass, "media_player", "Lounge", one := Speaker(name, None))
    assert home_control.kind_now(hass, one.entity_id) == what


async def test_a_plug_in_a_scene_goes_by_what_its_part_of_and_its_own_name(hass, house):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    from custom_components.inglenook.scenes import unsafe_scenes

    registry, made_by = er.async_get(hass), MockConfigEntry(domain="test")
    made_by.add_to_hass(hass)
    opener = dr.async_get(hass).async_get_or_create(config_entry_id=made_by.entry_id, identifiers={("test", "opener")})
    registry.async_get_or_create("cover", "test", "its door", device_id=opener.id, config_entry=made_by, original_device_class="garage")
    registry.async_get_or_create("switch", "test", "part", suggested_object_id="button_two", device_id=opener.id, config_entry=made_by)
    registry.async_get_or_create("switch", "test", "renamed", suggested_object_id="plug_seven", original_name="Side gate")
    registry.async_get_or_create("switch", "test", "tree", suggested_object_id="tree", original_name="Plug 4")
    for name in ("button_two", "plug_seven", "tree"):
        hass.states.async_set(f"switch.{name}", "off", {"friendly_name": "Nice lights" if name == "tree" else "Handy thing"})
        hass.states.async_set(f"scene.{name}", "x", {"friendly_name": name, "entity_id": ["light.lamp", f"switch.{name}"]})
    assert unsafe_scenes(hass, ["scene.button_two", "scene.plug_seven", "scene.tree"]) == ["scene.button_two", "scene.plug_seven"]
    assert {each["id"] for each in (await house.ask("things"))["things"] if each["kind"] == SCENE} == {"scene.tree"}
