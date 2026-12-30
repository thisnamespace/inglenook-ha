"""Music by name, playlists, the radio and the next episode, through a real Home Assistant.

Each player can do something different, as real ones can. Every song, band, station and
programme is invented.
"""
from unittest.mock import patch

import pytest
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature as Can,
    MediaPlayerState,
    SearchMedia,
)
from homeassistant.helpers import area_registry as ar
from test_children import EVERYTHING
from test_day import home  # noqa: F401  (a fixture)
from test_tv import BROWSE_ONLY, SEARCHES, Invented, _item, tvs  # noqa: F401  (a fixture)

from custom_components.inglenook import manner, music, music_words
from custom_components.inglenook.controls import WATCH
from custom_components.inglenook.place_rule import ROOM_REFUSAL

pytestmark = pytest.mark.usefixtures("no_provider")
FOLDER, SONG, LIST, STATION = MediaClass.DIRECTORY, MediaClass.TRACK, MediaClass.PLAYLIST, MediaClass.CHANNEL
MAY = {"music_by_name": True}


class Speaker(Invented):
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER

    def __init__(self, name="Kitchen speaker", can=SEARCHES, **more):
        super().__init__(name, can, **more)
        self.searched = []

    async def async_search_media(self, query):
        self.searched.append((query.search_query, query.media_filter_classes))
        words = query.search_query.casefold().split()
        return SearchMedia(result=[i for i in self.finds if any(w in i.title.casefold() for w in words)])


def _library(*folders):
    return _item("Everything", FOLDER, [_item(name, FOLDER, items) for name, items in folders])


CUPBOARD = _library(
    ("Films", [_item("The Tin Robot")]),
    ("Artists", [_item("The Larks", FOLDER, [_item("Paper Boats", SONG)])]),
    ("Playlists", [_item("Running", LIST), _item("Cooking", LIST)]),
    ("Radio", [_item("Harbour FM", STATION), _item("Hilltop Radio", STATION)]),
)


# --- what never happens -----------------------------------------------------

async def test_a_film_is_never_music(tvs):  # noqa: F811
    speaker = Speaker(finds=[_item("Robot Summer"), _item("Robot Episode", MediaClass.EPISODE), _item("Robot", MediaClass.VIDEO), _item("Robot app", MediaClass.APP)])
    say, _ = await tvs((speaker, "Kitchen"), boxes=EVERYTHING)
    assert await say("play robot summer", "Kitchen") == "I can't find robot summer to play here."
    assert speaker.did == []


async def test_nor_when_it_is_found_by_looking(tvs):  # noqa: F811
    say, _ = await tvs((speaker := Speaker(can=BROWSE_ONLY, library=_library(("Shelf", [_item("Robot Summer"), _item("Robot", MediaClass.VIDEO)]))), "Kitchen"), boxes=EVERYTHING)
    assert await say("play robot summer", "Kitchen") == "I can't find robot summer to play here."
    assert speaker.did == []


async def test_a_camera_among_the_music_is_never_played(tvs):  # noqa: F811
    """Home Assistant keeps every camera in the same place as its own music."""
    camera = BrowseMedia(
        title="Front door", media_class=MediaClass.MUSIC, media_content_id="media-source://camera/camera.front", media_content_type="x", can_play=True, can_expand=False)
    cameras = BrowseMedia(
        title="Porch", media_class=MediaClass.APP, media_content_id="media-source://camera", media_content_type="x", can_play=False, can_expand=True, children=[camera])
    speaker = Speaker(can=BROWSE_ONLY, library=_item("Everything", FOLDER, [camera, cameras, _item("Doorbell", FOLDER, [_item("Front door", SONG)])]))
    say, _ = await tvs((speaker, "Kitchen"))
    for text in ("play front door", "play the porch", "play some music"):
        await say(text, "Kitchen")
    assert speaker.did == []


@pytest.mark.parametrize("text", ["play Paper Boats", "play my cooking playlist", "put the radio on", "play some music", "play Harbour FM"])
async def test_it_needs_its_box(tvs, text):  # noqa: F811
    speaker = Speaker(can=SEARCHES | BROWSE_ONLY, library=CUPBOARD, finds=[_item("Paper Boats", SONG)])
    say, _ = await tvs((speaker, "Kitchen"), boxes=("lights", "music", "questions"))
    assert await say(text, "Kitchen") == ROOM_REFUSAL
    assert speaker.did == [] and speaker.searched == [] and speaker.browsed == 0


