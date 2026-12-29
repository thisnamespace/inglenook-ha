"""What's playing in the room, on its screen, and the buttons for it. Every song, film and
player here is invented."""
import base64
from datetime import timedelta
from io import BytesIO

import pytest
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass as Kind,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Can,
    MediaPlayerState as Is,
)
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from PIL import Image
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from test_day import home  # noqa: F401  (a fixture)
from test_links import _make, _open, Wall
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import playing
from custom_components.inglenook.const import CONF_CHILDREN, CONF_CONTROLS, CONF_SHARED, DOMAIN

SPEAKER = Can.PAUSE | Can.PLAY | Can.NEXT_TRACK | Can.PREVIOUS_TRACK | Can.VOLUME_SET | Can.VOLUME_STEP | Can.GROUPING | Can.TURN_OFF
TV = Can.PAUSE | Can.PLAY | Can.SEEK | Can.VOLUME_SET | Can.TURN_OFF


def _picture(colour="red", side=900):
    out = BytesIO()
    Image.new("RGB", (side, side), colour).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def expected_lingering_timers():
    return True


class Player(MediaPlayerEntity):
    """One that notes what it's told."""

    _attr_should_poll = False

    def __init__(self, name, can=SPEAKER, kind=Kind.SPEAKER, state=Is.PLAYING, **more):
        self._attr_name = self._attr_unique_id = name
        self._attr_supported_features, self._attr_device_class, self._attr_state = can, kind, state
        self._attr_volume_level = 0.3
        self.did, self.cover, self.broken = [], None, False
        for key, value in more.items():
            setattr(self, f"_attr_{key}", value)

    @property
    def media_image_hash(self):
        return f"mark{len(self.cover)}" if self.cover else None

    async def async_get_media_image(self):
        return self.cover, "image/png"

    def _note(self, *what):
        if self.broken:
            raise RuntimeError("no network at speaker.home.test")
        self.did.append(what if len(what) > 1 else what[0])

    async def async_media_pause(self):
        self._note("pause")
        self._attr_state = Is.PAUSED
        self.async_write_ha_state()

    async def async_media_play(self):
        self._note("play")

    async def async_media_next_track(self):
        self._note("next")

    async def async_media_previous_track(self):
        self._note("previous")

    async def async_set_volume_level(self, volume):
        self._note("volume", volume)

    async def async_media_seek(self, position):
        self._note("seek", round(position))

    async def async_turn_off(self):
        self._note("off")

    async def async_join_players(self, group_members):
        self._note("join", group_members)

    async def async_unjoin_player(self):
        self._note("unjoin")


def _music(name="Kitchen speaker", **more):
    return Player(name, **{"media_title": "Paper Boats", "media_artist": "The Larks", "media_content_type": "music", **more})


def _film(name="Lounge TV", **more):
    return Player(name, TV, Kind.TV, **{"media_title": "The Tin Robot", "media_content_type": "movie", "media_position": 600, "media_duration": 5400, "media_position_updated_at": dt_util.utcnow(), **more})


@pytest.fixture
def room(hass, screen, hass_ws_client, hass_client_no_auth):  # noqa: F811
    """A screen with a link in the kitchen, or in another room, and these players about the home."""

    async def start(*pairs, at="Kitchen", on=True, controls=None, hidden=(), shared=(), children=()):
        await screen({**PICKED, "playing": on})
        assert await async_setup_component(hass, "media_player", {})
        areas = ar.async_get(hass)
        ids = lambda names: [areas.async_get_or_create(name).id for name in names]  # noqa: E731
        await hass.data[DATA_INSTANCES]["media_player"].async_add_entities([player for player, _ in pairs])
        for player, where in pairs:
            er.async_get(hass).async_update_entity(player.entity_id, area_id=ids([where])[0])
            async_expose_entity(hass, conversation.DOMAIN, player.entity_id, player not in hidden)
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        more = {CONF_CONTROLS: controls} if controls is not None else {}
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **more, CONF_SHARED: ids(shared), CONF_CHILDREN: {"younger_rooms": ids(children)}}
        )
        await hass.async_block_till_done()
        _, _, key, _ = await _make(hass, hass_ws_client, at)
        socket = await _open(await hass_client_no_auth(), key)
        await socket.receive_json()
        wall = Wall(socket)
        await wall.ask("inglenook/board/listen")
        wall.now = wall.first["playing"]

        async def press(player, do, **also):
            return (await wall.ask("inglenook/board/play", player=player.entity_id, do=do, **also))["success"]

        return wall, press

    return start


# --- what a screen may not do ------------------------------------------------

