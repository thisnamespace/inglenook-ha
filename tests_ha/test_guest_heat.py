"""The heating, turned up for a while by a guest, through a real Home Assistant. What it must
never do comes first. Everything here is invented."""
import asyncio
from datetime import timedelta

import pytest
from guest_house import Thermostat, add, entry_of, settle
from homeassistant.components.climate import HVACMode
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_guests import places, visit  # noqa: F401  (fixtures)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import guest_heat
from custom_components.inglenook.const import DOMAIN
from custom_components.inglenook.guest_heat import HEAT

pytestmark = pytest.mark.usefixtures("no_provider")
HALL = "climate.hall"


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture
async def cold(hass, visit, freezer):  # noqa: F811
    """A guest with the heating on their page, and a clock that can be moved."""

    async def start(**more):
        house = await visit(**more)
        house.nana = await house.let_in(until="tomorrow")  # so moving on some hours in the evening doesn't end the visit
        await house.nana.visit()

        async def later(**gone):
            freezer.tick(timedelta(**gone))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()

        house.later, house.now = later, lambda: house.hall._attr_target_temperature
        return house

    return start


@pytest.mark.parametrize("to", [15.9, 21.5, 30, 5, -10, 1e9])
async def test_never_outside_the_homes_limits(cold, to):
    house = await cold()
    assert await house.nana.ask("heat", HALL, to=to) is False and house.hall.did == []


async def test_warmer_stops_at_the_limit(cold):
    house = await cold()
    for expected in (20, 21, 21):
        assert await house.nana.ask("warmer", HALL) is True and house.now() == expected


async def test_the_thermostats_own_limits_count_too(hass, cold):
    house = await cold()
    house.hall._attr_max_temp = 19
    house.hall.async_write_ha_state()
    assert await house.nana.ask("heat", HALL, to=20) is False
    assert await house.nana.ask("heat", HALL, to=19) is True


async def test_not_one_that_was_not_picked_or_without_limits(hass, cold):
    house = await cold()
    await add(hass, "climate", "Kitchen", Thermostat("Study"))
    assert await house.nana.ask("heat", "climate.study", to=20) is False
    await settle(hass, climate_min=None)
    assert (await house.nana.visit())["heating"] == []
    assert await house.nana.ask("heat", HALL, to=20) is False


async def test_not_in_a_home_that_works_in_fahrenheit(hass, cold):
    house = await cold()
    hass.config.units = US_CUSTOMARY_SYSTEM
    assert await house.nana.ask("heat", HALL, to=20) is False and house.hall.did == []


@pytest.mark.parametrize("mode", [HVACMode.OFF, HVACMode.COOL])
async def test_one_that_is_off_or_cooling_is_left_alone(cold, mode):
    house = await cold()
    house.hall.by_hand(mode=mode)
    assert await house.nana.ask("warmer", HALL) is False and house.hall.did == []


async def test_it_goes_back_by_itself(cold):
    house = await cold()
    assert await house.nana.ask("warmer", HALL) is True and house.now() == 20
    await house.later(seconds=1)
    (shown,) = (await house.nana.hears("live"))["heating"]
    assert shown["before"] == 18 and shown["until"]
    await house.later(minutes=59)
    assert house.now() == 20
    await house.later(minutes=2)
    assert house.now() == 18
    house.hall.by_hand(20)  # it isn't watched any more
    await house.later(minutes=90)
    assert house.now() == 20


async def test_changing_it_again_still_goes_back_to_the_start(cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    await house.later(minutes=30)
    await house.nana.ask("heat", HALL, to=17)
    await house.later(minutes=45)
    assert house.now() == 17
    await house.later(minutes=20)
    assert house.now() == 18


async def test_sooner_if_they_ask(cold):
    house = await cold()
    assert await house.nana.ask("as_before", HALL) is False
    await house.nana.ask("warmer", HALL)
    assert await house.nana.ask("as_before", HALL) is True and house.now() == 18


async def test_it_goes_back_after_a_restart(hass, cold, freezer):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    entry = entry_of(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=5))
    assert house.now() == 20
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert house.now() == 18


