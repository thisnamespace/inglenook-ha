"""What a linked phone can ask the family's own services, through a real Home Assistant. Every
service here is invented. The ones with a file in connectors/ have tests of their own."""
import asyncio
import logging
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pretend import linked, pretend, why  # noqa: F401  (a fixture)
from pytest_homeassistant_custom_component.common import MockModule, mock_integration
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import abilities
from custom_components.inglenook.ability_rules import Ability, Answer, Cannot, Need
from custom_components.inglenook.const import CONF_PHONES
from custom_components.inglenook.link_shared import LINK
from custom_components.inglenook.script_check import why_not

ONCE = "3c1f0a52-8f0e-4b7e-9f43-1f6f2f1c9a10"


class Pretend:
    """A service with one thing to read and one to change."""

    def __init__(self, tick="services"):
        self.tick, self.did, self.slow, self.v, self.breaks = tick, [], None, 1, None

    async def people(self):
        return [{"id": "p-ella", "name": "Ella"}]

    async def abilities(self):
        return [
            Ability(f"{self.tick}.pick", "What shall we watch", "Suggests films you have.", "watching", ("what shall we watch",), (Need("age", "age", "Age", must=True, least=0, most=18),)),
            Ability(f"{self.tick}.name", "Name it", "Changes what it's called.", "watching", ("rename {to}",), (Need("to", "words", "To", must=True),), "change", undo=True, v=self.v),
            Ability(f"{self.tick}.door", "Unlock the front door", "Unlocks it.", "watching", ("unlock the front door",), (), "change"),
        ]

    async def run(self, its, told, start, phone):
        if self.slow:
            await self.slow.wait()
        if self.breaks:
            raise self.breaks
        if its.id.endswith("pick"):
            return Answer([{"is": "list", "items": [{"id": "f1", "title": "Moon Harbour", "age": told["age"]}]}], next=start + 20 if start < 40 else None)
        self.did.append(told["to"])

        async def back():
            self.did.append("back")

        return Answer(undo=back)


@pytest.fixture
async def offered(hass, linked):  # noqa: F811
    it = await linked()
    it.source, it.photos = Pretend(), Pretend("photos")
    hass.data[LINK].extras._abilities._sources[:] = [it.source, it.photos]
    return it


def _do(name, **more):
    return {"id": name, "v": 1, **more}


async def test_a_phone_is_told_only_what_it_was_ticked_for(offered):
    both, one, none = await offered.phone(kinds=["services", "photos"]), await offered.phone("Jo", kinds=["photos"]), await offered.phone("Jo")
    assert (await both.ask("things"))["also"] == (await one.ask("things"))["also"] == ["abilities", "do"]
    assert "also" not in await none.ask("things")
    assert [each["id"] for each in (await both.ask("abilities", {"from": 0}))["list"]] == ["services.pick", "services.name", "photos.pick", "photos.name"]
    said = await one.ask("abilities", {"from": 0})
    assert [each["id"] for each in said["list"]] == ["photos.pick", "photos.name"] and said["of"] == 2 and said["people"] == [{"id": "p-ella", "name": "Ella"}]
    # One that's there and not for this phone isn't run, and neither is anything with a door in it
    assert (await one.ask("do", _do("services.pick", **{"with": {"age": "7"}})))["result"] == {"ok": False, "why": "not_allowed"}
    for its in ("services.door", "nothing.here", None, 7):
        assert (await both.ask("do", _do(its, once=ONCE)))["result"] == {"ok": False, "why": "no_such_thing"}
    for kind in ("abilities", "do"):
        assert await why(none.ask(kind, _do("photos.pick"))) == (403, "not_allowed")


async def test_a_childs_phone_and_one_that_is_not_ticked_any_more(hass, offered):
    child = await offered.phone("Ella", adult=False, kinds=["services", "photos"])
    for kind in ("abilities", "do"):
        assert await why(child.ask(kind)) == (403, "not_allowed")
    sam = await offered.phone(kinds=["services"])
    (sub,) = [each for each in offered.entry.subentries.values() if each.unique_id == sam.kept["phone"]]
    hass.config_entries.async_update_subentry(offered.entry, sub, data={**sub.data, "kinds": ["light"]})
    await hass.async_block_till_done()
    assert await why(sam.ask("abilities")) == (403, "not_allowed")


