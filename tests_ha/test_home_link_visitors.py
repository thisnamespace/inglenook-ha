"""Keeping a room warmer for a visitor, asked for from a linked adult's phone, through a real Home
Assistant. Everybody and everything is invented."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import CoreState
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pretend import linked, why  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_home_control import add
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook.const import CONF_CLIMATE_MAX, CONF_CLIMATE_MIN, CONF_PHONES
from custom_components.inglenook.link_shared import LINK


@pytest.fixture
def expected_lingering_timers():
    return True


class Radiator(ClimateEntity):
    _attr_should_poll = False
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes, _attr_hvac_mode = [HVACMode.HEAT, HVACMode.OFF], HVACMode.HEAT
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_target_temperature = 17.0

    def __init__(self, name):
        self._attr_name = self._attr_unique_id = name
        self.broken = False

    async def async_set_temperature(self, temperature, **_):
        if self.broken:
            raise RuntimeError("not today")
        self._attr_target_temperature = temperature
        self.async_write_ha_state()

    def by_hand(self, to):
        self._attr_target_temperature = to
        self.async_write_ha_state()


def _day(ahead):
    return (dt_util.now().date() + timedelta(days=ahead)).isoformat()


@pytest.fixture
def spare(hass, linked):  # noqa: F811
    async def start(kinds=("visitors",), **options):
        assert await async_setup_component(hass, "climate", {})
        real = dict(hass.services._services["climate"])
        it = await linked(**{CONF_CLIMATE_MIN: 16, CONF_CLIMATE_MAX: 21, **options})
        hass.services._services["climate"] = real  # the shared home puts a pretend one in its place
        radiator = Radiator("Spare radiator")
        await add(hass, "climate", "Spare room", radiator)
        room = ar.async_get(hass).async_get_area_by_name("Spare room").id
        phone = await it.phone(kinds=kinds)

        async def ask(**body):
            return await phone.ask("visitors", {"once": str(uuid4()), **body})

        async def add_one(first, last, to, **more):
            return await ask(add={"room": room, "from": _day(first), "until": _day(last), "temperature": to, **more})

        async def look():
            await hass.data[LINK].extras._visitors.async_look()

        return SimpleNamespace(it=it, phone=phone, radiator=radiator, room=room, ask=ask, add=add_one, look=look, now=lambda: radiator._attr_target_temperature)

    return start


async def test_a_visitors_room_is_warmed_and_put_back(hass, spare, no_provider, freezer):
    its = await spare()
    assert (await its.phone.ask("visitors")) == {"rooms": [{"id": its.room, "name": "Spare room", "min": 16, "max": 21}], "visitors": []}
    answer = await its.add(1, 3, 30)
    assert answer["result"] == {"ok": True} and answer["visitors"] == [{"room": its.room, "from": _day(1), "until": _day(3), "temperature": 30.0}] and its.now() == 17
    freezer.tick(timedelta(days=1))
    await its.look()
    assert its.now() == 21  # the home's own limit
    assert "visitor" not in str(await its.it.board()).casefold() and "Spare" not in str(await its.it.board())
    assert await hass.config_entries.async_reload(its.it.entry.entry_id)  # a restart half way through
    await hass.async_block_till_done()
    freezer.tick(timedelta(days=2))
    await its.look()
    assert its.now() == 21
    freezer.tick(timedelta(days=1))
    await its.look()
    assert its.now() == 17 and hass.data[LINK].extras._stays == {}


async def test_what_somebody_has_turned_since_is_left_alone(spare, no_provider):
    its = await spare()
    await its.add(0, 3, 20)
    assert its.now() == 20
    its.radiator.by_hand(18.5)
    await its.look()
    assert its.now() == 18.5
    await its.ask(end=its.room)
    assert its.now() == 18.5


@pytest.mark.parametrize("how", ["phone", "leave", "unticked", "switched off", "removed", "a child since"])
async def test_every_way_it_can_end_puts_it_back(hass, spare, no_provider, how):
    its = await spare()
    await its.add(0, 3, 20)
    await its.add(0, 4, 19)  # changed their minds
    assert its.now() == 19
    entry = its.it.entry
    (sub,) = [each for each in entry.subentries.values() if each.unique_id == its.phone.kept["phone"]]
    if how == "phone":
        assert (await its.ask(end=its.room))["visitors"] == []
    elif how == "leave":
        await its.phone.ask("leave")
    elif how == "unticked":
        hass.config_entries.async_update_subentry(entry, sub, data={**sub.data, "kinds": []})
    elif how == "a child since":
        hass.config_entries.async_update_entry(entry, options={**entry.options, "children": {"older_names": ["Sam"]}})
    elif how == "switched off":
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_PHONES: {"on": False}})
    else:
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert its.now() == 17


async def test_one_that_cant_be_reached_is_tried_again(spare, no_provider):
    its = await spare()
    await its.add(0, 3, 20)
    its.radiator.broken = True
    assert (await its.ask(end=its.room))["result"]["ok"] and its.now() == 20
    assert (await its.add(0, 3, 19))["result"] == {"ok": False, "why": "failed"}  # or what it was before would be lost
    its.radiator.broken = False
    await its.look()
    assert its.now() == 17


async def test_asking_again_after_a_lost_answer_does_it_once(spare, no_provider):
    its = await spare()
    assert (await its.add(0, 3, 20))["result"] == {"ok": True}
    body = {"once": "one tap", "end": its.room}
    assert (await its.phone.ask("visitors", body))["result"] == {"ok": True}
    await its.add(0, 3, 20)
    assert (await its.phone.ask("visitors", body))["result"] == {"ok": True, "again": True} and its.now() == 20


@pytest.mark.parametrize("change, no", [
    ({"room": "nowhere"}, "not_allowed"), ({"room": None}, "not_clear"), ({"from": "soon"}, "not_clear"), ({"until": None}, "not_clear"), ({"from": "2020-01-01", "until": "2020-01-02"}, "not_clear"),
    ({"temperature": None}, "not_clear"), ({"temperature": "21"}, "not_clear"), ({"temperature": True}, "not_clear"), ({"temperature": 10**400}, "not_clear"), ({"until": "2999-01-01"}, "not_clear"),
])
async def test_a_visit_that_makes_no_sense(spare, no_provider, change, no):
    its = await spare()
    assert (await its.add(0, 2, 20, **change))["result"] == {"ok": False, "why": no} and its.now() == 17


@pytest.mark.parametrize("body", [{"add": 5}, {"add": []}, {"end": 5}, {"end": None}])
async def test_nor_what_isnt_one_at_all(spare, no_provider, body):
    its = await spare()
    assert (await its.ask(**body))["result"] == {"ok": False, "why": "not_clear"}
    assert (await its.phone.ask("visitors", {"end": its.room}))["result"] == {"ok": False, "why": "not_clear"}  # with no word of its own


async def test_only_when_its_ticked(hass, spare, no_provider):
    its = await spare(kinds=("heating",))
    assert await why(its.add(0, 2, 20)) == (403, "not_allowed") and its.now() == 17
    pip = await its.it.phone("Pip", adult=False, kinds=["visitors", "charts", "spoken"])
    for kind in ("visitors", "charts", "spoken"):
        assert await why(pip.ask(kind)) == (403, "not_allowed")
    assert await pip.ask("things") == {"on": False}


async def test_what_else_a_phone_may_do_is_with_its_things(spare, no_provider):
    its = await spare(kinds=("visitors", "charts"))
    assert await its.phone.ask("things") == {"on": False, "also": ["charts", "visitors"]}


async def test_after_a_backup_none_of_it_until_somebody_has_looked(hass, spare, no_provider):
    from custom_components.inglenook import home_link_door as door

    its = await spare(kinds=("visitors", "charts", "spoken"))
    door._beside(hass, its.it.entry.entry_id).unlink()
    await hass.config_entries.async_reload(its.it.entry.entry_id)
    await hass.async_block_till_done()
    for kind in ("visitors", "charts", "spoken"):
        assert await why(its.phone.ask(kind)) == (403, "not_allowed")


async def test_five_rooms_and_no_more(hass, spare, no_provider):
    its = await spare()
    hass.data[LINK].extras._stays.update({f"room {n}": {"room": f"room {n}", "from": _day(9), "until": _day(9), "temperature": 20.0, "by": its.phone.kept["phone"], "set": {}} for n in range(5)})
    assert (await its.add(0, 2, 20))["result"] == {"ok": False, "why": "full"} and its.now() == 17


async def test_a_radiator_that_is_late_after_a_restart_is_still_put_back(hass, spare, no_provider, freezer):
    """Home Assistant can be up before the radiator is."""
    its = await spare()
    await its.add(0, 1, 20)
    kept = its.radiator.hass.states.get("climate.spare_radiator")
    hass.states.async_remove("climate.spare_radiator")
    freezer.tick(timedelta(days=2))
    await its.look()
    hass.set_state(CoreState.starting)
    await its.look()
    assert hass.data[LINK].extras._stays
    hass.set_state(CoreState.running)
    hass.states.async_set("climate.spare_radiator", kept.state, kept.attributes)
    await its.look()
    assert its.now() == 17 and hass.data[LINK].extras._stays == {}


async def test_one_that_has_been_taken_away_for_good_isnt_waited_for(hass, spare, no_provider, freezer):
    its = await spare()
    await its.add(0, 1, 20)
    er.async_get(hass).async_remove("climate.spare_radiator")
    await hass.async_block_till_done()
    freezer.tick(timedelta(days=2))
    hass.set_state(CoreState.starting)
    await its.look()
    assert hass.data[LINK].extras._stays  # not yet: nothing's certain until Home Assistant is up
    hass.set_state(CoreState.running)
    await its.look()
    assert hass.data[LINK].extras._stays == {}