async def test_what_it_was_is_written_down_before_it_changes(cold, hass_storage):
    house = await cold()
    does, written = house.hall.async_set_temperature, []

    async def notes(**how):
        written.extend(kept["data"][HALL]["before"]["temperature"] for name, kept in hass_storage.items() if name.endswith(".guest_heat"))
        await does(**how)

    house.hall.async_set_temperature = notes
    assert await house.nana.ask("warmer", HALL) is True and written == [18]


async def test_a_restart_in_the_middle_does_not_start_the_hour_again(hass, cold, freezer):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    await house.later(minutes=40)
    assert await hass.config_entries.async_reload(entry_of(hass).entry_id)
    await hass.async_block_till_done()
    await house.later(minutes=21)
    assert house.now() == 18


async def test_a_thermostat_that_comes_back_late(hass, cold):
    """After a restart it can be a while before some of them say anything."""
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall._attr_available = False
    house.hall.async_write_ha_state()
    await house.later(minutes=61)
    assert house.now() == 20
    house.hall._attr_available = True
    house.hall.async_write_ha_state()
    await hass.async_block_till_done()
    assert house.now() == 18


@pytest.mark.parametrize("away", [False, True])
async def test_somebody_elses_change_wins(hass, cold, away):
    """On the wall, while Home Assistant is running or not."""
    house = await cold()
    await house.nana.ask("warmer", HALL)
    entry = entry_of(hass)
    if away:
        assert await hass.config_entries.async_unload(entry.entry_id)
    house.hall.by_hand(16.5)
    if away:
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await house.later(minutes=61)
    assert house.now() == 16.5 and hass.data[HEAT]._kept == {}


