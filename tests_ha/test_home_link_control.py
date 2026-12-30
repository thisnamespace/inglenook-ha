"""From a sealed message to a real lamp and a real lock, and every way that must not get there.
The two halves by themselves are in test_home_link.py and test_home_control.py."""
import asyncio
import json
import logging
from datetime import timedelta
from unittest.mock import patch

import pytest
from pretend import ago, linked, pretend, why  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_home_control import DOORS, house, untouched  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import home_control
from custom_components.inglenook.const import CONF_CHILDREN, CONF_PHONES, PHONE

EVERY = {"kinds": ["light", "music", "heating", "blind", "scene", "automations"], "things": sorted(DOORS)}
UNLOCK = {"thing": "lock.front_door", "act": "unlock"}


@pytest.fixture
def expected_lingering_timers():
    return True


@pytest.fixture
def both(hass, house, linked):  # noqa: F811
    async def start(**options):
        real = {domain: dict(every) for domain, every in hass.services._services.items()}
        it = await linked(**options)
        for domain in ("light", "lock", "cover", "alarm_control_panel"):  # the shared home puts pretend ones in their place
            hass.services._services[domain] = real[domain]
        return it, await it.phone(**EVERY)

    return start


async def _go(phone, given, **more):
    body = {**UNLOCK, "pass": given, "checked": "biometric", "checked_at": ago(), **more}
    return (await phone.ask("secure", body))["results"][0]


async def test_a_lamp_and_a_lock(house, both, no_provider, caplog):  # noqa: F811
    it, sam = await both()
    there = await sam.ask("things")
    assert there["on"] and {"light.lamp", "lock.front_door"} <= {each["id"] for each in there["things"]}
    (lamp,) = (await sam.ask("control", {"do": [{"thing": "light.lamp", "act": "on"}]}))["results"]
    assert lamp["ok"] and lamp["state"]["on"] and house.lamp.did
    given = await sam.ask("ready", UNLOCK)
    assert given["life"] == 15 and len(pretend.un64(given["pass"])) >= 32 and untouched(house)
    with caplog.at_level(logging.INFO):
        done = await _go(sam, given["pass"])
    assert done["ok"] and done["state"]["secure"] is False and "A pretend phone" in caplog.text and given["pass"] not in caplog.text


async def test_what_the_contract_says_must_be_refused(house, both, no_provider):  # noqa: F811
    it, sam = await both()
    (sent,) = (await sam.ask("control", {"do": [UNLOCK]}))["results"]  # a lock sent as a lamp is
    assert (sent["ok"], sent["why"]) == (False, "not_allowed")
    first = (await sam.ask("ready", UNLOCK))["pass"]
    assert (await _go(sam, first, thing="cover.garage_door", act="open"))["why"] == "expired"  # for another door
    assert (await _go(sam, first))["why"] == "expired"  # and that used it up
    assert untouched(house)
    given = (await sam.ask("ready", UNLOCK))["pass"]
    assert (await _go(sam, given))["ok"] and (await _go(sam, given))["why"] == "expired"  # twice
    assert [each[0] for each in house.lock.did] == ["unlock"]


async def test_the_same_unlock_played_back(house, both, no_provider):  # noqa: F811
    it, sam = await both()
    given = (await sam.ask("ready", UNLOCK))["pass"]
    raw = sam.write("secure", {**UNLOCK, "pass": given, "checked": "biometric", "checked_at": ago()}, t=ago())
    found = await asyncio.gather(*(sam.post("secure", raw) for _ in range(5)))
    assert sorted(status for status, _ in found) == [200, 409, 409, 409, 409] and len(house.lock.did) == 1


async def test_a_pass_is_for_one_phone_and_ends_with_a_reload(hass, house, both, no_provider):  # noqa: F811
    it, sam = await both()
    jo = await it.phone("Jo", **EVERY)
    given = (await sam.ask("ready", UNLOCK))["pass"]
    assert (await _go(jo, given))["why"] == "expired"
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert (await _go(sam, given))["why"] == "expired" and untouched(house)


@pytest.mark.parametrize("how", ["unticked", "a child since", "taken back", "a backup put back", "phones off"])
async def test_the_moment_it_may_not(hass, house, both, no_provider, how):  # noqa: F811
    """With a pass already in its hand."""
    from custom_components.inglenook import home_link_door as door

    it, sam = await both()
    given = (await sam.ask("ready", UNLOCK))["pass"]
    (its,) = [each for each in it.entry.subentries.values() if each.subentry_type == PHONE]
    if how == "unticked":
        hass.config_entries.async_update_subentry(it.entry, its, data={**its.data, "things": []})
    elif how == "a child since":
        hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_CHILDREN: {"older_names": ["Sam"]}})
    elif how == "taken back":
        hass.config_entries.async_remove_subentry(it.entry, its.subentry_id)
    elif how == "phones off":
        hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {"on": False}})
    else:
        door._beside(hass, it.entry.entry_id).unlink()
        await hass.config_entries.async_reload(it.entry.entry_id)
    # At once, before anything has been loaded again, and after
    for _ in range(2):
        try:
            assert not (await _go(sam, given))["ok"]
        except pretend.HomeSaidNo as no:
            assert no.status in (403, 404, 429)
        except pretend.NotFromHome:
            pass  # switched off altogether
        await hass.async_block_till_done()
    assert untouched(house)


async def test_before_the_yes_nothing_moves(house, linked, no_provider):  # noqa: F811
    from pretend import OverTheWeb

    it = await linked()
    code, thief = await it.code(), OverTheWeb(it.web)
    await thief.link(code.text)
    for kind, body in (("ready", UNLOCK), ("control", {"do": [{"thing": "light.lamp", "act": "on"}]}), ("automations", {"act": "list"})):
        assert await why(thief.ask(kind, body)) == (403, "not_allowed")
    assert await code.answer("yes") == "linked"
    assert await thief.ask("things") == {"on": False} and untouched(house) and not house.lamp.did  # a yes ticks nothing


