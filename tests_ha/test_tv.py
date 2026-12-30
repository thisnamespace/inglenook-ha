"""Apps and films on whatever TVs a home has, through a real Home Assistant.

Every TV, app and film here is invented, and each TV can do something different, as real
ones can: one lists its apps, one has them to browse, one has a library that can only be
browsed, one can be searched, and one can do nothing.
"""
from dataclasses import replace

import pytest
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Can,
    MediaPlayerState,
    SearchMedia,
)
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_children import EVERYTHING
from test_day import MARY, home  # noqa: F401  (a fixture)
from test_entity import _speaker_in

from custom_components.inglenook import finding, guard_check, manner
from custom_components.inglenook.const import CONF_ALWAYS, CONF_ASKING, CONF_CHILDREN, CONF_CONTROLS, DOMAIN
from custom_components.inglenook.controls import WATCH
from custom_components.inglenook.permission import LEARN
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice_words import NO_TV


def _item(title, kind=MediaClass.MOVIE, children=None, inside=None):
    return BrowseMedia(
        title=title, media_class=kind, media_content_id=f"id-{title}", media_content_type="invented",
        can_play=children is None, can_expand=children is not None, children=children, children_media_class=inside,
    )


class Invented(MediaPlayerEntity):
    """A TV that does only what it says it can."""

    _attr_should_poll = False
    _attr_device_class = MediaPlayerDeviceClass.TV

    def __init__(self, name, can, state=MediaPlayerState.ON, sources=None, library=None, finds=None):
        self._attr_name, self._attr_unique_id = name, name
        self._attr_supported_features, self._attr_state = can, state
        self._attr_source_list = sources
        self.library, self.finds = library, finds or []
        self.did, self.browsed, self.broken = [], 0, False

    async def async_turn_on(self):
        self.did.append(("on", None))
        self._attr_state = MediaPlayerState.ON
        self.async_write_ha_state()

    async def async_select_source(self, source):
        if self.broken:
            raise RuntimeError("not today")
        self.did.append(("open", source))

    async def async_play_media(self, media_type, media_id, **kwargs):
        self.did.append(("play", media_id))

    async def async_browse_media(self, media_content_type=None, media_content_id=None):
        self.browsed += 1

        def look(item):
            if media_content_id in (None, item.media_content_id):
                return item
            return next((found for child in item.children or [] if (found := look(child))), None)

        return look(self.library)

    async def async_search_media(self, query):
        return SearchMedia(result=self.finds)  # ignores the filter, as some do


LISTS = Can.SELECT_SOURCE | Can.TURN_ON
LIBRARY = BROWSE_ONLY = Can.BROWSE_MEDIA | Can.PLAY_MEDIA
SEARCHES = Can.SEARCH_MEDIA | Can.PLAY_MEDIA
FILMS = _item("Everything", MediaClass.DIRECTORY, [
    _item("Songs", MediaClass.ALBUM, []),
    _item("Family films", MediaClass.DIRECTORY, [_item("The Tin Robot (2011)"), _item("Robot Summer"), _item("Up There")]),
])


@pytest.fixture
def tvs(hass, home):  # noqa: F811
    """Start with these TVs, each in a room."""

    async def start(*pairs, boxes=(*EVERYTHING, WATCH), **options):
        areas = ar.async_get(hass)
        children = {
            "younger_rooms": [areas.async_get_or_create("Pips room").id],
            **options.pop("children", {}),
        }
        say, calls, _ = await home(
            {**MARY, CONF_CONTROLS: list(boxes), CONF_ASKING: LEARN, CONF_CHILDREN: children, **options}
        )
        await hass.data[DATA_INSTANCES]["media_player"].async_add_entities([tv for tv, _ in pairs])
        for tv, room in pairs:
            er.async_get(hass).async_update_entity(tv.entity_id, area_id=areas.async_get_or_create(room).id)
            async_expose_entity(hass, conversation.DOMAIN, tv.entity_id, True)
        speakers = {name: _speaker_in(hass, name) for name in ("Pips room", "Kitchen", "Lounge")}

        async def ask(text, room="Lounge"):
            return await say(text, speakers[room])

        return ask, calls

    return start


def _apps(name="Lounge TV", **more):
    return Invented(name, LISTS, sources=["Moonflix", "Zed iPlay", "Zed Sounds", "Doorbell", "App Store"], **more)


# --- apps -------------------------------------------------------------------

