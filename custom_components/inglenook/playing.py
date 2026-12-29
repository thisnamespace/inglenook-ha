"""What's playing in the room a screen is in, and the buttons for it.

The sound comes from the home's own speakers and TVs. A screen is only the remote, so this
does what somebody could ask for aloud in the same room, and no more:

- Only players shown to Assist, in the screen's own room or the space it shares.
- Only if music is ticked as something a room may do.
- Adding another room's speaker never reaches into a child's room, or out of one.

What a button may do goes by what Home Assistant says that player can do. Titles are read
live and kept nowhere, and never sent to a model.
"""
from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Mapping
from datetime import timedelta
from io import BytesIO
from typing import Any

from homeassistant.components.media_player import (
    DATA_COMPONENT,
    DOMAIN as MEDIA_PLAYER,
    MediaPlayerEntityFeature as Can,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .const import CONF_CONTROLS, CONF_SCREEN, CONF_SCREEN_PLAYING
from .controls import DEFAULT_CONTROLS
from .finding import Finder, Player
from .spaces import childrens_rooms, within_reach

_LOGGER = logging.getLogger(__name__)

# Paused for longer than this, and nobody's coming back to it
FORGET_PAUSED = timedelta(minutes=30)
_ANSWER_WITHIN = 10
_SKIP = {"back": -10, "forward": 30}  # seconds
_COVER_SIDE = 480
_MOST_COVER = 10_000_000
_MOST_PIXELS = 40_000_000
_LONGEST = 200
_ON = ("playing", "buffering")
_WATCHED = ("movie", "video", "tvshow", "episode", "season", "channel")

_SERVICE = {
    "pause": ("media_pause", Can.PAUSE),
    "play": ("media_play", Can.PLAY),
    "next": ("media_next_track", Can.NEXT_TRACK),
    "previous": ("media_previous_track", Can.PREVIOUS_TRACK),
    "volume": ("volume_set", Can.VOLUME_SET),
    "louder": ("volume_up", Can.VOLUME_STEP),
    "quieter": ("volume_down", Can.VOLUME_STEP),
    "back": ("media_seek", Can.SEEK),
    "forward": ("media_seek", Can.SEEK),
    "off": ("turn_off", Can.TURN_OFF),
    "add": ("join", Can.GROUPING),
    "remove": ("unjoin", Can.GROUPING),
}
DOES = tuple(_SERVICE)


def is_on(options: Mapping[str, Any]) -> bool:
    return bool(options.get(CONF_SCREEN, {}).get(CONF_SCREEN_PLAYING)) and "music" in options.get(
        CONF_CONTROLS, DEFAULT_CONTROLS
    )


def _within(hass: HomeAssistant, options: Mapping[str, Any], room: str | None) -> list[Player]:
    """The players this screen may show and work, nearest first. One with no room is a phone
    or a browser signed in to Home Assistant, which can already see them all."""
    if not is_on(options):
        return []
    players = Finder(hass).players()
    if not room:
        return players
    near = within_reach(room, options)
    return sorted((p for p in players if p.area_id in near), key=lambda p: near.index(p.area_id))


def _could_join(hass: HomeAssistant, options: Mapping[str, Any], room: str | None, player: Player) -> list[Player]:
    """Speakers elsewhere that could play the same thing. A child's screen stays in its own
    room, and nothing is sent into a child's room from outside it."""
    children = childrens_rooms(options)
    if Can.GROUPING not in player.can or room in children or player.area_id in children:
        return []
    return [
        each
        for each in Finder(hass).players()
        if each.entity_id != player.entity_id
        and Can.GROUPING in each.can
        and each.maker == player.maker  # one make can't play in time with another
        and each.area_id not in children
    ]


def playing(hass: HomeAssistant, options: Mapping[str, Any], room: str | None) -> list[dict[str, Any]]:
    """What's on now, or was until a little while ago. Once for speakers playing together."""
    shown: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for player in _within(hass, options, room):
        state = hass.states.get(player.entity_id)
        if state is None or not _worth_showing(state):
            continue
        together = frozenset(state.attributes.get("group_members") or ())
        # A TV and the library playing on it are two players, and one film
        same = {together} if len(together) > 1 else set()
        same.add((player.area_id, _title(state)))
        if same & seen:
            continue
        seen |= same
        shown.append(_as_dict(hass, options, room, player, state))
    return sorted(shown, key=lambda each: not each["on"])


def _worth_showing(state: State) -> bool:
    if state.state not in (*_ON, "paused") or not _title(state):
        return False
    if state.state == "paused" and dt_util.utcnow() - state.last_changed > FORGET_PAUSED:
        return False
    # Somebody's announcement, and not what's on
    return "tts" not in str(state.attributes.get("media_content_id", "")).split("?")[0].casefold()


def _words(state: State, *names: str) -> str | None:
    return next((str(found)[:_LONGEST] for name in names if (found := state.attributes.get(name))), None)


def _title(state: State) -> str | None:
    return _words(state, "media_title", "media_series_title", "media_channel", "app_name", "source")


def _as_dict(
    hass: HomeAssistant, options: Mapping[str, Any], room: str | None, player: Player, state: State
) -> dict[str, Any]:
    kind = state.attributes.get("media_content_type")
    watched = kind in _WATCHED or (player.is_a_screen and kind != "music")
    volume = state.attributes.get("volume_level")
    together = state.attributes.get("group_members") or ()
    does = [name for name, (_, needs) in _SERVICE.items() if needs in player.can and name not in ("add", "remove")]
    if _position(state) is None:
        does = [name for name in does if name not in _SKIP]
    return {
        "id": player.entity_id,
        "what": "film" if watched else "music",
        "on": state.state in _ON,
        "title": _title(state),
        "by": _by(state),
        "name": player.name,
        "room": player.area,
        "here": bool(room) and player.area_id == room,
        "volume": round(volume * 100) if isinstance(volume, int | float) else None,
        "does": [name for name in does if name != "off" or watched],
        "cover": _cover_mark(hass, player.entity_id),
        "others": [
            {"id": each.entity_id, "name": each.area or each.name, "on": each.entity_id in together}
            for each in _could_join(hass, options, room, player)
        ],
    }


def _by(state: State) -> str | None:
    """Who it's by. For an episode, which programme it's from."""
    title = _title(state)
    found = _words(state, "media_artist", "media_album_artist", "media_series_title", "app_name")
    return found if found != title else None


def _cover_mark(hass: HomeAssistant, entity_id: str) -> str | None:
    """Changes when the picture does, so a screen knows to ask for the new one."""
    entity = hass.data[DATA_COMPONENT].get_entity(entity_id) if DATA_COMPONENT in hass.data else None
    try:
        return entity.media_image_hash if entity else None
    except Exception:  # noqa: BLE001  each player fails in its own way
        return None


async def async_cover(hass: HomeAssistant, options: Mapping[str, Any], room: str | None, player: str) -> str | None:
    """The album's cover or the film's poster, for a player this screen may show. Home
    Assistant fetches it, often from the music service, as it does for its own pages."""
    if player not in (each.entity_id for each in _within(hass, options, room)):
        return None
    entity = hass.data[DATA_COMPONENT].get_entity(player)
    try:
        async with asyncio.timeout(_ANSWER_WITHIN):
            raw, _ = await entity.async_get_media_image()
        small = await hass.async_add_executor_job(_small, raw) if raw and len(raw) <= _MOST_COVER else None
    except Exception:  # noqa: BLE001  each player fails in its own way, and so can a picture
        return None
    return small and base64.b64encode(small).decode()


def _small(raw: bytes) -> bytes | None:
    """Drawn again from its pixels, so it's only ever a picture."""
    from PIL import Image

    with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as cover:
        if cover.width * cover.height > _MOST_PIXELS:
            return None
        cover = cover.convert("RGB")
        cover.thumbnail((_COVER_SIDE, _COVER_SIDE))
        out = BytesIO()
        cover.save(out, "JPEG", quality=84)
        return out.getvalue()


def _position(state: State) -> float | None:
    """How far through it is now. Home Assistant is only told now and then."""
    at, when = state.attributes.get("media_position"), state.attributes.get("media_position_updated_at")
    if not isinstance(at, int | float):
        return None
    if state.state == "playing" and hasattr(when, "tzinfo"):
        at += max(0.0, (dt_util.utcnow() - when).total_seconds())
    return at


async def async_do(
    hass: HomeAssistant,
    options: Mapping[str, Any],
    room: str | None,
    player: str,
    do: str,
    volume: int | None = None,
    other: str | None = None,
) -> bool:
    """Press a button. False if this screen may not, or it didn't work."""
    found = next((each for each in _within(hass, options, room) if each.entity_id == player), None)
    state = hass.states.get(player)
    service, needs = _SERVICE[do]
    if found is None or state is None or needs not in found.can:
        return False
    data: dict[str, Any] = {"entity_id": player}
    if do == "volume":
        if volume is None:
            return False
        data["volume_level"] = volume / 100
    elif do in _SKIP:
        if (at := _position(state)) is None:
            return False
        end = state.attributes.get("media_duration")
        at = max(0, at + _SKIP[do])
        data["seek_position"] = min(at, max(0, end - 1)) if isinstance(end, int | float) else at
    elif do in ("add", "remove"):
        if other not in (each.entity_id for each in _could_join(hass, options, room, found)):
            return False
        if do == "add":
            data["group_members"] = [other]
        else:
            data["entity_id"] = other
    try:
        async with asyncio.timeout(_ANSWER_WITHIN):
            await hass.services.async_call(MEDIA_PLAYER, service, data, blocking=True)
    except Exception:  # noqa: BLE001  each player fails in its own way
        _LOGGER.warning("%s didn't do what a screen asked", player)
        return False
    return True
