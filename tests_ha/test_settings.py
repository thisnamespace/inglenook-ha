"""Configure: a short menu that says how things are, and a page for each row. Nothing that was set
may be lost by moving it, and nothing on one page may be changed by saving another."""
import json
from pathlib import Path

import pytest
import voluptuous as vol
from homeassistant.helpers import area_registry as ar
from homeassistant.setup import async_setup_component
from settings import box, boxes, opened, save
from test_controls import _setup
from test_guests import SETTINGS
from test_screen import PICKED

from custom_components.inglenook import settings_menu as menu
from custom_components.inglenook.config_flow import InglenookOptionsFlow
from custom_components.inglenook.const import DOMAIN

WORDS = json.loads((Path(__file__).parents[1] / "custom_components/inglenook/translations/en.json").read_text())["options"]
FULL = {
    "name": "Mary", "controls": ["lights", "music"], "family": ["Ella", "Sam"], "private_words": ["Acorn"], "blocked_sites": ["example.com"], "asking": "learn", "daily_limit": 20, "model": "claude-haiku-5-5", "calendars": ["calendar.sam"], "lists": ["todo.jobs"],
    "climate_min": 16.0, "climate_max": 21.0, "children": {"younger_names": ["Ella"], "radio": True}, "aloud": {"quiet_from": "20:00:00", "quiet_to": "07:00:00"}, "cameras": {"cameras": ["camera.cot"], "minutes": 5},
    "screen": {**PICKED, "hooks": ["person.sam"], "picture_tv": "media_player.tv"}, "safety": {"emergency_number": "999", "listener": "Gran"}, "guests": {**SETTINGS, "on": True, "port": 8124, "wifi_name": "Acorn guests"},
    "phone_link": {"on": True, "who_counts": ["person.sam"], "spoken_rooms": []}, "services": {"downloads": ["sensor.space"]}, "something_older": {"kept": 1},
}


@pytest.fixture
async def entry(hass, no_provider):
    """Set up and then stopped, so that a guest's page or a detector being on opens and starts nothing here."""
    await _setup(hass)
    its = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(its.entry_id)
    return its


async def _all(hass, entry, **more):
    hass.config_entries.async_update_entry(entry, options={**FULL, **more})
    await hass.async_block_till_done()


async def test_the_menu_says_how_things_are(hass, entry):
    shown = await hass.config_entries.options.async_init(entry.entry_id)
    assert shown["type"] == "menu" and len(shown["menu_options"]) == 8
    now = shown["description_placeholders"]
    assert now["said"] == "" and now["screens"] == now["guests"] == now["phones"] == "Off" and now["safety"] == "No phones to alert" and now["connections"] == "No calendars, no lists"
    room = ar.async_get(hass).async_get_or_create("Ella's room").id
    await _all(hass, entry, children={"younger_rooms": [room]}, screen={**PICKED, "look": "framed"})
    now = (await hass.config_entries.options.async_init(entry.entry_id))["description_placeholders"]
    assert now["people"] == "2 people, 1 child's room" and now["rooms"] == "Called Mary. 2 things a room may do" and now["screens"] == "Framed board" and now["phones"] == "No phones linked" and now["guests"] == "Can be let in"
    assert now["connections"].endswith("1 kind of service") and set(now) == {"said", *menu.PAGES}


async def test_every_setting_is_on_one_page_and_every_page_has_words(hass, entry):
    """A setting that's on no page could never be changed, and one on two could be changed back."""
    await _all(hass, entry)
    flow = InglenookOptionsFlow()
    flow.hass = hass
    every, seen = await flow._every_box(entry.options), []
    for page, somes in menu.PAGES.items():
        form = menu.form(page, every, True)
        words = WORDS["step"][page]
        for marker, each in form.schema.items():
            inside = getattr(each, "schema", None)
            if isinstance(inside, vol.Schema):
                fold = words["sections"][str(marker)]
                assert fold["name"] and set(map(str, inside.schema)) <= set(fold["data"]), (page, marker)
                assert set(fold.get("data_description", {})) <= set(fold["data"])
            else:
                assert str(marker) in words["data"], (page, marker)
        assert set(words.get("data_description", {})) <= set(words.get("data", {}))
        seen += [(some.where, key) for some in somes for key in some.keys or map(str, every[some.where].schema)]
    assert len(seen) == len(set(seen))
    assert set(seen) - {("phone_link", "take_down")} == {(where, str(key)) for where, part in every.items() for key in part.schema}
    assert set(WORDS["step"]["init"]["menu_options"]) == set(WORDS["step"]["init"]["menu_option_descriptions"]) == set(menu.PAGES)


@pytest.mark.parametrize("page", menu.PAGES)
async def test_a_page_opened_and_saved_changes_nothing(hass, entry, page):
    await _all(hass, entry)
    before = json.loads(json.dumps(dict(entry.options)))
    form = await opened(hass, entry, page)
    # As the page sends it: what each box started with, folds and all
    typed = {}
    for marker, each in form["data_schema"].schema.items():
        inside = getattr(each, "schema", None)
        at = lambda key: key.default() if callable(getattr(key, "default", None)) and not isinstance(key.default, vol.Undefined) else (key.description or {}).get("suggested_value")  # noqa: E731
        if isinstance(inside, vol.Schema):
            typed[str(marker)] = {str(key): value for key in inside.schema if (value := at(key)) is not None}
        elif (value := at(marker)) is not None:
            typed[str(marker)] = value
    done = await hass.config_entries.options.async_configure(form["flow_id"], typed)
    await hass.async_block_till_done()
    assert done["type"] == "menu" and done["description_placeholders"]["said"] == "**Saved.** ", done.get("errors")
    after = json.loads(json.dumps(dict(entry.options)))
    for key, value in before.items():
        left = after[key]
        if key == "guests":  # each kind's parts are written in the page's order
            left, value = ({name: sorted(each) if name in ("babysitter", "grandparent", "friend") else each for name, each in one.items()} for one in (left, value))
        if isinstance(value, dict):  # a box that had never been touched is written down as it stood, and that's all
            assert {name: left[name] for name in value} == value, key
        else:
            assert left == value, key