@pytest.mark.parametrize("text", ["open Moonflix", "put Moonflix on the TV", "watch moon flix", "open Moonflix on the lounge TV"])
async def test_opening_an_app_the_tv_lists(tvs, no_provider, text):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    assert await say(text) == "Opening Moonflix on the Lounge TV."
    assert tv.did == [("open", "Moonflix")]


async def test_it_is_turned_on_first(tvs, no_provider):
    say, _ = await tvs((tv := _apps(state=MediaPlayerState.OFF), "Lounge"))
    await say("open moonflix")
    assert tv.did[0] == ("on", None)


async def test_apps_that_have_to_be_browsed_for(tvs, no_provider):
    apps = _item("Home", MediaClass.DIRECTORY, [
        _item("Apps", MediaClass.DIRECTORY, [_item("Moonflix", MediaClass.APP)], inside=MediaClass.APP)
    ])
    say, _ = await tvs((tv := Invented("Lounge TV", LIBRARY, library=apps), "Lounge"))
    assert await say("open moonflix") == "Opening Moonflix on the Lounge TV."
    assert tv.did == [("play", "id-Moonflix")]


async def test_what_is_there_leaves_out_what_a_room_never_opens(tvs, no_provider):
    say, _ = await tvs((_apps(), "Lounge"))
    assert await say("what can we watch") == "On the Lounge TV you can open Moonflix, Zed iPlay and Zed Sounds."


@pytest.mark.parametrize("text", ["open the doorbell on the TV", "open App Store", "watch the front door camera", "open the doorbell"])
@pytest.mark.parametrize("room, refusal", [("Lounge", ROOM_REFUSAL), ("Pips room", manner.ASK_A_GROWN_UP)])
async def test_never_a_camera_or_a_shop(tvs, no_provider, text, room, refusal):
    tv = _apps()
    say, calls = await tvs((tv, "Lounge"), children={"apps": ["Doorbell", "App Store"]})
    assert await say(text, room) == refusal
    assert tv.did == []


async def test_two_that_fit_then_choosing(tvs, no_provider):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    assert await say("open zed") == "Did you mean Zed iPlay or Zed Sounds?"
    assert await say("the first one") == "Opening Zed iPlay on the Lounge TV."
    assert tv.did == [("open", "Zed iPlay")]


async def test_no_after_being_offered(tvs, no_provider):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    await say("open zed")
    assert await say("no thanks") == "All right, I'll leave it."
    assert tv.did == []


async def test_an_offer_does_not_last_or_carry_to_another_room(hass, tvs, provider, monkeypatch):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    await say("open zed")
    await say("the first one", "Kitchen")
    now = hass.loop.time()
    monkeypatch.setattr(hass.loop, "time", lambda: now + 61)
    await say("the first one")
    assert tv.did == []


async def test_the_tv_in_the_room_comes_first(tvs, no_provider):
    say, _ = await tvs((here := _apps(), "Lounge"), (there := _apps("Bedroom TV"), "Bedroom"))
    await say("open moonflix")
    assert here.did and not there.did
    await say("open moonflix on the bedroom tv")
    assert there.did == [("open", "Moonflix")]


async def test_it_asks_which_tv_from_a_room_with_none(tvs, no_provider):
    say, _ = await tvs((_apps(), "Lounge"), (there := _apps("Bedroom TV"), "Bedroom"))
    assert await say("open moonflix", "Kitchen") == "Which one, the Lounge TV or the Bedroom TV?"
    assert await say("the bedroom tv", "Kitchen") == "Opening Moonflix on the Bedroom TV."
    assert there.did == [("open", "Moonflix")]


async def test_a_tv_that_fails_says_so(tvs, no_provider):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    tv.broken = True
    assert await say("open moonflix") == "That didn't work on the Lounge TV."


async def test_a_tv_that_is_not_shown_to_assist_is_never_used(hass, tvs, no_provider):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    async_expose_entity(hass, conversation.DOMAIN, tv.entity_id, False)
    assert await say("what can we watch") == NO_TV
    await say("watch moonflix")
    assert tv.did == []


async def test_nothing_happens_until_the_box_is_ticked(tvs, provider):
    say, _ = await tvs((tv := _apps(), "Lounge"), boxes=EVERYTHING)
    await say("open moonflix")
    assert tv.did == []


@pytest.mark.parametrize("text", ["turn on the kitchen lamp", "switch on the kitchen lamp"])
async def test_a_lamp_is_still_a_lamp(tvs, no_provider, text):
    tv = Invented("Lounge TV", LISTS, sources=["Kitchen lamp", "Moonflix"])
    say, calls = await tvs((tv, "Lounge"))
    await say(text)
    assert len(calls["light"]) == 1 and tv.did == []


