"""Its name, greetings and the day ahead, through a real Home Assistant with real
calendar, to-do and weather entities. Invented people and events only."""
from datetime import timedelta

import pytest
from homeassistant.components import assist_pipeline, conversation
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity
from homeassistant.components.weather import WeatherEntity, WeatherEntityFeature
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from test_entity import _add, _none_called, _speaker_in
from test_questions import _setup_hidden

from custom_components.inglenook.const import (
    CONF_API_KEY,
    CONF_CALENDARS,
    CONF_CONTROLS,
    CONF_LISTS,
    CONF_NAME,
    DOMAIN,
)
from custom_components.inglenook.controls import (
    CONTROLS,
    DAY,
    DEFAULT_CONTROLS,
    FOLLOW_UPS,
    LISTEN,
)
from custom_components.inglenook.conversation import DAY_OFF
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice import NOT_AT_HOME
from custom_components.inglenook.voice_words import NOT_FROM_HERE

MARY = {
    CONF_NAME: "Mary",
    CONF_CONTROLS: [*DEFAULT_CONTROLS, DAY, FOLLOW_UPS, LISTEN],
    CONF_CALENDARS: ["calendar.family"],
    CONF_LISTS: ["todo.shopping_list"],
}


class FakeCalendar(CalendarEntity):
    def __init__(self, name, *titles):
        self._attr_name, self._titles, self.broken = name, titles, False
        self.entity_id = f"calendar.{name.lower()}"

    @property
    def event(self):
        return None

    async def async_get_events(self, hass, start_date, end_date):
        if self.broken:
            raise RuntimeError("Secret dinner")
        at = start_date + timedelta(hours=23)
        return [
            CalendarEvent(start=at, end=at + timedelta(minutes=30), summary=t, location="12 Larkfield")
            for t in self._titles
        ]


class FakeList(TodoListEntity):
    _attr_name = "Shopping list"
    entity_id = "todo.shopping_list"

    @property
    def todo_items(self):
        return [
            TodoItem(summary="Oat milk", uid="1", status=TodoItemStatus.NEEDS_ACTION),
            TodoItem(summary="Bread", uid="2", status=TodoItemStatus.COMPLETED),
        ]


class FakeWeather(WeatherEntity):
    _attr_name = "Home"
    entity_id = "weather.home"
    _attr_condition = "cloudy"
    _attr_native_temperature = 4
    _attr_native_temperature_unit = "°C"
    _attr_supported_features = WeatherEntityFeature.FORECAST_DAILY

    async def async_forecast_daily(self):
        now = dt_util.utcnow()
        return [
            {"datetime": (now + timedelta(days=n)).isoformat(), "condition": sky, "native_temperature": high}
            for n, (sky, high) in enumerate([("rainy", 8), ("sunny", 11)])
        ]


@pytest.fixture
async def home(hass):
    """Two calendars, one of them picked, a list and a forecast."""

    async def start(options=MARY):
        for domain in ("homeassistant", "calendar", "todo", "weather"):
            assert await async_setup_component(hass, domain, {})
        family, private = FakeCalendar("Family", "Swimming lesson"), FakeCalendar("Work", "Secret dinner")
        await hass.data["calendar"].async_add_entities([family, private])
        await hass.data["todo"].async_add_entities([FakeList()])
        await hass.data["weather"].async_add_entities([FakeWeather()])
        async_expose_entity(hass, conversation.DOMAIN, "weather.home", True)
        say, calls = await _setup_hidden(hass, options)
        return say, calls, family

    return start


async def test_good_morning_mary(hass, home, no_provider):
    say, calls, _ = await home()
    said = await say("Hi Mary, good morning")
    assert "It's 4 degrees outside and cloudy. Today looks rainy, with a high of 8." in said
    assert "One thing today: Swimming lesson at 11 pm." in said
    assert "Shopping list: Oat milk." in said
    assert said.endswith("?")
    for private in ("Secret", "Larkfield", "Bread"):
        assert private not in said
    assert _none_called(calls)