async def test_a_page_leaves_the_others_alone(hass, entry):
    """Two of them have some of the screen's settings each."""
    await _all(hass, entry)
    await save(hass, entry, {"screen": {"hooks": []}})
    assert entry.options["screen"]["hooks"] == [] and entry.options["screen"]["calendars"] == PICKED["calendars"] and entry.options["screen"]["on"] is True
    await save(hass, entry, {"screen": {"look": "season"}})
    assert entry.options["screen"]["look"] == "season" and entry.options["screen"]["calendars"] == PICKED["calendars"] and entry.options["something_older"] == {"kept": 1}


async def test_what_is_cleared_goes(hass, entry):
    await _all(hass, entry, guests={})
    form = await opened(hass, entry, "rooms")
    await hass.config_entries.options.async_configure(form["flow_id"], {"name": "Mary", "controls": ["lights"]})  # both temperatures emptied
    assert "climate_min" not in entry.options and "climate_max" not in entry.options
    await _all(hass, entry)
    form = await opened(hass, entry, "guests")
    done = await hass.config_entries.options.async_configure(form["flow_id"], {"on": True, "network": {"port": 8124}})
    assert done["type"] == "menu", done["errors"]
    assert "wifi_name" not in entry.options["guests"] and entry.options["guests"]["contacts"] == SETTINGS["contacts"]  # that fold wasn't sent


@pytest.mark.parametrize("page, where", [("screens", "screen"), ("phones", "phone_link"), ("guests", "guests")])
async def test_nothing_more_is_asked_until_it_is_on(hass, entry, page, where):
    await _all(hass, entry, guests={}, phone_link={}, screen={"calendars": ["calendar.sam"]})
    if page == "guests":
        await _all(hass, entry, guests={}, phone_link={})
    form = await opened(hass, entry, page)
    assert set(boxes(form)) - {"cameras", "players", "dashboards", "minutes"} == {"on"}
    form = await hass.config_entries.options.async_configure(form["flow_id"], {"on": True})
    assert form["type"] == "form" and form["errors"] == {} and len(boxes(form)) > 1 and boxes(form)["on"] is True
    assert entry.options.get(where, {}).get("on") is not True  # not until it's all been seen


async def test_switching_off_keeps_what_was_typed(hass, entry):
    await _all(hass, entry)
    await save(hass, entry, {"guests": {"on": False}})
    assert entry.options["guests"] == {**FULL["guests"], **entry.options["guests"], "on": False} and entry.options["guests"]["wifi_name"] == "Acorn guests"
    form = await opened(hass, entry, "guests")
    assert set(boxes(form)) == {"on"}
    await hass.config_entries.options.async_configure(form["flow_id"], {"on": False})
    assert entry.options["guests"]["contacts"] == SETTINGS["contacts"]


async def test_something_wrong_elsewhere_does_not_stop_a_page(hass, entry):
    """But whichever page makes it wrong is told, and so is the page it's about."""
    await _all(hass, entry)
    assert (await save(hass, entry, {"screen": {"on": False}}))["errors"] == {"base": "guests_need_screen"}
    await _all(hass, entry, screen={**PICKED, "on": False}, climate_min=25.0)
    assert (await save(hass, entry, {"family": ["Ella"]}))["type"] == "menu"
    assert (await save(hass, entry, {"climate_min": 25, "climate_max": 21}))["errors"] == {"base": "bad_band"}
    assert (await save(hass, entry, {"guests": {"on": True}}))["errors"] == {"base": "guests_need_screen"}


async def test_a_level_is_looked_over_before_it_is_kept(hass, entry):
    await _all(hass, entry)
    form = await opened(hass, entry, "ai")
    form = await hass.config_entries.options.async_configure(form["flow_id"], {"level": "private", "daily_limit": 7, "private": {"private_words": ["Oak"]}})
    assert form["step_id"] == "level" and entry.options["daily_limit"] == 20 and set(boxes(form)) == {"controls", "asking"}
    done = await hass.config_entries.options.async_configure(form["flow_id"], {"controls": ["lights"], "asking": "each_time"})
    assert done["type"] == "menu" and (entry.options["controls"], entry.options["asking"], entry.options["daily_limit"], entry.options["private_words"]) == (["lights"], "each_time", 7, ["Oak"])
    form = await opened(hass, entry, "ai")
    wrong = await hass.config_entries.options.async_configure(form["flow_id"], {"level": "open", "private": {"blocked_sites": ["not a site"]}})
    assert wrong["step_id"] == "ai" and wrong["errors"] == {"base": "bad_site"}


async def test_childrens_names_are_picked_from_everyones(hass, entry):
    await _all(hass, entry)
    names = box(await opened(hass, entry, "people"), "older_names").config
    assert names["options"] == ["Ella", "Sam"] and names["custom_value"]


async def test_setting_it_up_goes_straight_on_to_the_rest(hass, no_provider):
    assert await async_setup_component(hass, "homeassistant", {})
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {"name": "Nook", "level": "balanced"})
    if done["type"] == "form":
        done = await hass.config_entries.flow.async_configure(done["flow_id"], {})
    await hass.async_block_till_done()
    kind, flow = done["next_flow"]
    await hass.config_entries.async_unload(done["result"].entry_id)
    assert kind == "options_flow" and hass.config_entries.options.async_get(flow)["step_id"] == "init"