# --- films ------------------------------------------------------------------

@pytest.mark.parametrize("text", ["watch The Tin Robot", "play the film Tin Robot", "play the tin robot on the TV"])
async def test_a_film_in_a_library_that_can_only_be_browsed(tvs, no_provider, text):
    say, _ = await tvs((tv := Invented("Lounge TV", LIBRARY, library=FILMS), "Lounge"))
    assert await say(text) == "Playing The Tin Robot (2011) on the Lounge TV."
    assert tv.did == [("play", "id-The Tin Robot (2011)")]


async def test_a_search_plays_the_one_asked_for_and_not_the_first(tvs, no_provider):
    finds = [_item("Tin Men"), _item("Tin Robot"), _item("Tin Robot", MediaClass.TRACK)]
    finds[2].media_content_id = "the-song"
    say, _ = await tvs((tv := Invented("Lounge TV", SEARCHES, finds=finds), "Lounge"))
    assert await say("watch tin robot") == "Playing Tin Robot on the Lounge TV."
    assert tv.did == [("play", "id-Tin Robot")]
    assert (await say("watch something quite different")).startswith("I can't find")


async def test_it_says_what_it_cannot_see(tvs, no_provider):
    say, _ = await tvs((tv := _apps(), "Lounge"))
    assert await say("watch The Tin Robot") == (
        "I can't find a film called the tin robot here. It might be on Moonflix, Zed iPlay or Zed Sounds, but I can't see inside those."
    )
    assert tv.did == []


async def test_suggesting_films_then_choosing(tvs, no_provider):
    say, _ = await tvs((tv := Invented("Lounge TV", LIBRARY, library=FILMS), "Lounge"))
    said = await say("suggest a film")
    assert said.startswith("How about ") and all(t in said for t in ("The Tin Robot", "Robot Summer", "Up There"))
    assert await say("up there please") == "Playing Up There on the Lounge TV."
    looks = tv.browsed
    await say("suggest a film")
    assert tv.browsed == looks  # the library is remembered


async def test_an_endless_library_is_given_up_on(tvs, no_provider):
    class Endless(Invented):
        async def async_browse_media(self, media_content_type=None, media_content_id=None):
            self.browsed += 1
            return _item(f"{self.browsed}", MediaClass.DIRECTORY, [
                _item(f"{self.browsed}-{n}", MediaClass.DIRECTORY, []) for n in range(50)
            ])

    say, _ = await tvs((tv := Endless("Lounge TV", LIBRARY), "Lounge"))
    assert await say("watch the tin robot") == "I can't find a film called the tin robot here."
    assert tv.browsed <= finding.MOST_LOOKS + 1


async def test_no_film_or_app_is_ever_sent_to_a_model(tvs, provider):
    say, _ = await tvs((_apps(), "Lounge"), (Invented("Snug TV", LIBRARY, library=FILMS), "Lounge"), **{CONF_ALWAYS: ["facts", "entertainment"]})
    for text in ("suggest a film", "what can we watch", "watch the tin robot", "open moonflix", "watch nothing like it"):
        await say(text)
    assert provider.requests == []
    await say("how tall is a giraffe")
    assert not any(word in str(provider.requests) for word in ("Robot", "Moonflix", "Zed"))


async def test_music_is_left_alone(tvs, no_provider):
    songs = [_item("Jazz", MediaClass.PLAYLIST)]
    speaker = Invented("Kitchen speaker", SEARCHES, finds=songs)
    speaker._attr_device_class = MediaPlayerDeviceClass.SPEAKER
    say, _ = await tvs((speaker, "Kitchen"))
    await say("play jazz", "Kitchen")
    assert speaker.did == [("play", "id-Jazz")]


# --- a library that is a player of its own ----------------------------------

class Beside(Invented):
    """A library's own player, next to the TV. It's only there while its app is open."""

    _attr_device_class = None

    def __init__(self, name="Tinflix (Tinflix for TV - A1)", library=FILMS, awake=False):
        super().__init__(name, LIBRARY, MediaPlayerState.IDLE, library=library)
        self._attr_available = awake

    def comes_and_goes(self, here):
        self._attr_available = here
        self.async_write_ha_state()


class Opens(Invented):
    """A TV whose app brings the library's player back, or doesn't."""

    def __init__(self, name="Lounge TV", brings=None):
        super().__init__(name, LISTS, sources=["Moonflix", "Tinflix"])
        self.brings = brings

    async def async_select_source(self, source):
        await super().async_select_source(source)
        if self.brings and source == "Tinflix":
            self.brings.comes_and_goes(True)