async def test_it_is_off_until_it_is_ticked(room, no_provider):
    player = _music()
    wall, press = await room((player, "Kitchen"), on=False)
    assert wall.now == [] and not await press(player, "pause") and player.did == []


async def test_it_needs_music_to_be_something_a_room_may_do(room, no_provider):
    player = _music()
    wall, press = await room((player, "Kitchen"), controls=["lights"])
    assert wall.now == [] and not await press(player, "pause") and player.did == []


async def test_another_room_is_not_shown_and_not_reached(room, no_provider):
    here, bedroom = _music(), _music("Bedroom speaker", media_title="Something private", media_image_hash="x")
    bedroom.cover = _picture()
    wall, press = await room((here, "Kitchen"), (bedroom, "Bedroom"))
    assert [each["title"] for each in wall.now] == ["Paper Boats"]
    for do in playing.DOES:
        assert not await press(bedroom, do, volume=100, other=here.entity_id)
        # Nor by saying it's in that room
        assert not await press(bedroom, do, volume=100, other=here.entity_id, room="bedroom")
    assert bedroom.did == [] and here.did == []
    assert (await wall.ask("inglenook/board/cover", player=bedroom.entity_id, room="bedroom"))["result"] is None


async def test_one_hidden_from_assist_is_left_alone(room, no_provider):
    player = _music()
    player.cover = _picture()
    wall, press = await room((player, "Kitchen"), hidden=(player,))
    assert wall.now == [] and not await press(player, "pause") and player.did == []
    assert (await wall.ask("inglenook/board/cover", player=player.entity_id))["result"] is None


async def test_nothing_but_a_player_can_be_reached(hass, room, no_provider):
    hass.states.async_set("lock.front_door", "locked")
    wall, _ = await room((_music(), "Kitchen"))
    calls = []
    hass.bus.async_listen("call_service", lambda event: calls.append(event.data))
    for do in playing.DOES:
        assert not (await wall.ask("inglenook/board/play", player="lock.front_door", do=do))["success"]
    assert not (await wall.ask("inglenook/board/play", player="lock.front_door", do="unlock"))["success"]
    assert calls == []


async def test_music_never_goes_into_a_childs_room_or_out_of_one(room, no_provider):
    kitchen, pips, lounge = _music(), _music("Pips speaker", state=Is.IDLE), _music("Lounge speaker", state=Is.IDLE)
    wall, press = await room((kitchen, "Kitchen"), (pips, "Pips room"), (lounge, "Lounge"), children=["Pips room"])
    assert [each["name"] for each in wall.now[0]["others"]] == ["Lounge"]
    assert not await press(kitchen, "add", other=pips.entity_id)
    assert not await press(kitchen, "remove", other=pips.entity_id)
    assert kitchen.did == [] and pips.did == []


async def test_a_childs_screen_keeps_to_its_own_room(room, no_provider):
    kitchen, pips = _music(), _music("Pips speaker", media_title="The Sleepy Snail")
    wall, press = await room((kitchen, "Kitchen"), (pips, "Pips room"), at="Pips room", children=["Pips room"], shared=["Kitchen", "Pips room"])
    assert [(each["title"], each["others"]) for each in wall.now] == [("The Sleepy Snail", [])]
    assert not await press(pips, "add", other=kitchen.entity_id) and not await press(kitchen, "pause")
    assert await press(pips, "pause") and pips.did == ["pause"] and kitchen.did == []


# --- what it shows -----------------------------------------------------------

async def test_a_song_and_a_film(room, no_provider):
    wall, _ = await room((_film(), "Lounge"), (_music(), "Kitchen"), shared=["Kitchen", "Lounge"])
    song, film = wall.now
    assert (song["what"], song["title"], song["by"], song["room"], song["on"], song["volume"]) == ("music", "Paper Boats", "The Larks", "Kitchen", True, 30)
    assert (film["what"], film["title"], film["by"], film["room"]) == ("film", "The Tin Robot", None, "Lounge")
    assert "off" in film["does"] and "off" not in song["does"]  # pausing is enough for a song
    assert {"back", "forward"} <= set(film["does"]) and not {"back", "forward"} & set(song["does"])


async def test_speakers_playing_together_are_shown_once(hass, room, no_provider):
    both = ["media_player.kitchen_speaker", "media_player.lounge_speaker"]
    kitchen, lounge = _music(group_members=both), _music("Lounge speaker", group_members=both)
    wall, press = await room((kitchen, "Kitchen"), (lounge, "Lounge"), shared=["Kitchen", "Lounge"])
    assert len(wall.now) == 1 and wall.now[0]["others"] == [{"id": lounge.entity_id, "name": "Lounge", "on": True}]
    assert await press(kitchen, "remove", other=lounge.entity_id)
    assert lounge.did == ["unjoin"] and kitchen.did == []


