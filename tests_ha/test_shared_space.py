"""An open-plan space, through a real Home Assistant: a kitchen and a lounge that are one
space. Everything here is invented."""
from homeassistant.components.media_player import MediaPlayerDeviceClass, MediaPlayerEntityFeature as Can, MediaPlayerState
from homeassistant.helpers import area_registry as ar
from test_day import home  # noqa: F401  (a fixture)
from test_kitchen_screen import LAID_OUT, _area, _ask, _can_time, _looks
from test_screen_by_voice import _hears, _hears_nothing, house  # noqa: F401  (a fixture)
from test_tv import Invented, _apps, tvs  # noqa: F401  (a fixture)

from custom_components.inglenook import board, pages, recipes
from custom_components.inglenook.const import CONF_SHARED, DOMAIN

PLAYS = Can.TURN_ON | Can.TURN_OFF | Can.PAUSE | Can.PLAY | Can.VOLUME_SET | Can.VOLUME_STEP | Can.VOLUME_MUTE


def _share(hass, *names):
    """Picked in the settings, after everything has started."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return {**entry.options, CONF_SHARED: [_area(hass, name) for name in names]}


async def _open_plan(hass, *names):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options=_share(hass, *names))
    await hass.async_block_till_done()


class Playing(Invented):
    """One that notes what it's told."""

    async def async_media_pause(self):
        self.did.append("pause")

    async def async_turn_off(self):
        self.did.append("off")

    async def async_turn_on(self):
        self.did.append("on")


def _tv(name="Family TV", state=MediaPlayerState.PLAYING, kind=MediaPlayerDeviceClass.TV):
    tv = Playing(name, PLAYS, state)
    tv._attr_device_class = kind
    return tv


# --- screens ----------------------------------------------------------------

