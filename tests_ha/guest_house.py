"""An invented house with a guests' page, and stand-ins for the phones. Used by the guests' tests."""
import asyncio
import json
from types import SimpleNamespace

import aiohttp
from homeassistant.components import conversation
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component
from test_frames import Lamp
from test_playing import TV, Kind, Player

from custom_components.inglenook import guest_desk
from custom_components.inglenook.const import DOMAIN

NANAS, SAMS, OUTSIDE, FAMILYS = "192.168.1.50", "192.168.1.51", "203.0.113.9", "100.101.102.103"
# Each phone comes from its own end of this machine, and the tests say where that is
PLACES = {"127.0.0.1": NANAS, "127.0.0.2": SAMS, "127.0.0.3": OUTSIDE, "127.0.0.4": FAMILYS, "127.0.0.5": "127.0.0.1"}

ALLERGIES = "Ella: PEANUTS.\n  Pip - penicillin (bad rash), & <b>bees</b>"
SETTINGS = {
    "on": True, "port": 0, "address": "guests.example.com", "calendars": ["calendar.family"],
    "babysitter": ["today", "meals", "bedtimes", "call", "allergies", "children", "food", "wifi", "lights", "music", "heating"],
    "grandparent": ["today", "meals", "bedtimes", "call", "lights", "music"],
    "friend": ["wifi", "lights", "music"],
    "contacts": [{"name": "Jo", "number": "07700 900123", "note": "Next door"}],
    "bedtimes": [{"name": "Pip", "time": "19:00:00", "note": "One story"}, {"name": "Ella", "time": "20:15:00"}],
    "children": [{"name": "Pip", "routine": "Bath, then two stories.\nLeave the door open.", "likes": "Trains", "dislikes": "The dark"}, {"name": "Ella", "likes": "Drawing"}],
    "food": [{"time": "17:30:00", "what": "Tea", "note": "Cut grapes lengthways"}, {"time": "15:00:00", "what": "Snack"}],
    "allergies": ALLERGIES, "wifi_name": "Larkfield guests", "wifi_password": "blue-kettle-42",
    "thermostats": ["climate.hall"], "heating_minutes": 60,
}


class Thermostat(ClimateEntity):
    """One that does as it's told, or is told by hand."""

    _attr_should_poll = False
    _attr_temperature_unit = "°C"
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.AUTO, HVACMode.OFF, HVACMode.COOL]
    _attr_min_temp, _attr_max_temp, _attr_target_temperature_step = 5, 30, 0.5
    _attr_current_temperature = 17.4

    def __init__(self, name="Hall", to=18.0, mode=HVACMode.HEAT, presets=None):
        self._attr_name = self._attr_unique_id = name
        self._attr_target_temperature, self._attr_hvac_mode = to, mode
        self._attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
        if presets:
            self._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
            self._attr_preset_modes, self._attr_preset_mode = presets, presets[0]
        self.did, self.broken, self.deaf = [], False, False

    async def async_set_temperature(self, temperature=None, **_):
        if self.broken:
            raise RuntimeError
        self.did.append(temperature)
        if not self.deaf:
            self.by_hand(temperature)

    async def async_set_hvac_mode(self, hvac_mode):
        self.did.append(str(hvac_mode))
        self._attr_hvac_mode = hvac_mode
        self.async_write_ha_state()

    async def async_set_preset_mode(self, preset_mode):
        self.did.append(preset_mode)
        self._attr_preset_mode = preset_mode
        self.async_write_ha_state()

    def by_hand(self, to=None, mode=None):
        if to is not None:
            self._attr_target_temperature = to
        if mode is not None:
            self._attr_hvac_mode = mode
        self.async_write_ha_state()


async def add(hass, domain, room, *made, shown=True):
    """Real ones, in place of the shared home's stand-ins."""
    if domain != "media_player" and domain not in hass.data.get("real_ones", ()):  # that one has none
        for service in list(hass.services.async_services().get(domain, {})):
            hass.services.async_remove(domain, service)
        if domain in hass.config.components:
            hass.config.components.remove(domain)
        assert await async_setup_component(hass, domain, {})
        hass.data.setdefault("real_ones", set()).add(domain)
    area = ar.async_get(hass).async_get_or_create(room).id
    await hass.data[DATA_INSTANCES][domain].async_add_entities(list(made))
    for each in made:
        er.async_get(hass).async_update_entity(each.entity_id, area_id=area)
        async_expose_entity(hass, conversation.DOMAIN, each.entity_id, shown)
    await hass.async_block_till_done()