async def test_somebody_asking_for_what_it_is_already_wins_too(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": HALL, "temperature": 20}, blocking=True, context=Context())
    await house.later(minutes=61)
    assert house.now() == 20


async def test_somebody_asking_for_the_whole_room(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    area = er.async_get(hass).async_get(HALL).area_id
    await hass.services.async_call("climate", "set_temperature", {"area_id": area, "temperature": 20}, blocking=True)
    await house.later(minutes=61)
    assert house.now() == 20


async def test_turned_off_stays_off(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall.by_hand(mode=HVACMode.OFF)
    await house.later(minutes=61)
    assert house.hall._attr_hvac_mode == HVACMode.OFF and house.now() == 20


async def test_one_that_fails_leaves_nothing_behind_in_the_end(hass, cold):
    house = await cold()
    house.hall.broken = True
    assert await house.nana.ask("warmer", HALL) is False
    (shown,) = hass.data[HEAT].every()
    assert shown["until"] is None  # nothing has changed, so there's nothing to go back
    house.hall.broken = False
    await house.later(minutes=61)
    await house.later(minutes=16)
    assert house.now() == 18 and hass.data[HEAT]._kept == {}


async def test_one_that_did_it_and_said_it_failed(hass, cold):
    """A slow one can run out of time after it has taken it in."""
    house = await cold()
    real = house.hall.async_set_temperature

    async def late(temperature=None, **_):
        await real(temperature)
        raise TimeoutError

    house.hall.async_set_temperature = late
    assert await house.nana.ask("warmer", HALL) is True and house.now() == 20
    house.hall.async_set_temperature = real
    await house.later(minutes=61)
    assert house.now() == 18 and hass.data[HEAT]._kept == {}


async def test_two_presses_before_a_slow_one_has_heard_either(hass, cold):
    house = await cold()
    house.hall.deaf = True
    for to in (20, 21):
        assert await house.nana.ask("heat", HALL, to=to) is True
    await house.later(minutes=4)
    house.hall.by_hand(20)  # the first of them
    await house.later(minutes=4)
    assert HALL in hass.data[HEAT]._kept
    house.hall.by_hand(21)
    house.hall.deaf = False
    await house.later(minutes=61)
    assert house.now() == 18


async def test_there_and_back_and_there_before_it_has_heard(hass, cold):
    """20, 21 and 20 again. The first makes it look settled, and the second is still to come."""
    house = await cold()
    house.hall.deaf = True
    for to in (20, 21, 20):
        await house.nana.ask("heat", HALL, to=to)
    for heard in (20, 21, 20):
        await house.later(minutes=4)
        house.hall.by_hand(heard)
    house.hall.deaf = False
    await house.later(minutes=61)
    assert house.now() == 18


async def test_a_press_while_it_is_going_back(hass, cold):
    house = await cold()
    await house.nana.ask("heat", HALL, to=20)
    house.hall.deaf = True
    await house.later(minutes=61)
    await house.nana.ask("heat", HALL, to=21)
    house.hall.by_hand(18)  # what it was told before that
    await house.later(minutes=1)
    house.hall.by_hand(21)
    house.hall.deaf = False
    await house.later(minutes=61)
    assert house.now() == 18


async def test_the_same_again_while_it_is_going_back(hass, cold):
    """It still says 20, so 20 looks settled, and being put back is still to come."""
    house = await cold()
    await house.nana.ask("heat", HALL, to=20)
    house.hall.deaf = True
    await house.later(minutes=61)
    await house.nana.ask("heat", HALL, to=20)
    for heard in (18, 20):
        await house.later(minutes=1)
        house.hall.by_hand(heard)
    house.hall.deaf = False
    await house.later(minutes=61)
    assert house.now() == 18


async def test_put_back_before_it_had_heard(hass, cold):
    """It still says 18, which isn't the same as having gone back to it."""
    house = await cold()
    house.hall.deaf = True
    await house.nana.ask("heat", HALL, to=20)
    assert await house.nana.ask("as_before", HALL) is True
    await house.later(minutes=3)
    house.hall.deaf = False
    house.hall.by_hand(20)
    await house.later(minutes=2)
    assert house.now() == 18
    await house.later(minutes=16)
    assert hass.data[HEAT]._kept == {}


async def test_one_that_talks_all_the_time_is_still_asked_again(hass, cold):
    """The room's temperature, more often than the wait between tries."""
    house = await cold()
    await house.nana.ask("warmer", HALL)
    real, tries = house.hall.async_set_temperature, []

    async def ignores(temperature=None, **_):
        tries.append(temperature)
        if len(tries) > 6:
            await real(temperature)

    house.hall.async_set_temperature = ignores
    await house.later(minutes=61)
    for n in range(60):
        await house.later(seconds=50)
        house.hall._attr_current_temperature = 17 + n % 2 / 10
        house.hall.async_write_ha_state()
        await hass.async_block_till_done()
    assert len(tries) == 7 and house.now() == 18 and hass.data[HEAT]._kept == {}


async def test_one_that_never_comes_back_is_said_too(hass, cold, monkeypatch):
    house = await cold()
    monkeypatch.setattr(guest_heat, "_MOST_TRIES", 3)
    await house.nana.ask("warmer", HALL)
    house.hall._attr_available = False
    house.hall.async_write_ha_state()
    for _ in range(6):
        await house.later(minutes=61)
    assert hass.data[HEAT]._kept == {} and ir.async_get(hass).async_get_issue(DOMAIN, guest_heat.STUCK)


async def test_a_hand_on_it_while_it_was_away(hass, cold):
    """It fails to go back, drops off, and comes back where somebody has set it."""
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall.broken = True
    await house.later(minutes=61)
    house.hall._attr_available = False
    house.hall.async_write_ha_state()
    await house.later(seconds=30)
    house.hall.broken, house.hall._attr_available = False, True
    house.hall.by_hand(16.5)
    for _ in range(6):
        await house.later(seconds=50)
    assert house.now() == 16.5 and hass.data[HEAT]._kept == {}


async def test_a_guest_can_not_put_it_back_over_a_hand(hass, cold):
    """Not even in the minutes when it's still finding its feet."""
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall._attr_available = False
    house.hall.async_write_ha_state()
    house.hall._attr_available = True
    house.hall.by_hand(16.5)
    assert await house.nana.ask("as_before", HALL) is False and house.now() == 16.5


async def test_half_a_degree_by_hand_is_a_hand(hass, cold):
    """It said it goes in halves, so it wasn't rounding."""
    house = await cold()
    house.hall.deaf = True
    await house.nana.ask("heat", HALL, to=20)
    house.hall.deaf = False
    house.hall.by_hand(19.5)
    await house.later(minutes=61)
    assert house.now() == 19.5 and hass.data[HEAT]._kept == {}


async def test_a_thermostat_that_takes_a_while(hass, cold):
    """Some are only asked how they are every few minutes. It mustn't be forgotten meanwhile."""
    house = await cold()
    house.hall.deaf = True
    assert await house.nana.ask("warmer", HALL) is True
    for _ in range(25):
        await house.later(minutes=1)
    house.hall.deaf = False
    house.hall.by_hand(20)  # it has heard at last
    await house.later(minutes=20)
    assert house.now() == 20
    await house.later(minutes=20)
    assert house.now() == 18 and hass.data[HEAT]._kept == {}


async def test_one_that_never_hears_is_told_again_at_the_end(hass, cold):
    """It might take the first one in after everybody has stopped looking."""
    house = await cold()
    house.hall.deaf = True
    await house.nana.ask("warmer", HALL)
    await house.later(minutes=61)
    assert house.hall.did == [20, 18]
    await house.later(minutes=16)  # long enough to be sure
    assert house.hall.did == [20, 18] and hass.data[HEAT]._kept == {}


async def test_a_second_change_that_never_happened(hass, cold):
    house = await cold()
    await house.nana.ask("heat", HALL, to=20)
    await house.later(minutes=10)
    house.hall.deaf = True
    assert await house.nana.ask("heat", HALL, to=21) is True
    for _ in range(5):
        await house.later(minutes=1)
    house.hall.deaf = False
    await house.later(minutes=61)
    assert house.now() == 18
    await house.later(minutes=16)
    assert hass.data[HEAT]._kept == {}


async def test_stopping_between_writing_it_down_and_changing_it(hass, cold, freezer, monkeypatch):
    house = await cold()
    await house.nana.ask("heat", HALL, to=20)
    await house.later(minutes=10)
    heat = hass.data[HEAT]

    async def stops(*_, **__):
        raise asyncio.CancelledError

    monkeypatch.setattr(heat, "_call", stops)
    with pytest.raises(asyncio.CancelledError):
        await heat.set(HALL, 21)
    entry = entry_of(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=5))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await house.later(minutes=61)
    assert house.now() == 18


async def test_one_that_says_it_went_back_and_did_not(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall.deaf = True
    await house.later(minutes=61)
    assert house.now() == 20 and HALL in hass.data[HEAT]._kept
    await house.later(minutes=2)
    house.hall.deaf = False
    await house.later(minutes=2)
    assert house.now() == 18 and hass.data[HEAT]._kept == {}


async def test_it_gives_up_in_the_end_and_says_so(hass, cold, monkeypatch):
    house = await cold()
    monkeypatch.setattr(guest_heat, "_MOST_TRIES", 3)
    await house.nana.ask("warmer", HALL)
    house.hall.deaf = True
    for _ in range(6):
        await house.later(minutes=61)
    assert hass.data[HEAT]._kept == {} and house.hall.did == [20, 18, 18, 18]
    assert ir.async_get(hass).async_get_issue(DOMAIN, guest_heat.STUCK)
    house.hall.deaf = False
    await house.nana.visit()
    await house.nana.ask("warmer", HALL)
    assert ir.async_get(hass).async_get_issue(DOMAIN, guest_heat.STUCK) is None


async def test_what_it_says_first_after_a_restart_can_be_a_guess(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    assert await hass.config_entries.async_reload(entry_of(hass).entry_id)
    house.hall.by_hand(7)
    await hass.async_block_till_done()
    await house.later(seconds=30)
    house.hall.by_hand(20)
    await house.later(minutes=61)
    assert house.now() == 18


async def test_and_not_for_ever(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    assert await hass.config_entries.async_reload(entry_of(hass).entry_id)
    house.hall.by_hand(16.5)
    await house.later(minutes=3)
    assert hass.data[HEAT]._kept == {}


async def test_somebody_changing_it_while_it_goes_back(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    house.hall.by_hand(mode="auto")
    real = house.hall.async_set_hvac_mode

    async def meanwhile(hvac_mode):
        await real(hvac_mode)
        await hass.services.async_call("climate", "set_temperature", {"entity_id": HALL, "temperature": 19.5}, blocking=True)

    house.hall.async_set_hvac_mode = meanwhile
    await house.nana.ask("as_before", HALL)
    assert house.now() == 19.5 and hass.data[HEAT]._kept == {}


async def test_a_preset_picked_by_somebody_else_is_left(hass, cold):
    house = await cold()
    study = Thermostat("Study", presets=["home", "away", "none"])
    await add(hass, "climate", "Kitchen", study)
    await settle(hass, guests={"thermostats": [HALL, "climate.study"]})
    await house.nana.visit()
    await house.nana.ask("warmer", "climate.study")
    await house.later(minutes=5)
    study._attr_preset_mode = "away"
    study.async_write_ha_state()
    await house.later(minutes=61)
    assert study._attr_preset_mode == "away" and study.did == [20]


async def test_starting_again_in_the_middle_of_a_change(hass, cold):
    """The one that was running mustn't go on looking after it as well."""
    house = await cold()
    begun, gate, real = asyncio.Event(), asyncio.Event(), house.hall.async_set_temperature

    async def slow(temperature=None, **_):
        begun.set()
        await gate.wait()
        await real(temperature)

    house.hall.async_set_temperature = slow
    old = hass.data[HEAT]
    change = hass.async_create_background_task(old.set(HALL, 20), "a change")
    await begun.wait()
    old.async_stop()
    new = hass.data[HEAT] = guest_heat.Heat(hass, entry_of(hass).entry_id, entry_of(hass).options)
    await new.async_load()
    new.async_start()
    gate.set()
    assert await change is True
    await hass.async_block_till_done()
    assert old._timers == {} and old._watching is None and new._kept[HALL]["to"] == 20
    await house.later(minutes=61)
    assert house.now() == 18 and house.hall.did == [20, 18]


async def test_a_thermostat_that_rounds(hass, cold):
    house = await cold()
    house.hall._attr_target_temperature_step = None  # it doesn't say so
    house.hall.async_write_ha_state()
    whole = house.hall.by_hand
    house.hall.by_hand = lambda to: whole(round(to + 0.1))
    await house.nana.ask("heat", HALL, to=19.5)
    assert house.now() == 20
    await house.later(minutes=61)
    assert house.now() == 18


async def test_one_with_a_schedule_goes_back_to_it(hass, cold):
    house = await cold()

    class Scheduled(Thermostat):
        async def async_set_temperature(self, temperature=None, **_):
            self._attr_preset_mode = "hold"
            await super().async_set_temperature(temperature)

    study = Scheduled("Study", presets=["home", "hold"])
    await add(hass, "climate", "Kitchen", study)
    await settle(hass, guests={"thermostats": [HALL, "climate.study"]})
    await house.nana.visit()
    assert await house.nana.ask("warmer", "climate.study") is True and study._attr_preset_mode == "hold"
    await house.later(minutes=61)
    assert study.did == [20, "home"]


async def test_it_still_goes_back_once_the_guest_has_gone(hass, cold):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    (nana,) = (await house.ask())["result"]["guests"]
    await house.ask("/remove", guest=nana["id"])
    await settle(hass, guests={"on": False, "thermostats": []})
    await house.later(minutes=61)
    assert house.now() == 18


@pytest.mark.parametrize("how", ["removed", "disabled"])
async def test_it_goes_back_at_once_if_there_will_be_nobody_to_do_it(hass, cold, hass_storage, how):
    house = await cold()
    await house.nana.ask("warmer", HALL)
    entry = entry_of(hass)
    if how == "removed":
        await hass.config_entries.async_remove(entry.entry_id)
    else:
        await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert house.now() == 18
    if how == "removed":
        assert not [name for name in hass_storage if name.endswith(".guest_heat")]
