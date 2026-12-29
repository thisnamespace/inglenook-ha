"""The family's own questions, through a real Home Assistant with calendars and lists.
Everything is invented, and nothing here may be sent."""
import pytest
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_day import MARY, FakeList, home  # noqa: F401  (a fixture)
from test_entity import _setup, _speaker_in
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook.const import CONF_ASKING, CONF_CONTROLS, CONF_FAMILY, CONF_SCENES, CONF_SCREEN, DOMAIN
from custom_components.inglenook.controls import DAY, DEFAULT_CONTROLS
from custom_components.inglenook.permission import DONT_ASK
from custom_components.inglenook.place_rule import ROOM_REFUSAL
from custom_components.inglenook.voice_words import DAY_OFF, LIST_NOT_SAVED, NOT_FROM_HERE, NOT_ON_THE_LIST, WHAT_TO_DO


@pytest.fixture
def ask(hass, screen):  # noqa: F811
    """With the screen's calendars and lists picked, and nothing asked before sending, so
    anything that isn't answered at home would show up at the provider."""

    async def start(*events, **more):
        _, family, _ = await screen({**PICKED, "calendars": ["calendar.family"]})
        family._titles = (*family._titles, *events)
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_ASKING: DONT_ASK, CONF_FAMILY: ["Pip"], **more}
        )
        await hass.async_block_till_done()
        from homeassistant.components import conversation
        from homeassistant.core import Context

        kitchen = _speaker_in(hass, "Kitchen")

        async def say(text):
            done = await conversation.async_converse(
                hass, text, None, Context(), language="en", agent_id="conversation.inglenook", device_id=kitchen
            )
            return done.response.speech.get("plain", {}).get("speech", "")

        return say

    return start


@pytest.mark.parametrize("said, part", [
    ("what's for dinner", "Fish pie"), ("what's on the meal plan", "Fish pie"),
    ("what chores are there", "Lay the table"), ("what's on the shopping list", "Oat milk"),
    ("is milk on the shopping list", "Yes, Oat milk"), ("what's on this week", "Swimming lesson"),
    ("when is swimming", "Swimming lesson"), ("have we got swimming today", "Swimming lesson"),
    ("when is Pip's football", "can't see"), ("what's Pip doing tomorrow", "nothing in the calendar for Pip"),
    ("how many days until Christmas", "until Christmas"), ("what's 15 percent of 60", "9"),
    ("what's on the packing list", "can't see a packing list"),
])
async def test_answered_at_home(ask, provider, said, part):
    say = await ask()
    assert part in await say(said)
    assert provider.requests == []


@pytest.mark.parametrize("said", ["where is Pip", "are we away next week", "what's the wifi password", "when is our flight", "is Pip home"])
async def test_never_said_in_a_room_or_sent(ask, provider, said):
    say = await ask()
    assert await say(said) == ROOM_REFUSAL
    assert provider.requests == []


async def test_with_the_day_ahead_unticked_it_says_so_and_sends_nothing(ask, provider):
    say = await ask(**{CONF_CONTROLS: list(DEFAULT_CONTROLS)})
    for said in ("what's for dinner", "what chores are there", "when is Pip's football", "what's on Friday"):
        assert (await say(said)).startswith(DAY_OFF)
    assert provider.requests == []


async def test_a_trip_is_found_and_not_told(ask, provider):
    say = await ask("Flight to Rome")
    assert await say("when is the flight to Rome") == ROOM_REFUSAL
    assert "Rome" not in await say("what's on this week")
    assert provider.requests == []


async def test_the_wide_world_still_goes(ask, provider):
    say = await ask()
    await say("when is the next Olympics")
    await say("what should we have for dinner")
    assert len(provider.requests) == 2
    assert not any(word in str(provider.requests) for word in ("Swimming", "Fish pie", "Oat milk"))


async def test_and_another_day(ask, provider):
    say = await ask()
    await say("what's on today")
    day = f"{dt_util.now().date():%A}"
    assert "Swimming lesson" in await say(f"and {day}?")
    assert provider.requests == []


async def test_two_lights_at_once_or_neither(hass, no_provider):
    from homeassistant.components import conversation
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity

    say, calls = (await _setup(hass))[:2]
    hass.states.async_set("light.hall", "off", {"friendly_name": "Hall light"})
    async_expose_entity(hass, conversation.DOMAIN, "light.hall", True)
    await say("turn on the kitchen lamp and the hall light")
    assert len(calls["light"]) == 2
    for second in ("the front door", "the siren", "the garage door"):
        assert await say(f"turn on the kitchen lamp and {second}") in (ROOM_REFUSAL, NOT_FROM_HERE)
    assert len(calls["light"]) == 2 and not calls["unlock"] and not calls["open"] and not calls["switch"]


