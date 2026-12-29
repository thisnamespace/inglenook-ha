"""Speakers with music in them, and a TV with a series on. They make no sound, and every
song, band, station and programme is invented."""
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass as Is,
    MediaPlayerDeviceClass as Kind,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Can,
    MediaPlayerState,
    SearchMedia,
)

from . import put_in

MUSIC = {
    "Songs": (Is.TRACK, ["Paper Boats", "Tall Ships", "Kettle On", "Rude Song (Explicit)"]),
    "Artists": (Is.ARTIST, ["The Larks", "Marlow & Finch", "The Sunday Slippers"]),
    "Playlists": (Is.PLAYLIST, ["Cooking", "Smooth Jazz", "Sunday Lunch"]),
    "Radio stations": (Is.CHANNEL, ["Harbour FM", "Hilltop Radio"]),
    "Films": (Is.MOVIE, ["The Tin Robot"]),  # it should never play as music
}
BY = {"Paper Boats": "The Larks", "Tall Ships": "Marlow & Finch", "Kettle On": "The Sunday Slippers"}
EPISODES = ["The New Boat", "Fog", "A Letter for Marlow", "High Tide"]
BASICS = Can.PLAY | Can.PAUSE | Can.VOLUME_SET | Can.VOLUME_STEP | Can.TURN_ON | Can.TURN_OFF | Can.NEXT_TRACK | Can.PLAY_MEDIA


def _thing(title, kind):
    return BrowseMedia(title=title, media_class=kind, media_content_id=title, media_content_type=str(kind), can_play=True, can_expand=False)


def _folder(title, children=None):
    return BrowseMedia(
        title=title, media_class=Is.DIRECTORY, media_content_id=f"folder {title}", media_content_type="folder", can_play=False, can_expand=True, children=children)


class Pretend(MediaPlayerEntity):
    _attr_should_poll = False
    _attr_volume_level = 0.3

    def __init__(self, name, room, kind, can, state):
        self._attr_name, self._attr_unique_id, self.room = name, f"pretend_{name.lower().replace(' ', '_')}", room
        self._attr_device_class, self._attr_supported_features, self._attr_state = kind, can, state

    async def async_added_to_hass(self):
        put_in(self.hass, self, self.room)

    def _now(self, state):
        self._attr_state = state
        self.async_write_ha_state()

    async def async_media_play(self):
        self._now(MediaPlayerState.PLAYING)

    async def async_media_pause(self):
        self._now(MediaPlayerState.PAUSED)

    async def async_turn_on(self):
        self._now(MediaPlayerState.ON)

    async def async_turn_off(self):
        self._now(MediaPlayerState.OFF)

    async def async_set_volume_level(self, volume):
        self._attr_volume_level = volume
        self.async_write_ha_state()


class Speaker(Pretend):
    async def async_browse_media(self, media_content_type=None, media_content_id=None):
        if media_content_id is None:
            return _folder("Everything", [_folder(name) for name in MUSIC])
        name = media_content_id.removeprefix("folder ")
        kind, titles = MUSIC[name]
        return _folder(name, [_thing(title, kind) for title in titles])

    async def async_search_media(self, query):
        """A title or who it's by. Like some real ones, it finds films too if it's let."""
        words = set(query.search_query.casefold().split())
        found = []
        for kind, titles in MUSIC.values():
            if query.media_filter_classes and kind not in query.media_filter_classes:
                continue
            found += [_thing(title, kind) for title in titles if words & set(f"{title} {BY.get(title, '')}".casefold().split()) - {"the"}]
        return SearchMedia(result=found)

    async def async_play_media(self, media_type, media_id, **kwargs):
        self._attr_media_title, self._attr_media_artist, self._attr_media_content_type = media_id, BY.get(media_id), "music"
        self._now(MediaPlayerState.PLAYING)

    async def async_media_next_track(self):
        songs = MUSIC["Songs"][1][:3]
        await self.async_play_media("track", songs[(songs.index(self._attr_media_title) + 1) % 3 if self._attr_media_title in songs else 0])


class Series(Pretend):
    _attr_media_series_title = "Lighthouse Street"
    _attr_media_content_type = "tvshow"
    episode = 0

    @property
    def media_title(self):
        return EPISODES[self.episode % len(EPISODES)]

    async def async_media_next_track(self):
        self.episode += 1
        self._now(MediaPlayerState.PLAYING)


async def async_setup_entry(hass, entry, async_add_entities):
    idle, playing = MediaPlayerState.IDLE, MediaPlayerState.PLAYING
    async_add_entities([
        Speaker("Kitchen hi-fi", "Kitchen", Kind.SPEAKER, BASICS | Can.SEARCH_MEDIA | Can.BROWSE_MEDIA, idle),
        Speaker("Study hi-fi", "Study", Kind.SPEAKER, BASICS | Can.BROWSE_MEDIA, idle),  # it can't search
        Speaker("Ella's hi-fi", "Ella's room", Kind.SPEAKER, BASICS | Can.SEARCH_MEDIA | Can.BROWSE_MEDIA, idle),
        Series("Den TV", "Den", Kind.TV, BASICS & ~Can.PLAY_MEDIA, playing),
        Series("Study TV", "Study", Kind.TV, Can.PLAY | Can.PAUSE, playing),  # it can't skip
    ])