async def test_and_tomorrow(hass, home, no_provider):
    say, _, _ = await home()
    kitchen = _speaker_in(hass, "Kitchen")
    await say("what's on today", kitchen)
    said = await say("and tomorrow?", kitchen)
    assert said.startswith("Tomorrow looks sunny, with a high of 11. One thing tomorrow: Swimming")


async def test_nothing_from_the_day_is_ever_sent(hass, home, provider):
    """The report, then a question that goes to the model on the same speaker."""
    say, _, _ = await home()
    kitchen = _speaker_in(hass, "Kitchen")
    await say("good morning Mary", kitchen)
    await say("how tall is a giraffe", kitchen)
    await say("why", kitchen)
    everything = str(provider.requests)
    assert len(provider.requests) == 2
    for private in ("Swimming", "Oat milk", "degrees", "cloudy", "Shopping", "good morning"):
        assert private not in everything
    # And "tomorrow" no longer means the calendar once the subject has changed
    await say("what about tomorrow", kitchen)
    assert len(provider.requests) == 3


async def test_a_calendar_that_fails_is_said_and_its_error_is_not_logged(hass, home, no_provider, caplog):
    say, _, family = await home()
    family.broken = True
    said = await say("what's on today")
    assert "I couldn't check the calendar." in said and "nothing" not in said
    assert "Secret dinner" not in caplog.text


async def _voice_assistant(hass, **engines):
    """Point the voice assistant at Inglenook, with these engines."""
    assert await async_setup_component(hass, "assist_pipeline", {})
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    registry = er.async_get(hass)
    uses = {"conversation_engine": registry.async_get_entity_id("conversation", DOMAIN, entry.entry_id)}
    for kind, platform in engines.items():
        uses[f"{kind}_engine"] = registry.async_get_or_create(kind, platform, kind).entity_id
        uses[f"{kind}_language"] = "en"
    await assist_pipeline.async_update_pipeline(hass, assist_pipeline.async_get_pipeline(hass), **uses)


async def test_voices_that_run_at_home(hass, home, no_provider):
    say, calls, _ = await home()
    await _voice_assistant(hass, tts="wyoming", stt="wyoming")
    assert "Swimming" in await say("what's on today")
    await say("turn on the kitchen lamp")
    assert len(calls["light"]) == 1


@pytest.mark.parametrize(
    "engines",
    [
        {"tts": "google_translate", "stt": "wyoming"},
        {"tts": "elevenlabs", "stt": "wyoming"},
        {"tts": "wyoming", "stt": "cloud"},
        {"tts": "wyoming", "stt": "openai_conversation"},
        {"tts": "made_up", "stt": "wyoming"},
    ],
)
async def test_nothing_works_through_a_cloud_voice(hass, home, no_provider, engines):
    say, calls, _ = await home()
    await _voice_assistant(hass, **engines)
    for text in ("what's on today", "good morning", "how tall is a giraffe", "turn on the kitchen lamp"):
        assert await say(text) == NOT_AT_HOME
    assert _none_called(calls)


async def test_off_until_ticked(hass, home, no_provider):
    say, _, _ = await home({**MARY, CONF_CONTROLS: [*DEFAULT_CONTROLS]})
    assert await say("what's on today") == DAY_OFF
    assert await say("Mary, good morning") == "Good morning."


async def test_being_called_by_name(hass, home, provider):
    say, calls, _ = await home()
    await say("Mary, turn on the kitchen lamp")
    await say("turn on the kitchen lamp please, Mary")
    assert len(calls["light"]) == 2
    assert await say("Mary, unlock the front door") == ROOM_REFUSAL
    assert await say("hey Mary unlock the front door") == ROOM_REFUSAL
    assert await say("Mary, convert 6 ounces to grams") == "6 ounces is about 170 grams"
    assert provider.requests == []
    await say("Mary, who was Queen Mary")
    (request,) = provider.requests
    assert request["messages"] == [{"role": "user", "content": "who was Queen Mary"}]
    assert request["system"].startswith("You are Mary, a home's assistant")