async def test_an_automation_goes_with_its_phone(hass, house, both, no_provider, hass_storage):  # noqa: F811
    it, sam = await both()
    its = {"id": "6f1d2c3b-0a9e-4d5c-8b7a-112233445566", "when": {"type": "time", "at": "07:00", "days": []}, "do": [{"thing": "light.lamp", "act": "on"}], "paused": False}
    assert (await sam.ask("automations", {"act": "add", "automation": its}))["automations"] == [its]
    assert await why(sam.ask("automations", {"act": "add", "automation": {**its, "do": [UNLOCK]}})) == (403, "not_allowed")
    await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert (await sam.ask("automations", {"act": "list"}))["automations"] == [its]
    assert await sam.ask("leave") == {"deleted": True}
    await hass.async_block_till_done()
    assert its["id"] not in str(hass_storage)


async def test_it_is_all_kept_when_phones_are_switched_off_and_on(hass, house, both, no_provider, freezer):  # noqa: F811
    """But nothing one of them made goes off in the meantime."""
    it, sam = await both()
    its = {"id": "6f1d2c3b-0a9e-4d5c-8b7a-112233445566", "when": {"type": "time", "at": "07:00", "days": []}, "do": [{"thing": "light.lamp", "act": "on"}], "paused": False}
    await sam.ask("automations", {"act": "add", "automation": its})
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, CONF_PHONES: {"on": False}})
    await hass.async_block_till_done()
    for _ in range(26):
        freezer.tick(timedelta(hours=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert not house.lamp.did


async def test_what_may_be_ticked(hass, house, both, no_provider):  # noqa: F811
    it, _sam = await both()
    (its,) = [each for each in it.entry.subentries.values() if each.subentry_type == PHONE]
    form = await hass.config_entries.subentries.async_init((it.entry.entry_id, PHONE), context={"source": "reconfigure", "subentry_id": its.subentry_id})
    offered = {each["value"] for key, box in form["data_schema"].schema.items() if key == "things" for each in box.config["options"]}
    assert offered == {*DOORS, "cover.garage"}  # the shared home has one too
    done = await hass.config_entries.subentries.async_configure(form["flow_id"], {"kinds": [], "things": ["lock.front_door"]})
    assert done["reason"] == "reconfigure_successful"
    assert list(dict(it.entry.subentries[its.subentry_id].data)["things"]) == ["lock.front_door"]


async def test_nothing_about_it_reaches_a_model_or_the_screen(hass, house, both, provider):  # noqa: F811
    it, sam = await both()
    await _go(sam, (await sam.ask("ready", UNLOCK))["pass"])
    assert "Front door" not in json.dumps(await it.board()) and not provider.requests


async def test_a_slow_home_still_answers(house, both, no_provider):  # noqa: F811
    it, sam = await both()
    house.lock.slow = 1.0
    with patch.object(home_control, "ANSWER_WITHIN", 0.1):
        done = await _go(sam, (await sam.ask("ready", UNLOCK))["pass"])
    assert not done["ok"] and done["why"] == "failed"
    assert (await sam.ask("things"))["on"]


async def test_a_tick_stays_with_its_own_lock(hass, house, both, no_provider):  # noqa: F811
    from homeassistant.helpers import entity_registry as er
    from test_home_control import Lock, add

    it, sam = await both()
    registry = er.async_get(hass)
    safe = Lock("Safe")
    await add(hass, "lock", "Study", safe)
    registry.async_update_entity("lock.front_door", new_entity_id="lock.old_door")
    await hass.async_block_till_done()
    registry.async_update_entity(safe.entity_id, new_entity_id="lock.front_door")
    await hass.async_block_till_done()
    assert await why(sam.ask("ready", UNLOCK)) == (403, "not_allowed")  # that's the safe now
    listed = {each["id"] for each in (await sam.ask("things"))["things"] if each["kind"] == "lock"}
    assert listed == {"lock.old_door"} and not safe.did


async def test_a_lock_that_was_taken_away_and_another_given_its_name(hass, house, both, no_provider):  # noqa: F811
    from homeassistant.helpers import entity_registry as er
    from test_home_control import Lock, add

    it, sam = await both()
    er.async_get(hass).async_remove("lock.front_door")
    await hass.async_block_till_done()
    other = Lock("Front door")
    other._attr_unique_id = "another lock altogether"
    await add(hass, "lock", "Study", other)
    assert other.entity_id == "lock.front_door" and await why(sam.ask("ready", UNLOCK)) == (403, "not_allowed")


async def test_one_phone_waiting_doesnt_keep_the_others_out(hass, house, both, no_provider):  # noqa: F811
    it, sam = await both()
    jo = await it.phone("Jo", **EVERY)
    house.lamp.deaf = True
    with patch.object(home_control, "ANSWER_WITHIN", 6):
        raws = [sam.write("control", {"do": [{"thing": "light.lamp", "act": "on"}]}, t=ago()) for _ in range(24)]
        waiting = [asyncio.create_task(sam.post("control", raw)) for raw in raws]
        async with asyncio.timeout(5):  # however slow this machine is
            while not house.lamp.did:
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        begun = asyncio.get_running_loop().time()
        assert 0 < len(house.lamp.did) <= 3  # and only a few of them are being done
        assert (await jo.ask("ready", UNLOCK))["pass"] and asyncio.get_running_loop().time() - begun < 4
        assert {status for status, _ in await asyncio.gather(*waiting)} <= {200, 409, 429}