async def test_a_page_turns_at_the_other_end(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    lounge = await screen("Lounge")
    assert await ask("show me the meal plan") == pages.NO_SCREEN  # until it's set up
    await _open_plan(hass, "Kitchen", "Lounge")
    assert await ask("show me the meal plan") == "Here is the meal plan."
    assert (await _hears(lounge)) == {"page": "meals"}


async def test_a_screen_in_this_room_comes_first(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    await _open_plan(hass, "Lounge", "Kitchen")
    lounge, kitchen = await screen("Lounge"), await screen("Kitchen")
    await ask("show me the meal plan")
    assert (await _hears(kitchen)) == {"page": "meals"}
    await _hears_nothing(lounge)


async def test_a_recipe_is_followed_from_either_end(hass, house, provider):  # noqa: F811
    ask, screen, _ = await house()
    await _open_plan(hass, "Kitchen", "Lounge")
    lounge = await screen("Lounge")
    provider.reply["text"] = LAID_OUT
    assert "on the screen" in await ask("show me a recipe for fish pie", "Kitchen")
    assert (await _hears(lounge))["recipe"]["title"] == "Fish pie"
    assert await ask("next step", "Kitchen") == "Step 2. Poach the fish."
    assert (await _hears(lounge))["step"] == 1
    assert await ask("next step", "Lounge") == "Step 3. Bake it."


async def test_a_timer_counts_out_loud_only_in_its_own_space(hass, house, no_provider):  # noqa: F811
    _, screen, _ = await house()
    lounge = await screen("Lounge")
    await _ask(lounge, "timer", do="start", seconds=600, name="Eggs", room=_area(hass, "Kitchen"))
    await _looks(hass)
    assert (await _hears(lounge))["timers"][0]["here"] is False
    await _open_plan(hass, "Kitchen", "Lounge")
    late = await screen("Lounge")
    await _ask(late, "timer", do="start", seconds=900, name="Rice", room=_area(hass, "Kitchen"))
    await _looks(hass)
    assert all(t["here"] for t in (await _hears(late))["timers"])


async def test_a_camera_uses_the_screen_picked_for_it(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")  # picked for cameras, and the lounge isn't
    refused = await ask("show me the baby monitor", "Lounge")
    await _hears_nothing(kitchen)
    await _open_plan(hass, "Kitchen", "Lounge")
    kitchen = await screen("Kitchen")
    assert await ask("show me the baby monitor", "Lounge") != refused
    assert (await _hears(kitchen))["camera"] == "camera.cot"
    await ask("hide the baby monitor", "Lounge")
    assert (await _hears(kitchen))["camera"] is None


async def test_a_childs_room_cannot_be_added(hass, house, no_provider):  # noqa: F811
    ask, screen, _ = await house()
    kitchen = await screen("Kitchen")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    picked = _share(hass, "Kitchen", "Pips room")
    form = await hass.config_entries.options.async_init(entry.entry_id)
    kept = {str(key): key.default() for key in form["data_schema"].schema if callable(getattr(key, "default", None))}
    reply = await hass.config_entries.options.async_configure(
        form["flow_id"], {**kept, CONF_SHARED: picked[CONF_SHARED], "children": picked["children"]}
    )
    assert reply["errors"] == {CONF_SHARED: "childs_room"}
    # Nor does it work if it gets in some other way
    hass.config_entries.async_update_entry(entry, options=picked)
    await hass.async_block_till_done()
    kitchen = await screen("Kitchen")
    await ask("show me the week", "Pips room")
    await _hears_nothing(kitchen)


# --- TVs --------------------------------------------------------------------

async def test_an_app_opens_on_the_tv_across_the_room(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs((near := _apps("Family TV"), "Family room"), (far := _apps("Study TV"), "Study"))
    await _open_plan(hass, "Kitchen", "Family room")
    assert await say("open Moonflix", "Kitchen") == "Opening Moonflix on the Family TV."
    assert near.did and not far.did


async def test_a_tv_across_the_room_beats_a_speaker_in_this_one(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs(
        (tv := _apps("Family TV"), "Family room"),
        (speaker := _tv("Kitchen speaker", kind=MediaPlayerDeviceClass.SPEAKER), "Kitchen"),
    )
    await _open_plan(hass, "Kitchen", "Family room")
    await say("open Moonflix", "Kitchen")
    assert tv.did and not speaker.did


async def test_pausing_and_turning_off_from_the_other_end(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs((near := _tv("TV"), "Family room"), (far := _tv("TV two"), "Study"))
    er_alias(hass, far, "TV")
    await _open_plan(hass, "Kitchen", "Family room")
    await say("pause", "Kitchen")
    await say("turn off the TV", "Kitchen")
    await hass.async_block_till_done()
    assert near.did == ["pause", "off"] and far.did == []


async def test_music_playing_here_is_what_pause_means(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs(
        (tv := _tv("Family TV"), "Family room"),
        (speaker := _tv("Kitchen speaker", kind=MediaPlayerDeviceClass.SPEAKER), "Kitchen"),
    )
    await _open_plan(hass, "Kitchen", "Family room")
    await say("pause", "Kitchen")
    await hass.async_block_till_done()
    assert speaker.did == ["pause"] and tv.did == []


def er_alias(hass, tv, alias):
    from homeassistant.helpers import entity_registry as er

    er.async_get(hass).async_update_entity(tv.entity_id, aliases=[alias])


async def test_a_tv_in_this_room_comes_first(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs((here := _tv("TV"), "Kitchen"), (there := _tv("TV two"), "Family room"))
    er_alias(hass, there, "TV")
    await _open_plan(hass, "Kitchen", "Family room")
    await say("turn off the TV", "Kitchen")
    await hass.async_block_till_done()
    assert here.did == ["off"] and there.did == []


async def test_it_does_not_guess_between_two(hass, tvs, no_provider):  # noqa: F811
    say, _ = await tvs((one := _tv("TV"), "Family room"), (two := _tv("TV two"), "Dining room"))
    er_alias(hass, two, "TV")
    await _open_plan(hass, "Kitchen", "Family room", "Dining room")
    await say("turn off the TV", "Kitchen")
    await hass.async_block_till_done()
    assert one.did == [] and two.did == []


async def test_the_latest_recipe_elsewhere_in_the_space(hass, house, no_provider):  # noqa: F811
    await house()
    soup, pie = (recipes.Recipe(name, "", "", ("water",), ("Stir.",)) for name in ("Soup", "Pie"))
    board.async_put_up_recipe(hass, "one", soup)
    board.async_put_up_recipe(hass, "two", pie)
    hass.data[board._COOKING]["two"].until += 60
    assert board.cooking_near(hass, ("three", "one", "two"))[1].recipe is pie
    assert board.cooking_near(hass, ("one", "two"))[1].recipe is soup
    assert board.cooking_near(hass, ("three",)) is None