@pytest.mark.parametrize("text", ["play Paper Boats", "play my cooking playlist", "put the radio on", "play some music", "play Harbour FM"])
async def test_a_child_needs_a_grown_up_to_have_allowed_it(tvs, text):  # noqa: F811
    speaker = Speaker(can=SEARCHES | BROWSE_ONLY, library=CUPBOARD)
    say, _ = await tvs((speaker, "Pips room"))
    assert await say(text, "Pips room") == manner.ASK_A_GROWN_UP
    assert speaker.did == [] and speaker.searched == []


@pytest.mark.parametrize("can", [SEARCHES, BROWSE_ONLY])
async def test_a_child_is_never_given_what_says_it_is_explicit(tvs, can):  # noqa: F811
    songs = [_item("Paper Boats (Explicit)", SONG), _item("Paper Boats [E]", SONG), _item("Paper Boats", MediaClass.VIDEO)]
    speaker = Speaker(can=can, finds=songs, library=_library(("Songs", songs)))
    say, _ = await tvs((speaker, "Pips room"), children=MAY)
    assert await say("play Paper Boats", "Pips room") == manner.COULD_NOT
    # Nor by a grown-up asking for it in there
    assert await say("play Paper Boats in Pips room", "Kitchen") == "I can't find paper boats to play here."
    assert speaker.did == []
    clean = _item("Paper Boats", SONG)
    speaker.finds, speaker.library = [*songs, clean], _library(("Songs", [*songs, clean]))
    assert await say("play Paper Boats", "Pips room") == "Here's Paper Boats!"
    assert speaker.did == [("play", "id-Paper Boats")]


async def test_a_child_is_not_given_the_radio(tvs):  # noqa: F811
    """Nobody can say what's on it next."""
    speaker = Speaker(can=BROWSE_ONLY | Can.SELECT_SOURCE, library=CUPBOARD, sources=["Radio Nova"])
    say, _ = await tvs((speaker, "Pips room"), children=MAY, boxes=EVERYTHING)
    assert await say("put the radio on", "Pips room") == manner.ASK_A_GROWN_UP
    for text in ("play Harbour FM", "play Radio Nova"):
        assert await say(text, "Pips room") in (manner.COULD_NOT, manner.ASK_A_GROWN_UP)
    assert await say("put the radio on in Pips room", "Kitchen") == music_words.NOT_IN_A_CHILDS_ROOM
    assert speaker.did == []
    assert await say("play my cooking playlist", "Pips room") == "Here's Cooking!"


async def test_it_never_starts_in_a_room_nobody_named(tvs):  # noqa: F811
    asleep, study = Speaker("Pips speaker", finds=[_item("Paper Boats", SONG)]), Speaker("Study speaker", finds=[_item("Paper Boats", SONG)])
    say, _ = await tvs((asleep, "Pips room"), (study, "Study"))
    assert await say("play Paper Boats", "Kitchen") == music_words.NO_SPEAKER
    assert await say("play Paper Boats in the lounge", "Kitchen") == music_words.NO_SPEAKER
    assert asleep.did == study.did == []
    assert await say("play Paper Boats in the study", "Kitchen") == "Playing Paper Boats in the Study."
    assert study.did == [("play", "id-Paper Boats")]


# --- by name ----------------------------------------------------------------

async def test_a_song_and_who_it_is_by(tvs):  # noqa: F811
    speaker = Speaker(finds=[_item("Paper Planes", SONG), _item("Paper Boats", SONG)])
    say, _ = await tvs((speaker, "Kitchen"))
    assert await say("play Paper Boats by The Larks", "Kitchen") == "Playing Paper Boats."
    assert speaker.did == [("play", "id-Paper Boats")]
    assert speaker.searched[0][0] == "paper boats the larks" and MediaClass.MOVIE not in speaker.searched[0][1]


async def test_a_search_that_only_knows_titles_is_asked_again(tvs):  # noqa: F811
    class Titles(Speaker):
        async def async_search_media(self, query):
            self.searched.append(query.search_query)
            return SearchMedia(result=[i for i in self.finds if query.search_query in i.title.casefold()])

    say, _ = await tvs((speaker := Titles(finds=[_item("Paper Boats", SONG)]), "Kitchen"))
    assert await say("play Paper Boats by The Larks", "Kitchen") == "Playing Paper Boats."
    assert speaker.searched == ["paper boats the larks", "paper boats"]