async def furnish(hass):
    """Three rooms, one of them private, and one of everything a guest must never reach."""
    hass.config.country = "GB"  # so there's a number to call
    house = SimpleNamespace(
        lamp=Lamp("Kitchen lamp", on=True, brightness=128), hidden=Lamp("Boiler light"), bedroom=Lamp("Bedroom lamp"),
        speaker=Player("Kitchen speaker", media_title="Clair de Lune", media_artist="Debussy", media_content_type="music"),
        tv=Player("Kitchen TV", TV, Kind.TV, media_title="A Private Film"), bedroom_speaker=Player("Bedroom speaker"),
        hall=Thermostat(),
    )
    hass.states.async_remove("light.kitchen_lamp")  # a stand-in with the same name
    await add(hass, "light", "Kitchen", house.lamp)
    await add(hass, "light", "Kitchen", house.hidden, shown=False)
    await add(hass, "light", "Bedroom", house.bedroom)
    await add(hass, "media_player", "Kitchen", house.speaker, house.tv)
    await add(hass, "media_player", "Bedroom", house.bedroom_speaker)
    await add(hass, "climate", "Hall", house.hall)
    return house


def entry_of(hass):
    return hass.config_entries.async_entries(DOMAIN)[0]


async def settle(hass, **more):
    """Change the guests' settings, and wait for it to start again."""
    entry = entry_of(hass)
    guests_, options = {**entry.options.get("guests", {}), **more.pop("guests", {})}, {**entry.options, **more}
    hass.config_entries.async_update_entry(entry, options={**options, "guests": guests_})
    await hass.async_block_till_done()


def door(hass):
    return hass.data.get(guest_desk._DOOR)


class Phone:
    """A guest's own phone, somewhere on the network."""

    def __init__(self, hass, place="127.0.0.1", key=None):
        self.hass, self.place, self.key, self.ticket = hass, place, key, None
        self.web = aiohttp.ClientSession(connector=aiohttp.TCPConnector(local_addr=(place, 0), force_close=True))
        self.socket, self.inbox, self.heard, self._n, self._reading = None, None, [], 0, None

    @property
    def at(self):
        return f"http://127.0.0.1:{door(self.hass).port}"

    async def connect(self, headers=None, **first):
        await self.leave()
        self.socket = await self.web.ws_connect(f"{self.at}/socket", headers={"Origin": self.at, **(headers or {})})
        self.inbox = asyncio.Queue()
        self._reading = asyncio.create_task(self._read(self.socket, self.inbox))
        if first:
            await self.socket.send_json(first)
        return self

    async def _read(self, socket, inbox):
        """All the time, as a browser does, or it wouldn't notice being closed."""
        while (message := await socket.receive()).type is aiohttp.WSMsgType.TEXT:
            inbox.put_nowait(json.loads(message.data))
        inbox.put_nowait(int(message.data) if message.type is aiohttp.WSMsgType.CLOSE else 1006)

    async def leave(self):
        if self.socket:
            await self.socket.close()
            await self._reading

    async def hears(self, wanted=None):
        """The next thing said, or the next of one kind. A number is why it was closed."""
        while True:
            said = await asyncio.wait_for(self.inbox.get(), 4)
            if isinstance(said, int):
                return said
            self.heard.append(said)
            if wanted in (None, said["type"]):
                return said

    async def turned_away(self, **headers):
        """What the socket says to somebody it won't talk to."""
        async with self.web.get(f"{self.at}/socket", headers={"Origin": self.at, **headers}) as reply:
            return reply.status

    async def knock(self, code):
        """Use a code. The number it's told to show, or why not."""
        await self.connect(code=code)
        said = await self.hears()
        if isinstance(said, int):
            return said
        self.ticket = said["ticket"]
        return (await self.hears("waiting"))["number"]

    async def let_in(self):
        self.key = (await self.hears("yes")).get("key", self.key)
        assert await self.hears() == 1000
        return self

    async def visit(self):
        """The page, once it's been let in."""
        await self.connect(key=self.key)
        hello = await self.hears()
        if isinstance(hello, int):
            return hello
        return {**hello, **await self.hears("live"), **await self.hears("day")}

    async def ask(self, do, id, **more):  # noqa: A002
        self._n += 1
        await self.socket.send_json({"do": do, "id": id, "n": self._n, **more})
        said = await self.hears("done")
        return said if isinstance(said, int) else said["done"]