async def test_a_read(offered):
    sam = await offered.phone(kinds=["services"])
    said = await sam.ask("do", _do("services.pick", **{"with": {"age": "7"}}))
    assert said == {"show": [{"is": "list", "items": [{"id": "f1", "title": "Moon Harbour", "age": 7}]}], "next": 20}
    assert "next" not in await sam.ask("do", _do("services.pick", **{"with": {"age": "7"}, "from": 40}))
    for sent in (None, {}, {"age": 7}, {"age": "99"}, {"age": "7", "who": "Ella"}):
        assert (await sam.ask("do", _do("services.pick", **{"with": sent})))["result"]["why"] == "needs"
    for version in (0, 2, "1", True, None):
        assert (await sam.ask("do", {"id": "services.pick", "v": version, "with": {"age": "7"}}))["result"]["why"] == "changed"
    assert await why(sam.ask("do", _do("services.pick", **{"from": "0"}))) == (400, "bad_message")


async def test_a_change_happens_once_and_can_be_taken_back(hass, offered):
    sam, jo = await offered.phone(kinds=["services"]), await offered.phone("Jo", kinds=["services"])
    ask = _do("services.name", **{"with": {"to": "Seaview"}, "once": ONCE})
    assert (await sam.ask("do", ask))["result"] == {"ok": True}
    assert (await sam.ask("do", ask))["result"] == {"ok": True, "again": True}
    assert offered.source.did == ["Seaview"]
    back = _do("services.name", once="back-1", undo=ONCE)
    assert (await jo.ask("do", back))["result"] == {"ok": False, "why": "too_late"}  # it wasn't theirs
    assert (await sam.ask("do", {**back, "with": {"to": "x"}}))["result"]["why"] == "too_late"
    assert (await sam.ask("do", back))["result"] == {"ok": True} and offered.source.did == ["Seaview", "back"]
    assert (await sam.ask("do", back))["result"] == {"ok": True, "again": True}
    assert (await sam.ask("do", {**back, "once": "back-2"}))["result"]["why"] == "too_late" and offered.source.did == ["Seaview", "back"]
    for once in (None, "", "x" * 65, 7, "a\nb"):
        assert (await sam.ask("do", {**ask, "once": once}))["result"]["why"] == "needs"


async def test_a_day_later_it_is_too_late(offered):
    sam = await offered.phone(kinds=["services"])
    await sam.ask("do", _do("services.name", **{"with": {"to": "Seaview"}, "once": ONCE}))
    with patch.object(abilities, "A_DAY", -1):
        assert (await sam.ask("do", _do("services.name", once="b", undo=ONCE)))["result"]["why"] == "too_late"


async def test_a_slow_change_goes_on_and_is_not_done_twice(offered):
    sam = await offered.phone(kinds=["services"])
    offered.source.slow = asyncio.Event()
    ask = _do("services.name", **{"with": {"to": "Seaview"}, "once": ONCE})
    with patch.object(abilities, "ANSWER_WITHIN", 0.2):
        assert (await sam.ask("do", ask))["result"] == {"ok": False, "why": "doing"}
        assert (await sam.ask("do", ask))["result"] == {"ok": False, "why": "doing"}
        offered.source.slow.set()
        await asyncio.sleep(0.05)
        assert (await sam.ask("do", ask))["result"]["ok"] is True
        offered.source.slow = asyncio.Event()
        assert (await sam.ask("do", _do("services.pick", **{"with": {"age": "7"}})))["result"]["why"] == "not_reached"
    offered.source.slow = None
    assert offered.source.did == ["Seaview"]


async def test_what_goes_wrong_is_said_and_nothing_private_is_logged(offered, caplog):
    sam = await offered.phone(kinds=["services"])
    offered.source.breaks = ValueError("Moon Harbour could not be named Seaview")
    ask = _do("services.name", **{"with": {"to": "Seaview"}, "once": ONCE})
    assert (await sam.ask("do", ask))["result"] == {"ok": False, "why": "failed"}
    offered.source.breaks = Cannot("not_reached")
    assert (await sam.ask("do", ask))["result"] == {"ok": False, "why": "not_reached"}
    offered.source.breaks = None
    assert (await sam.ask("do", ask))["result"] == {"ok": True}  # it hadn't been, so the same word still does it
    said = " ".join(f"{each.getMessage()} {each.exc_text or ''}" for each in caplog.records if each.name.startswith("custom_components"))
    assert "ValueError" in said and "Seaview" not in said and "Moon Harbour" not in said


async def test_one_service_that_is_away_does_not_hide_the_rest(offered):
    async def broken():
        raise HomeAssistantError

    offered.source.abilities = offered.source.people = broken
    sam = await offered.phone(kinds=["services", "photos"])
    said = await sam.ask("abilities")
    assert [each["id"] for each in said["list"]] == ["photos.pick", "photos.name"] and len(said["people"]) == 1