async def test_some_jazz_goes_by_what_the_player_thinks_is_near(tvs):  # noqa: F811
    class Knows(Speaker):
        async def async_search_media(self, query):
            return SearchMedia(result=self.finds)

    say, _ = await tvs((speaker := Knows(finds=[_item("Late Night Trio", LIST)]), "Kitchen"))
    assert await say("play some jazz", "Kitchen") == "Playing Late Night Trio."
    assert speaker.did == [("play", "id-Late Night Trio")]


async def test_a_player_that_cannot_search_is_looked_through(tvs):  # noqa: F811
    say, _ = await tvs((speaker := Speaker(can=BROWSE_ONLY, library=CUPBOARD), "Kitchen"))
    assert await say("play Paper Boats", "Kitchen") == "Playing Paper Boats."
    assert await say("play Harbour FM", "Kitchen") == "Playing Harbour FM."
    assert await say("play my cooking playlist", "Kitchen") == "Playing Cooking."
    assert await say("play my gardening playlist", "Kitchen") == "I can't find a playlist called gardening here."
    assert [each for _, each in speaker.did] == ["id-Paper Boats", "id-Harbour FM", "id-Cooking"]


async def test_the_homes_own_playlist_comes_before_a_strangers(tvs):  # noqa: F811
    speaker = Speaker(can=SEARCHES | BROWSE_ONLY, library=CUPBOARD, finds=[_item("Cooking with strangers", LIST)])
    say, _ = await tvs((speaker, "Kitchen"))
    assert await say("play my cooking playlist", "Kitchen") == "Playing Cooking."
    assert speaker.searched == []


async def test_the_radio(tvs):  # noqa: F811
    say, _ = await tvs((speaker := Speaker(can=BROWSE_ONLY, library=CUPBOARD), "Kitchen"))
    assert await say("put the radio on", "Kitchen") == "Playing Harbour FM."
    speaker.library = _library(("Playlists", [_item("Cooking", LIST)]))
    assert await say("put the radio on", "Kitchen") == music_words.NO_RADIO


async def test_a_speaker_that_lists_stations_as_sources(tvs):  # noqa: F811
    say, _ = await tvs((speaker := Speaker(can=Can.SELECT_SOURCE, sources=["Line in", "Doorbell", "Radio Nova"]), "Kitchen"), boxes=EVERYTHING)
    assert await say("put the radio on", "Kitchen") == "Playing Radio Nova."
    assert await say("play radio nova", "Kitchen") == "Playing Radio Nova."
    assert await say("play the doorbell", "Kitchen") != "Playing Doorbell."
    assert speaker.did == [("open", "Radio Nova")] * 2


async def test_the_radio_is_not_a_tv_channel(tvs):  # noqa: F811
    tv = Invented("Lounge TV", BROWSE_ONLY, library=_library(("Favourites", [_item("Channel Nine", STATION)]), ("Radio", [_item("Harbour FM", STATION)])))
    say, _ = await tvs((tv, "Lounge"), boxes=EVERYTHING)
    assert await say("put the radio on") == "Playing Harbour FM."
    assert tv.did == [("play", "id-Harbour FM")]


async def test_some_music(tvs):  # noqa: F811
    speaker = Speaker(can=BROWSE_ONLY | Can.PLAY, library=CUPBOARD)
    say, _ = await tvs((speaker, "Kitchen"))
    assert await say("play some music", "Kitchen") == "Playing Running."
    speaker._attr_state, speaker._attr_media_title = MediaPlayerState.PAUSED, "Kettle On"
    speaker.async_write_ha_state()
    with patch.object(Speaker, "async_media_play", create=True) as go_on:
        assert await say("play some music", "Kitchen") == "Carrying on with Kettle On."
        assert go_on.called


async def test_it_gives_up_before_it_drags(tvs):  # noqa: F811
    deep = _item("Paper Boats", SONG)
    for n in range(8):
        deep = _item(f"Box {n}", FOLDER, [deep])
    wide = _item("Everything", FOLDER, [_item(f"Shelf {n}", FOLDER, [_item(f"Song {n}", SONG)]) for n in range(200)])
    say, _ = await tvs((speaker := Speaker(can=BROWSE_ONLY, library=deep), "Kitchen"), boxes=EVERYTHING)
    assert "can't find" in await say("play Paper Boats", "Kitchen")
    speaker.library, speaker.browsed = wide, 0
    assert "can't find" in await say("play Paper Boats", "Kitchen")
    assert speaker.browsed == music.MOST_FOLDERS