async def test_the_library_beside_the_tv_is_used(tvs, no_provider):
    say, _ = await tvs((tv := Opens(), "Lounge"), (library := Beside(awake=True), "Lounge"))
    assert await say("watch the tin robot") == "Playing The Tin Robot (2011) on the Lounge TV."
    assert library.did == [("play", "id-The Tin Robot (2011)")] and tv.did == []
    assert (await say("suggest a film")).startswith("How about ")


@pytest.fixture
def closed(hass, tvs, no_provider, monkeypatch):
    """The library's app is closed, so its player isn't there."""
    monkeypatch.setattr(finding, "APPEAR_SECONDS", 1)

    async def start(opens=True, maker="tinflix"):
        library = Beside()
        tv = Opens(brings=library if opens else None)
        say, _ = await tvs((tv, "Lounge"), (library, "Lounge"))
        monkeypatch.setattr(
            finding.Finder, "_player",
            lambda self, state, real=finding.Finder._player: replace(
                real(self, state), maker=maker if state.entity_id == library.entity_id else "invented"
            ),
        )
        return say, tv, library

    return start


async def test_a_closed_app_is_opened_and_then_the_film_played(closed):
    say, tv, library = await closed()
    assert await say("watch the tin robot") == "Playing The Tin Robot (2011) on the Lounge TV."
    assert tv.did == [("open", "Tinflix")]
    assert library.did == [("play", "id-The Tin Robot (2011)")]


async def test_the_library_is_remembered_while_its_app_is_closed(closed):
    say, tv, library = await closed()
    await say("watch the tin robot")
    library.comes_and_goes(False)
    tv.did.clear()
    assert await say("watch something quite different") == (
        "I can't find a film called something quite different here. It might be on Moonflix, but I can't see inside that."
    )
    assert tv.did == []  # it knows it isn't there, so nothing is opened
    assert (await say("suggest a film")).startswith("How about ")
    assert await say("up there") == "Playing Up There on the Lounge TV."
    assert tv.did == [("open", "Tinflix")]


async def test_it_is_remembered_for_as_long_as_the_app_is_closed(hass, closed, monkeypatch):
    say, tv, library = await closed()
    await say("watch the tin robot")
    library.comes_and_goes(False)
    monkeypatch.setattr(guard_check, "CHECK_AGAIN", 10**9)  # or it tests itself as the clock jumps
    now = hass.loop.time()
    monkeypatch.setattr(hass.loop, "time", lambda: now + 5 * finding.KEEP_FILMS_SECONDS)
    assert (await say("suggest a film")).startswith("How about ")


async def test_it_asks_the_library_to_look_again(hass, closed, monkeypatch):
    """Some don't notice their app has opened until a button is pressed."""
    monkeypatch.setattr(finding, "APPEAR_SECONDS", 6)
    say, tv, library = await closed(opens=False)
    registry = er.async_get(hass)
    entry = MockConfigEntry(domain="tinflix")
    entry.add_to_hass(hass)
    registry.async_update_entity(library.entity_id, config_entry_id=entry.entry_id)
    for name in ("restart_server", "scan_clients"):
        registry.async_get_or_create("button", "tinflix", f"tinflix-{name}", config_entry=entry)
    pressed = []

    async def press(call):
        pressed.append(call.data["entity_id"])
        library.comes_and_goes(True)

    hass.services.async_register("button", "press", press)
    assert await say("watch the tin robot") == "Playing The Tin Robot (2011) on the Lounge TV."
    assert len(pressed) == 1 and "scan_clients" in str(pressed)


async def test_an_app_that_never_lets_us_in_is_left_open_and_said_so(closed):
    say, tv, library = await closed(opens=False)
    assert await say("watch the tin robot") == (
        "I've opened Tinflix on the Lounge TV, but I can't start a film in it from here. You'll need to pick it."
    )
    assert tv.did == [("open", "Tinflix")] and library.did == []


async def test_no_app_is_opened_for_a_library_it_does_not_belong_to(closed):
    say, tv, library = await closed(maker="something_else")
    assert (await say("watch the tin robot")).startswith("I can't find")
    assert tv.did == []


async def test_a_child_does_not_open_it_this_way(closed):
    say, tv, library = await closed()
    assert await say("watch the tin robot", "Pips room") == manner.ASK_A_GROWN_UP
    assert tv.did == library.did == []