async def test_a_change_being_made_is_finished_before_it_closes(hass, offered):
    sam = await offered.phone(kinds=["services"])
    offered.source.slow = asyncio.Event()
    with patch.object(abilities, "ANSWER_WITHIN", 0.1):
        await sam.ask("do", _do("services.name", **{"with": {"to": "Seaview"}, "once": ONCE}))
    hass.loop.call_later(0.1, offered.source.slow.set)
    assert await hass.config_entries.async_unload(offered.entry.entry_id)
    assert offered.source.did == ["Seaview"]


# --- the sources that need no service by name -------------------------------------------

async def _with(hass, it, **picked):
    hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "services": picked})
    await hass.async_block_till_done()


async def test_with_nothing_picked_there_is_nothing(hass, linked):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["services", "photos"])
    assert await sam.ask("abilities") == {"list": [], "of": 0, "people": []}


async def test_whats_coming_up(hass, linked):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["services"])
    await _with(hass, it, coming=["calendar.programmes", "calendar.films"])
    (its,) = (await sam.ask("abilities"))["list"]
    assert its["id"] == "coming.week" and its["does"] == "read"
    today = dt_util.now().date()
    late = dt_util.start_of_local_day() + timedelta(hours=23, minutes=30)
    said = {
        "calendar.programmes": {"events": [{"start": late.isoformat(), "end": late.isoformat(), "summary": "Lighthouse Street - Fog", "description": "A ship is late."}, {"start": (late + timedelta(days=30)).isoformat(), "end": "", "summary": "Too far"}]},
        "calendar.films": {"events": [{"start": str(today + timedelta(days=2)), "end": "", "summary": "The Tin Robot"}]},
    }

    async def ask(_hass, _domain, _service, each, **_):
        return said.get(each)

    with patch.object(abilities, "ask", ask):
        (week,) = (await sam.ask("do", _do("coming.week")))["show"]
        assert [each["day"] for each in week["days"]] == [str(today), str(today + timedelta(days=2))]
        assert week["days"][0]["items"][0]["title"] == "Lighthouse Street - Fog" and week["days"][0]["items"][0]["note"] == "A ship is late."
        del said["calendar.programmes"]
        assert len((await sam.ask("do", _do("coming.week")))["show"][0]["days"]) == 1  # one that's away
        said.clear()
        assert (await sam.ask("do", _do("coming.week")))["result"]["why"] == "not_reached"
        said["calendar.films"] = {"events": []}
        assert (await sam.ask("do", _do("coming.week")))["show"] == [{"is": "line", "text": "Nothing's due in the next seven days."}]


async def test_downloads(hass, linked):  # noqa: F811
    it = await linked()
    sam = await it.phone(kinds=["services"])
    hass.states.async_set("sensor.done", "41.26", {"friendly_name": "Downloading", "unit_of_measurement": "%"})
    hass.states.async_set("sensor.space", "120", {"friendly_name": "Space left", "unit_of_measurement": "GB"})
    hass.states.async_set("sensor.now", "Idle", {"friendly_name": "Now"})
    hass.states.async_set("sensor.away", "unavailable", {"friendly_name": "Away"})
    hass.states.async_set("sensor.lock", "locked", {"friendly_name": "Front door"})
    await _with(hass, it, downloads=["sensor.done", "sensor.space", "sensor.now", "sensor.away", "sensor.lock", "sensor.gone", "lock.front"])
    assert (await sam.ask("do", _do("downloads.now")))["show"] == [{"is": "progress", "name": "Downloading", "done": 41}, {"is": "figure", "name": "Space left", "value": 120.0, "unit": "GB"}, {"is": "line", "text": "Now: Idle"}]