async def test_one_that_never_answers(tvs):  # noqa: F811
    class Slow(Speaker):
        async def async_search_media(self, query):
            import asyncio
            await asyncio.sleep(30)

    say, _ = await tvs((Slow(), "Kitchen"))
    with patch.object(music, "SEARCH_SECONDS", 0.2):
        assert "can't find" in await say("play Paper Boats", "Kitchen")


async def test_one_that_will_not_play(tvs):  # noqa: F811
    class Broken(Speaker):
        async def async_play_media(self, *args, **more):
            raise RuntimeError("not today")

    say, _ = await tvs((Broken(finds=[_item("Paper Boats", SONG)]), "Kitchen"))
    assert await say("play Paper Boats", "Kitchen") == "I found Paper Boats, but it wouldn't play."


async def test_home_assistants_own_stations_and_music(hass, tvs):  # noqa: F811
    """A folder of Home Assistant's own can be searched even if the player can't be."""
    stations = BrowseMedia(
        title="Stations of the world", media_class=STATION, media_content_id="media-source://radio_of_some_kind", media_content_type="music",
        can_play=False, can_expand=True, can_search=True, children=[])
    speaker = Speaker(can=BROWSE_ONLY, library=_item("Media", FOLDER, [stations]))
    say, _ = await tvs((speaker, "Kitchen"))
    hass.config.components.add("media_source")
    with patch("homeassistant.components.media_source.async_search_media", return_value=SearchMedia(result=[_item("Harbour FM", MediaClass.MUSIC)])) as searched:
        assert await say("play Harbour FM", "Kitchen") == "Playing Harbour FM."
    assert searched.call_args.args[1] == "media-source://radio_of_some_kind"


# --- the next episode -------------------------------------------------------

SKIPS = Can.NEXT_TRACK | Can.PAUSE | Can.PLAY


def _series(name="Lounge TV", can=SKIPS, kind="tvshow", state=MediaPlayerState.PLAYING):
    class Series(Invented):
        async def async_media_next_track(self):
            self.did.append(("next", None))

    tv = Series(name, can, state=state)
    tv._attr_media_title, tv._attr_media_content_type = "The One with the Kettle", kind
    return tv


@pytest.mark.parametrize("text", ["next episode", "play the next one", "watch the next episode", "play the next episode on the lounge TV"])
async def test_the_next_episode(tvs, text):  # noqa: F811
    say, _ = await tvs((tv := _series(), "Lounge"))
    assert await say(text) == "Here's the next episode."
    assert tv.did == [("next", None)]


async def test_a_tv_that_cannot_skip_says_so(tvs):  # noqa: F811
    say, _ = await tvs((tv := _series(can=Can.PAUSE), "Lounge"))
    assert await say("next episode") == "I can't skip to the next episode on the Lounge TV from here. You'll need its remote."
    assert tv.did == []


async def test_the_library_playing_on_it_can(tvs):  # noqa: F811
    say, _ = await tvs((tv := _series(can=Can.PAUSE), "Lounge"), (library := _series("Shelf"), "Lounge"))
    assert await say("next episode") == "Here's the next episode."
    assert tv.did == [] and library.did == [("next", None)]


@pytest.mark.parametrize("kind, state", [("movie", MediaPlayerState.PLAYING), ("tvshow", MediaPlayerState.OFF)])
async def test_with_no_episode_on(tvs, kind, state):  # noqa: F811
    say, _ = await tvs((tv := _series(kind=kind, state=state), "Lounge"), (other := _series("Den TV"), "Den"))
    assert await say("next episode") == music_words.NO_EPISODE
    assert tv.did == other.did == []


async def test_the_next_one_can_be_a_song(tvs):  # noqa: F811
    speaker = _series("Lounge speaker", kind="music")
    speaker._attr_device_class = MediaPlayerDeviceClass.SPEAKER
    say, _ = await tvs((speaker, "Lounge"))
    assert await say("play the next one")
    assert speaker.did == [("next", None)]


async def test_skipping_needs_the_box_for_tvs(tvs):  # noqa: F811
    say, _ = await tvs((tv := _series(), "Lounge"), boxes=("lights", WATCH))
    assert await say("next episode") == ROOM_REFUSAL
    assert tv.did == []


def test_every_room_is_a_place(hass):
    ar.async_get(hass).async_get_or_create("Study")
    assert music_words.asked_for("play jazz in the study", ["Study"]).where == "study"