async def test_the_same_library_in_two_rooms(tvs, no_provider):
    lounge, bedroom = Beside("Tinflix A", awake=True), Beside("Tinflix B", awake=True)
    say, _ = await tvs(
        (Opens(), "Lounge"), (lounge, "Lounge"), (Opens("Bedroom TV"), "Bedroom"), (bedroom, "Bedroom")
    )
    said = await say("watch the tin robot", "Kitchen")
    assert said in ("Which one, the Lounge TV or the Bedroom TV?", "Which one, the Bedroom TV or the Lounge TV?")
    assert await say("the bedroom tv", "Kitchen") == "Playing The Tin Robot (2011) on the Bedroom TV."
    assert bedroom.did and not lounge.did
    await say("watch robot summer on the lounge tv", "Kitchen")
    assert lounge.did == [("play", "id-Robot Summer")]


# --- children ---------------------------------------------------------------

async def test_a_child_opens_only_what_a_grown_up_picked(tvs, no_provider):
    say, _ = await tvs((tv := _apps("Pips TV"), "Pips room"), children={"apps": ["Zed iPlay"]})
    assert await say("open moonflix", "Pips room") == manner.ASK_A_GROWN_UP
    assert tv.did == []
    assert await say("what can I watch", "Pips room") == "You can watch Zed iPlay. Which one would you like?"
    assert await say("open zed", "Pips room") == "Here comes Zed iPlay!"
    assert tv.did == [("open", "Zed iPlay")]


async def test_with_nothing_picked_a_child_opens_nothing(tvs, no_provider):
    say, _ = await tvs((tv := _apps("Pips TV"), "Pips room"))
    for text in ("open moonflix", "open zed iplay", "what can I watch"):
        assert await say(text, "Pips room") == manner.ASK_A_GROWN_UP
    assert tv.did == []


@pytest.mark.parametrize("text", ["watch the tin robot", "play the film robot summer", "I want to watch up there"])
@pytest.mark.parametrize("can", [LIBRARY, SEARCHES])
async def test_a_child_never_starts_a_film(tvs, no_provider, text, can):
    tv = Invented("Pips TV", can, library=FILMS, finds=[_item("The Tin Robot"), _item("Up There"), _item("Robot Summer")])
    say, _ = await tvs((tv, "Pips room"), children={"music_by_name": True, "apps": ["Zed iPlay"]})
    assert await say(text, "Pips room") == manner.ASK_A_GROWN_UP
    assert tv.did == []


@pytest.mark.parametrize("boxes", [EVERYTHING, [*EVERYTHING, WATCH]])
async def test_music_by_name_can_never_turn_into_a_film(tvs, no_provider, boxes):
    """Home Assistant plays the first match, whatever it is."""
    tv = Invented("Pips TV", SEARCHES, finds=[_item("Robot Summer")])
    say, _ = await tvs((tv, "Pips room"), boxes=boxes, children={"music_by_name": True})
    assert await say("play robot summer", "Pips room") == manner.COULD_NOT
    assert tv.did == []
    tv.finds = [_item("Robot Summer"), _item("Robot Song", MediaClass.TRACK)]
    assert await say("play robot song", "Pips room") == "Here's Robot Song!"
    assert tv.did == [("play", "id-Robot Song")]


async def test_a_child_cannot_answer_for_a_grown_up(hass, tvs, no_provider):
    """A sensor hears a child answer in the lounge."""
    say, _ = await tvs(
        (tv := Invented("Lounge TV", LIBRARY, library=FILMS), "Lounge"), children={"voice_sensors": ["sensor.voice"]}
    )
    await say("suggest a film")
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "test", "v", suggested_object_id="voice")
    device = next(d for d in dr.async_get(hass).devices if d.area_id == "lounge")
    registry.async_update_entity("sensor.voice", device_id=device.id)
    hass.states.async_set("sensor.voice", "child", force_update=True)
    await say("the first one")
    assert tv.did == []


async def test_the_settings_list_what_this_homes_tvs_have(hass, tvs, no_provider):
    say, _ = await tvs((tv := _apps("Pips TV"), "Pips room"))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    children = next(part for key, part in form["data_schema"].schema.items() if key == CONF_CHILDREN)
    apps = next(field for key, field in children.schema.schema.items() if key == "apps")
    assert apps.config["options"] == ["Moonflix", "Zed iPlay", "Zed Sounds"]
    kept = {key: value for key, value in entry.options[CONF_CHILDREN].items()}
    await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONTROLS: [WATCH], CONF_CHILDREN: {**kept, "apps": ["Moonflix"]}}
    )
    await hass.async_block_till_done()
    assert await say("open moonflix", "Pips room") == "Here comes Moonflix!"
    assert tv.did == [("open", "Moonflix")]