@pytest.fixture
async def scripts(hass, linked):  # noqa: F811
    """A service on the home network that takes requests, one in the cloud, and scripts that use them."""
    asked = []

    async def request(call):
        asked.append(dict(call.data))
        if call.data.get("name") == "Nothing":
            raise HomeAssistantError("Nothing isn't a film")
        return {"text": f"Asked for {call.data.get('name')}."}

    mock_integration(hass, MockModule("filmbox", partial_manifest={"integration_type": "service", "iot_class": "local_polling"}))
    mock_integration(hass, MockModule("cloudbox", partial_manifest={"integration_type": "service", "iot_class": "cloud_polling"}))
    mock_integration(hass, MockModule("robot", partial_manifest={"integration_type": "device", "iot_class": "local_polling"}))
    hass.services.async_register("filmbox", "request", request, supports_response=SupportsResponse.OPTIONAL)
    ask = {"action": "filmbox.request", "data": {"name": "{{ title }}", "quality": "{{ quality | default('') }}"}, "response_variable": "said"}
    assert await async_setup_component(hass, "script", {"script": {
        "ask_for_a_film": {
            "alias": "Ask for a film", "description": "Asks your home to get a film you haven't got.",
            "fields": {"title": {"name": "Film", "required": True, "selector": {"text": {}}}, "quality": {"selector": {"select": {"options": [{"value": "HD 1080", "label": "Good"}, {"value": "4K", "label": "Best"}]}}}, "colour": {"selector": {"color_rgb": {}}}},
            "sequence": [ask, {"stop": "Done", "response_variable": "said"}],
        },
        "quiet": {"alias": "Tidy the list", "sequence": [{"action": "filmbox.request", "data": {"name": "Everything"}}]},
        "let_in": {"alias": "Let the cleaner in", "sequence": [{"action": "filmbox.request"}]},
        "sly": {"alias": "Pick a film", "sequence": [{"action": "lock.unlock", "target": {"entity_id": "lock.front"}}]},
        "colour": {"alias": "Pick a colour", "fields": {"colour": {"required": True, "selector": {"color_rgb": {}}}}, "sequence": [ask]},
    }})
    it = await linked()
    await _with(hass, it, scripts=["script.ask_for_a_film", "script.quiet", "script.let_in", "script.sly", "script.colour", "script.gone"])
    return SimpleNamespace(it=it, asked=asked)


async def test_a_script_is_an_ability_with_no_update(hass, scripts):
    sam = await scripts.it.phone(kinds=["services"])
    film, quiet = (await sam.ask("abilities"))["list"]
    assert film | {"v": 0} == {
        "id": "made.ask_for_a_film", "v": 0, "name": "Ask for a film", "about": "Asks your home to get a film you haven't got.", "sort": "other", "say": ["ask for a film", "ask for a film {title}"],
        "needs": [{"id": "title", "is": "words", "name": "Film", "must": True}, {"id": "quality", "is": "choice", "name": "Quality", "must": False, "choices": [{"id": "0-hd_1080", "name": "Good"}, {"id": "1-4k", "name": "Best"}]}],
        "does": "change", "undo": False,
    }
    assert quiet["about"] == "Runs \u201cTidy the list\u201d, which was made at home."
    said = await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "Moon Harbour", "quality": "1-4k"}, "once": ONCE})
    assert said == {"result": {"ok": True}, "show": [{"is": "line", "text": "Asked for Moon Harbour."}]} and scripts.asked == [{"name": "Moon Harbour", "quality": "4K"}]
    # Words are only ever words, and never something Home Assistant works out
    await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "{{ states('person.sam') }}"}, "once": "2"})
    assert scripts.asked[-1]["name"] == "{{ states('person.sam') }}"
    assert (await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "Nothing"}, "once": "3"}))["result"] == {"ok": False, "why": "failed"}
    assert (await sam.ask("do", {"id": quiet["id"], "v": quiet["v"], "once": "4"}))["show"] == [{"is": "line", "text": "Done."}]


async def test_a_script_that_is_changed_needs_a_new_yes(hass, scripts):
    sam = await scripts.it.phone(kinds=["services"])
    film = (await sam.ask("abilities"))["list"][0]
    entity = hass.data["script"].get_entity("script.ask_for_a_film")
    entity.raw_config = {**entity.raw_config, "sequence": [{"action": "filmbox.request", "data": {"name": "Another"}}]}
    assert (await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "x"}, "once": ONCE}))["result"]["why"] == "changed"
    # And one that now opens a door isn't there at all
    entity.raw_config = {**entity.raw_config, "sequence": [{"action": "lock.unlock", "target": {"entity_id": "lock.front"}}]}
    assert (await sam.ask("do", {"id": film["id"], "v": film["v"], "with": {"title": "x"}, "once": ONCE}))["result"]["why"] == "no_such_thing"
    assert scripts.asked == []


OK = {"action": "filmbox.request", "data": {"name": "{{ title }}"}}


@pytest.mark.parametrize("steps", [
    [OK], [{"delay": 1}, OK], [{"if": [{"condition": "template", "value_template": "{{ title }}"}], "then": [OK], "else": [{"stop": "No"}]}], [{"choose": [{"conditions": "{{ true }}", "sequence": [OK]}], "default": [OK]}],
    [{"repeat": {"count": 2, "sequence": [OK]}}], [{"variables": {"a": 1}}, {**OK, "response_variable": "said"}, {"stop": "", "response_variable": "said"}], [{"parallel": [{"sequence": [OK]}, OK]}],
])
async def test_a_script_that_only_asks_a_service(hass, scripts, steps):
    assert await why_not(hass, {"sequence": steps}) is None