async def test_a_scene_by_the_words_people_use(hass, no_provider):
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(
        hass, "scene", {"scene": [{"name": "Film night", "entities": {"light.kitchen_lamp": "off"}}]}
    )
    await hass.async_block_till_done()
    ran = []
    hass.bus.async_listen("call_service", lambda e: ran.append(e.data) if e.data["domain"] == "scene" else None)
    say, _ = (await _setup(hass, {CONF_CONTROLS: [*DEFAULT_CONTROLS, "watch"], CONF_SCENES: ["scene.film_night"]}))[:2]
    await say("turn on film night")
    await hass.async_block_till_done()
    assert [call["service"] for call in ran] == ["turn_on"]


@pytest.mark.parametrize("said, part", [
    ("who has swimming today", "Swimming lesson"), ("what's on the 31st of June", "I don't know that date"), ("what day is Christmas", "Christmas is on"),
    ("how long until midnight", "until midnight tonight"), ("what can you do", "alarms and reminders"),
])
async def test_more_that_never_leaves(ask, no_provider, said, part):
    say = await ask()
    assert part in await say(said)


async def test_stop_with_nothing_ringing(ask, no_provider):
    say = await ask()
    assert await say("stop") == "There's nothing ringing in here."
    assert await say("turn it on") == WHAT_TO_DO


class Groceries(FakeList):
    _attr_name = "Shopping"
    entity_id = "todo.shopping"
    _attr_supported_features = TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self):
        self.list, self.broken = [TodoItem(summary="Milk", uid="a", status=TodoItemStatus.NEEDS_ACTION)], False

    @property
    def todo_items(self):
        return self.list

    async def async_create_todo_item(self, item):
        if self.broken:
            raise HomeAssistantError("Secret dinner")
        self.list = [*self.list, TodoItem(summary=item.summary, uid=item.summary, status=TodoItemStatus.NEEDS_ACTION)]

    async def async_update_todo_item(self, item):
        self.list = [item if each.uid == item.uid else each for each in self.list]


@pytest.fixture
def shop(hass, ask, tmp_path, monkeypatch):
    """Home Assistant's own shopping list, and the one the family picked for its screen."""

    async def start(picked="todo.shopping", controls=None):
        say = await ask(**({CONF_CONTROLS: controls} if controls is not None else {}))
        own = MockConfigEntry(domain="shopping_list")
        own.add_to_hass(hass)
        # The web server has started by now, and won't take its pages. Nothing here opens them
        monkeypatch.setattr(hass.http, "register_view", lambda view: None)
        hass.config.config_dir = str(tmp_path)
        assert await hass.config_entries.async_setup(own.entry_id)
        groceries = Groceries()
        await hass.data["todo"].async_add_entities([groceries])
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_SCREEN: {**PICKED, "shopping": [picked]}})
        await hass.async_block_till_done()
        return say, groceries, lambda: [each["name"] for each in own.runtime_data.items]

    return start


def _waiting(groceries):
    return [each.summary for each in groceries.list if each.status == TodoItemStatus.NEEDS_ACTION]


async def test_shopping_goes_on_the_list_the_family_can_see(shop, provider):
    say, groceries, own = await shop(controls=[*DEFAULT_CONTROLS, DAY, "tick_off"])
    assert await say("Add fish fingers and oat milk to the shopping list.") == "Added fish fingers and oat milk."
    assert await say("add milk to the shopping list") == "Added milk."
    assert _waiting(groceries) == ["Milk", "Fish fingers", "Oat milk"] and own() == []
    assert await say("take milk off the shopping list") == "Ticked off Milk."
    assert await say("take cheese off the shopping list") == NOT_ON_THE_LIST
    assert await say("tick off jam on the shopping list") == NOT_ON_THE_LIST
    assert _waiting(groceries) == ["Fish fingers", "Oat milk"]
    groceries.broken = True
    assert await say("add jam to the shopping list") == LIST_NOT_SAVED
    assert provider.requests == []


async def test_the_one_still_to_buy_is_ticked_not_last_weeks(shop, provider):
    say, groceries, _ = await shop(controls=[*DEFAULT_CONTROLS, DAY, "tick_off"])
    groceries.list = [TodoItem(summary="Milk", uid="last week", status=TodoItemStatus.COMPLETED), *groceries.list]
    assert await say("take milk off the shopping list") == "Ticked off Milk."
    assert _waiting(groceries) == []


async def test_with_no_list_picked_it_is_left_to_home_assistant(shop, provider):
    say, groceries, _ = await shop(picked="todo.gone")
    assert "Added" not in await say("add jam to the shopping list")  # two lists of that name here
    assert _waiting(groceries) == ["Milk"]


async def test_lists_unticked_adds_nothing(shop, provider):
    say, groceries, own = await shop(controls=[DAY])
    assert await say("add jam to the shopping list") == ROOM_REFUSAL
    assert _waiting(groceries) == ["Milk"] and own() == []
