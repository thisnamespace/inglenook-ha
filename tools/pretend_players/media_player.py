"""Two speakers that can play together, and a TV with a film on."""
from datetime import timedelta
from io import BytesIO

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass as Kind,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Can,
    MediaPlayerState as Is,
)
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

SONGS = [
    ("Paper Boats", "The Larks", 214, ("#E9B44C", "#D1495B", "#2E6171")),
    ("Tall Ships", "Marlow & Finch", 187, ("#1F4753", "#F2C57C", "#7FB3A6")),
    ("Kettle On", "The Sunday Slippers", 156, ("#F4E9D8", "#C8553D", "#588157")),
]
FILM = ("The Tin Robot", 5_640, ("#2B2D42", "#EF8354", "#8D99AE"))
SPEAKER = (
    Can.PAUSE | Can.PLAY | Can.NEXT_TRACK | Can.PREVIOUS_TRACK | Can.VOLUME_SET | Can.VOLUME_STEP
    | Can.VOLUME_MUTE | Can.TURN_ON | Can.TURN_OFF | Can.GROUPING
)
TV = Can.PAUSE | Can.PLAY | Can.SEEK | Can.VOLUME_SET | Can.VOLUME_STEP | Can.VOLUME_MUTE | Can.TURN_ON | Can.TURN_OFF


def _draw(colours):
    from PIL import Image, ImageDraw

    sky, sun, ground = colours
    picture = Image.new("RGB", (600, 600), sky)
    pen = ImageDraw.Draw(picture)
    pen.ellipse((330, 90, 510, 270), fill=sun)
    pen.polygon([(0, 420), (170, 350), (330, 430), (470, 380), (600, 440), (600, 600), (0, 600)], fill=ground)
    out = BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


class Pretend(MediaPlayerEntity):
    _attr_should_poll = False
    _attr_media_image_remotely_accessible = False

    def __init__(self, name, room, can, kind, state):
        self._attr_name, self._attr_unique_id, self.room = name, f"pretend_{name.lower().replace(' ', '_')}", room
        self._attr_supported_features, self._attr_device_class, self._attr_state = can, kind, state
        self._attr_volume_level, self._attr_is_volume_muted = 0.3, False
        self.track, self.with_me = 0, [self]
        self._show()

    def _show(self):
        if self._attr_device_class == Kind.TV:
            title, self._attr_media_duration, self.colours = FILM
            self._attr_media_title, self._attr_media_content_type = title, "movie"
        else:
            title, by, self._attr_media_duration, self.colours = SONGS[self.track % len(SONGS)]
            self._attr_media_title, self._attr_media_artist, self._attr_media_content_type = title, by, "music"
        self._attr_media_image_hash = title
        self._attr_media_position, self._attr_media_position_updated_at = 0, dt_util.utcnow()

    async def async_added_to_hass(self):
        area = ar.async_get(self.hass).async_get_or_create(self.room)
        er.async_get(self.hass).async_update_entity(self.entity_id, area_id=area.id)
        self.async_on_remove(async_track_time_interval(self.hass, self._go_on, timedelta(seconds=5)))

    @property
    def group_members(self):
        return [each.entity_id for each in self.with_me] if self.with_me[1:] else None

    @property
    def entity_picture(self):
        return self.media_image_local

    @property
    def media_image_hash(self):
        return self._attr_media_image_hash.replace(" ", "")

    async def async_get_media_image(self):
        return await self.hass.async_add_executor_job(_draw, self.colours), "image/png"

    def _position(self):
        since = (dt_util.utcnow() - self._attr_media_position_updated_at).total_seconds()
        return self._attr_media_position + (since if self.state == Is.PLAYING else 0)

    async def _go_on(self, _now):
        if self.state == Is.PLAYING and self._position() >= self._attr_media_duration:
            await self.async_media_next_track()

    def _together(self, state):
        for each in self.with_me:
            each._attr_media_position, each._attr_media_position_updated_at = each._position(), dt_util.utcnow()
            each._attr_state = state
            each.async_write_ha_state()

    async def async_media_pause(self):
        self._together(Is.PAUSED)

    async def async_media_play(self):
        self._together(Is.PLAYING)

    async def async_turn_on(self):
        self._together(Is.PLAYING)

    async def async_turn_off(self):
        self._together(Is.OFF)

    async def _change(self, by):
        track = self.track + by
        for each in self.with_me:
            each.track = track
            each._show()
            each.async_write_ha_state()

    async def async_media_next_track(self):
        await self._change(1)

    async def async_media_previous_track(self):
        await self._change(-1)

    async def async_media_seek(self, position):
        self._attr_media_position, self._attr_media_position_updated_at = position, dt_util.utcnow()
        self.async_write_ha_state()

    async def async_set_volume_level(self, volume):
        self._attr_volume_level = volume
        self.async_write_ha_state()

    async def async_mute_volume(self, mute):
        self._attr_is_volume_muted = mute
        self.async_write_ha_state()

    async def async_join_players(self, group_members):
        every = {each.entity_id: each for each in EVERY}
        for each in (every[name] for name in group_members if name in every):
            await each.async_unjoin_player()
            each.with_me = self.with_me
            self.with_me.append(each)
            each.track = self.track
            each._show()
        self._together(self.state)

    async def async_unjoin_player(self):
        others, self.with_me = [each for each in self.with_me if each is not self], [self]
        if not others:
            return
        for each in others:
            each.with_me = others
            each.async_write_ha_state()
        self._attr_state = Is.IDLE
        self.async_write_ha_state()


EVERY = []


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    EVERY[:] = [
        Pretend("Kitchen speaker", "Kitchen", SPEAKER, Kind.SPEAKER, Is.PLAYING),
        Pretend("Living room speaker", "Living Room", SPEAKER, Kind.SPEAKER, Is.IDLE),
        Pretend("Living room TV", "Living Room", TV, Kind.TV, Is.PLAYING),
    ]
    async_add_entities(EVERY)
