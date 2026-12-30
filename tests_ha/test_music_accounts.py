"""A child's own music account, which isn't a speaker, and the radio in a child's room.

Everybody, every song and every speaker is invented.
"""
import pytest
from homeassistant.components.media_player import MediaPlayerEntityFeature as Can, MediaPlayerState
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_children import EVERYTHING
from test_day import home  # noqa: F401  (a fixture)
from test_music import CUPBOARD, LIST, MAY, SONG, STATION, Speaker, _library
from test_tv import BROWSE_ONLY, Invented, _item, tvs  # noqa: F401  (a fixture)

from custom_components.inglenook import manner, music_words

pytestmark = pytest.mark.usefixtures("no_provider")
HERS = _library(("Playlists", [_item("Bedtime", LIST), _item("Rude (Explicit)", LIST)]), ("Top tracks", [_item("Paper Boats", SONG)]))


class Account(Invented):
    """As a music service is: no speaker of its own, and a list of the ones it can see."""

    _attr_device_class = None

    async def async_media_play(self):
        self.did.append(("carry on", None))


@pytest.fixture
def account(hass, tvs):  # noqa: F811
    async def start(sources, *others, room="Pips room", speaker=None, children=MAY, state=MediaPlayerState.IDLE):
        its = Account("Pips tunes", BROWSE_ONLY | Can.SELECT_SOURCE | Can.PLAY, state, sources=sources, library=HERS)
        say, _ = await tvs((its, room or "Kitchen"), *others, children=children, boxes=EVERYTHING)
        entry = MockConfigEntry(domain="tunes")
        entry.add_to_hass(hass)
        service = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("tunes", "pip")}, name="Tunes Pip", entry_type=DeviceEntryType.SERVICE)
        er.async_get(hass).async_update_entity(its.entity_id, device_id=service.id, **({} if room else {"area_id": None}))
        if speaker:
            box = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("tunes", speaker)}, name=speaker)
            dr.async_get(hass).async_update_device(box.id, area_id=ar.async_get(hass).async_get_or_create("Pips room").id)
        return its, say

    return start


@pytest.mark.parametrize("sources, speaker, chosen", [
    (["Lounge speaker", "Pip's owl"], "Pip's owl", "Pip's owl"), (["Lounge speaker", "Pips room dot"], None, "Pips room dot"), (["Kitchen", "Pips room"], None, "Pips room"),
])
async def test_it_plays_on_the_speaker_in_that_childs_room(account, sources, speaker, chosen):
    its, say = await account(sources, speaker=speaker)
    assert await say("play my bedtime playlist", "Pips room") == "Here's Bedtime!"
    assert its.did == [("open", chosen), ("play", "id-Bedtime")]


@pytest.mark.parametrize("sources", [["Lounge speaker", "Sam's phone"], [], None, ["Pips roomy hall"]])
async def test_it_never_starts_in_another_room(account, sources):
    its, say = await account(sources)
    for text in ("play my bedtime playlist", "play some music", "play Paper Boats"):
        assert await say(text, "Pips room") == manner.for_a_child(music_words.NO_SPEAKER_FOR_IT)
    assert await say("play Paper Boats in Pips room", "Kitchen") == music_words.NO_SPEAKER_FOR_IT
    assert its.did == []


async def test_a_real_speaker_beside_it_is_used_when_the_account_cant_be(account):
    speaker = Speaker("Pips speaker", finds=[_item("Paper Boats", SONG)])
    its, say = await account(["Lounge speaker"], (speaker, "Pips room"))
    assert await say("play Paper Boats", "Pips room") == "Here's Paper Boats!"
    assert its.did == [] and speaker.did == [("play", "id-Paper Boats")]


async def test_play_some_music_and_nothing_explicit(account):
    its, say = await account(["Pips room"])
    assert await say("play some music", "Pips room") == "Here's Bedtime!"
    its.did.clear()
    assert await say("play rude", "Pips room") == manner.COULD_NOT and its.did == []


async def test_carrying_on_is_in_that_room_too(account):
    its, say = await account(["Lounge speaker", "Pips room"], state=MediaPlayerState.PAUSED)
    its._attr_media_title = "Paper Boats"
    its.async_write_ha_state()
    assert await say("play some music", "Pips room") == "Here's Paper Boats!"
    assert its.did == [("open", "Pips room"), ("carry on", None)]


async def test_a_grown_ups_account_isnt_used_in_a_childs_room(account):
    its, say = await account(["Pips room", "Kitchen"], room=None)
    assert await say("play my bedtime playlist", "Pips room") == manner.for_a_child(music_words.NO_SPEAKER)
    assert its.did == []


async def test_nor_when_a_child_asks_for_it_by_name(account):
    its, say = await account(["Pips room", "Kitchen"], room=None)
    assert await say("play my bedtime playlist on Tunes Pip Pips tunes", "Pips room") == manner.for_a_child(music_words.NO_SPEAKER_FOR_IT)
    assert its.did == []
    assert await say("play bedtime on Tunes Pip Pips tunes", "Kitchen") == "Playing Bedtime."  # a grown-up's to do as they like with
    assert its.did == [("play", "id-Bedtime")]


async def test_an_account_that_cant_be_pointed_at_it_says_so(account):
    its, say = await account(["Pips room"])
    its.broken = True
    assert await say("play my bedtime playlist", "Pips room") == music_words.did_not_play("Bedtime", child=True) and its.did == []


async def test_it_still_needs_a_grown_up_to_have_allowed_it(account):
    its, say = await account(["Pips room"], children={})
    assert await say("play my bedtime playlist", "Pips room") == manner.ASK_A_GROWN_UP and its.did == []


async def test_the_radio_once_a_grown_up_allows_it(tvs):  # noqa: F811
    speaker = Speaker("Pips speaker", can=BROWSE_ONLY, library=CUPBOARD)
    say, _ = await tvs((speaker, "Pips room"), children={**MAY, "radio": True}, boxes=EVERYTHING)
    assert await say("put the radio on", "Pips room") == "Here's Harbour FM!"
    assert await say("play Hilltop Radio", "Pips room") == "Here's Hilltop Radio!"
    assert await say("put the radio on in Pips room", "Kitchen") == "Playing Harbour FM in the Pips room."
    assert await say("play the tin robot", "Pips room") == manner.COULD_NOT  # and still never a film


async def test_a_tv_channel_isnt_the_radio(tvs):  # noqa: F811
    channels = _library(("Channels", [_item("Moon News", STATION)]))
    speaker = Speaker("Pips speaker", can=BROWSE_ONLY, library=channels)
    say, _ = await tvs((speaker, "Pips room"), children={**MAY, "radio": True}, boxes=EVERYTHING)
    assert await say("play Moon News", "Pips room") == manner.COULD_NOT and speaker.did == []


async def test_a_speaker_with_stations_as_sources_has_them_too(tvs):  # noqa: F811
    speaker = Speaker("Pips speaker", can=Can.SELECT_SOURCE, sources=["Radio Nova", "Television"])
    say, _ = await tvs((speaker, "Pips room"), children={**MAY, "radio": True}, boxes=EVERYTHING)
    assert await say("put the radio on", "Pips room") == "Here's Radio Nova!" and speaker.did == [("open", "Radio Nova")]