async def test_it_listens_on_only_if_ticked(hass, home, provider):
    async def listens(text):
        result = await conversation.async_converse(
            hass, text, None, Context(), language="en", agent_id=agent, device_id=kitchen
        )
        return result.continue_conversation

    await home()
    kitchen = _speaker_in(hass, "Kitchen")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    agent = er.async_get(hass).async_get_entity_id("conversation", DOMAIN, entry.entry_id)
    assert await listens("good morning")
    assert await listens("Mary?")
    assert not await listens("good night")
    assert not await listens("unlock the front door")
    assert not await listens("how tall is a giraffe")
    provider.reply = {"text": "For how many people?", "stop_reason": "end_turn"}
    # A question in an answer from outside doesn't open the microphone
    assert not await listens("find me a recipe for pancakes")
    hass.config_entries.async_update_entry(
        entry, options={**MARY, CONF_CONTROLS: [*DEFAULT_CONTROLS, DAY, FOLLOW_UPS]}
    )
    await hass.async_block_till_done()
    assert not await listens("good morning")
    assert not await listens("find me a recipe for pancakes")


async def test_thats_all_ends_the_talk(hass, home, provider):
    say, _, _ = await home()
    kitchen = _speaker_in(hass, "Kitchen")
    await say("find me a recipe for pancakes", kitchen)
    assert await say("no thanks, that's all", kitchen) == "All right. I'm here if you need me."
    await say("why", kitchen)
    assert len(provider.requests[-1]["messages"]) == 1


async def test_the_homes_own_things_stay_at_home(hass, home, provider):
    say, _, _ = await home()
    for text in ("the pond pump, is it on", "so what's our pond pump up to"):
        assert await say(text) == NOT_FROM_HERE
    assert provider.requests == []


@pytest.mark.parametrize("name, error", [("Sam", "bad_name"), ("Alexa", "bad_name"), ("Mary", None), ("  Mary  ", None)])
async def test_choosing_a_name(hass, home, no_provider, name, error):
    await home()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    done = await hass.config_entries.options.async_configure(form["flow_id"], {CONF_NAME: name})
    if error:
        assert done["errors"] == {CONF_NAME: error}
    else:
        await hass.async_block_till_done()
        assert entry.options[CONF_NAME] == "Mary"


async def test_no_new_box_is_ticked_for_you():
    assert not {DAY, LISTEN, FOLLOW_UPS} & DEFAULT_CONTROLS
    assert not {DAY, LISTEN} & set(CONTROLS)


# --- the name belongs to the home -------------------------------------------

async def _set_up(hass, **typed):
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_API_KEY: "test", **typed}
    )
    await hass.async_block_till_done()
    return done


@pytest.mark.parametrize("typed, called", [({CONF_NAME: "Mrs Potter"}, "Mrs Potter"), ({}, "Nook")])
async def test_the_home_names_it_at_setup(hass, no_provider, typed, called):
    for domain in ("homeassistant", "conversation"):
        assert await async_setup_component(hass, domain, {})
    done = await _set_up(hass, **typed)
    assert done["options"][CONF_NAME] == called
    # Voice assistants point at this, so it doesn't follow the name
    state = hass.states.get("conversation.inglenook")
    assert state.name == called
    result = await conversation.async_converse(
        hass, f"{called}, what's your name", None, Context(), language="en", agent_id=state.entity_id
    )
    assert result.response.speech["plain"]["speech"].startswith(f"I'm {called}, ")


async def test_a_name_that_cannot_be_used_is_asked_for_again(hass, no_provider):
    for domain in ("homeassistant", "conversation"):
        assert await async_setup_component(hass, domain, {})
    done = await _set_up(hass, **{CONF_NAME: "Alexa"})
    assert (done["type"], done["errors"]) == ("form", {CONF_NAME: "bad_name"})
    assert not hass.config_entries.async_entries(DOMAIN)