async def test_a_tv_and_the_library_on_it_are_one_film(room, no_provider):
    wall, _ = await room((_film(), "Kitchen"), (_film("Library on the TV"), "Kitchen"))
    assert len(wall.now) == 1


@pytest.mark.parametrize("more", [
    {"state": Is.IDLE}, {"state": Is.OFF}, {"media_title": None, "media_artist": None},
    {"media_content_id": "http://home.test/api/tts_proxy/abc.mp3"}, {"media_content_id": "media-source://tts/home?message=dinner"},
])
async def test_what_is_not_worth_showing(room, no_provider, more):
    wall, _ = await room((_music(**more), "Kitchen"))
    assert wall.now == []


async def test_it_hears_of_a_new_song_and_not_of_every_second(hass, room, no_provider):
    player = _music(media_position=1)
    wall, _ = await room((player, "Kitchen"))
    player._attr_media_position = 2
    player.async_write_ha_state()
    player._attr_media_title = "Tall Ships"
    player.async_write_ha_state()
    assert [each["title"] for each in (await wall.hears())["event"]["playing"]] == ["Tall Ships"]


async def test_something_paused_goes_after_a_while(hass, room, no_provider, monkeypatch):
    player = _music(state=Is.PAUSED)
    wall, _ = await room((player, "Kitchen"))
    assert wall.now[0]["on"] is False
    monkeypatch.setattr(playing, "FORGET_PAUSED", timedelta(0))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    while "playing" not in (heard := (await wall.hears())["event"]):
        pass
    assert heard["playing"] == []


async def test_the_cover_is_small_and_drawn_again(room, no_provider):
    player = _music()
    player.cover = _picture()
    wall, _ = await room((player, "Kitchen"))
    assert wall.now[0]["cover"] == player.media_image_hash
    sent = base64.b64decode((await wall.ask("inglenook/board/cover", player=player.entity_id))["result"])
    with Image.open(BytesIO(sent)) as cover:
        assert cover.format == "JPEG" and cover.size == (480, 480)
    player.cover = b"<svg onload='x'></svg>"
    assert (await wall.ask("inglenook/board/cover", player=player.entity_id))["result"] is None


# --- the buttons -------------------------------------------------------------

async def test_the_buttons(room, no_provider):
    player, other = _music(), _music("Lounge speaker", state=Is.IDLE)
    wall, press = await room((player, "Kitchen"), (other, "Lounge"))
    for do in ("next", "previous", "pause", "play"):
        assert await press(player, do)
    assert await press(player, "volume", volume=45) and not await press(player, "volume")
    assert await press(player, "add", other=other.entity_id)
    assert player.did == ["next", "previous", "pause", "play", ("volume", 0.45), ("join", [other.entity_id])]


async def test_going_back_and_forward_in_a_film(room, no_provider):
    film = _film(state=Is.PAUSED)
    _, press = await room((film, "Kitchen"))
    assert await press(film, "back") and await press(film, "forward")
    film._attr_media_position = 5
    film.async_write_ha_state()
    assert await press(film, "back")
    film._attr_media_position = 5390
    film.async_write_ha_state()
    assert await press(film, "forward") and await press(film, "off")
    assert film.did == [("seek", 590), ("seek", 630), ("seek", 0), ("seek", 5399), "off"]


async def test_only_what_the_player_says_it_can_do(room, no_provider):
    player = _music(can=Can.PLAY)
    wall, press = await room((player, "Kitchen"))
    assert wall.now[0]["does"] == ["play"] and wall.now[0]["others"] == []
    assert not await press(player, "pause") and player.did == []


async def test_one_that_fails_says_so_and_no_more(room, no_provider, caplog):
    player = _music()
    player.broken = True
    _, press = await room((player, "Kitchen"))
    assert not await press(player, "next") and "speaker.home.test" not in "".join(
        each.getMessage() for each in caplog.records if "inglenook" in each.name
    )


async def test_a_phone_signed_in_sees_them_all(hass, room, no_provider, hass_ws_client):
    bedroom = _music("Bedroom speaker", media_title="Tall Ships")
    await room((_music(), "Kitchen"), (bedroom, "Bedroom"))
    phone = await hass_ws_client(hass)
    await phone.send_json_auto_id({"type": "inglenook/board/listen"})
    await phone.receive_json()
    assert {each["title"] for each in (await phone.receive_json())["event"]["playing"]} == {"Paper Boats", "Tall Ships"}