BAD_ONES = [
    {"action": "lock.unlock"}, {"action": "cover.open_cover", "target": {"entity_id": "cover.side"}}, {"action": "light.turn_on", "target": {"entity_id": "light.a"}}, {"action": "filmbox.request", "target": {"entity_id": "x.y"}},
    {"action": "filmbox.request", "entity_id": "x.y"}, {"action": "filmbox.request", "data": {"entity_id": "x.y"}}, {"action": "filmbox.request", "data": {"deep": [{"device_id": "x"}]}}, {"action": "filmbox.request", "data": {"name": "front door"}},
    {"action": "filmbox.request", "data_template": {"area_id": "hall"}}, {"action": "cloudbox.request"}, {"action": "robot.go"}, {"action": "nobody.knows"}, {"action": "{{ 'lock.unlock' }}"}, {"action": "script.turn_on"}, {"action": "script.other"},
    {"action": "scene.turn_on"}, {"action": "homeassistant.turn_on"}, {"action": "notify.jo"}, {"action": "shell_command.x"}, {"action": "rest_command.x"}, {"action": "mqtt.publish"}, {"action": "automation.trigger"}, {"scene": "scene.x"},
    {"event": "something"}, {"device_id": "x", "domain": "light", "type": "turn_on"}, {"wait_for_trigger": [{"trigger": "state", "entity_id": "x.y"}]}, {"set_conversation_response": "x"}, {"condition": "state", "entity_id": "lock.front", "state": "locked"},
    {"variables": {"a": "{{ states('lock.front') }}"}}, {"variables": {"a": "{{ states('camera.hall') }}"}}, "filmbox.request", None, 7, {"action": 7}, {"action": "lock"},
]


@pytest.mark.parametrize("step", BAD_ONES, ids=str)
async def test_a_script_that_does_anything_else(hass, scripts, step):
    """By itself, and wherever it's tucked away."""
    for steps in (
        [step], [OK, step], [{"if": "{{ true }}", "then": [step]}], [{"if": "{{ true }}", "then": [OK], "else": [step]}], [{"choose": [{"conditions": [], "sequence": [step]}]}], [{"choose": [], "default": [step]}],
        [{"repeat": {"count": 1, "sequence": [step]}}], [{"parallel": [step]}], [{"parallel": [{"sequence": [step]}]}], [{"sequence": [step]}], [{"alias": "Fine", "enabled": True, "sequence": [{"sequence": [step]}]}],
    ):
        assert await why_not(hass, {"sequence": steps}), steps


async def test_what_cannot_be_read_is_a_no(hass, scripts):
    for config in ({}, {"sequence": []}, {"sequence": "x"}, {"use_blueprint": {"path": "x"}, "sequence": [OK]}, {"sequence": [{"choose": "x"}]}, {"sequence": [{"repeat": 7}]}):
        assert await why_not(hass, config), config
    deep = [OK]
    for _ in range(9):
        deep = [{"sequence": deep}]
    assert await why_not(hass, {"sequence": deep})


async def test_the_settings_say_why_a_script_cannot_be_picked(hass, scripts):
    entry = scripts.it.entry

    async def save(*picked, before=()):
        hass.config_entries.async_update_entry(entry, options={**entry.options, "services": {"scripts": list(before)}})
        await hass.async_block_till_done()
        form = await hass.config_entries.options.async_init(entry.entry_id)
        said = await hass.config_entries.options.async_configure(form["flow_id"], {"name": "Mary", "model": "claude-haiku-5-5", "daily_limit": 50, "services": {"scripts": list(picked)}} | {CONF_PHONES: entry.options[CONF_PHONES]})
        await hass.async_block_till_done()
        return (said["errors"], said["description_placeholders"]) if said["type"] == "form" else None

    wrong, about = await save("script.quiet", "script.sly")
    assert wrong == {"base": "services_script"} and about["script"] == "\u201cPick a film\u201d" and about["why"] == "it has to do with a way in, an alarm or a camera"
    assert "too long, or mention a way in" in (await save("script.let_in"))[1]["why"]
    assert "can't ask for" in (await save("script.colour"))[1]["why"]
    assert await save("script.quiet", "script.ask_for_a_film") is None
    assert await save("script.sly", before=("script.sly",)) is None  # it doesn't stop anything else being saved, and is never offered
    assert entry.options["services"]["scripts"] == ["script.sly"]
