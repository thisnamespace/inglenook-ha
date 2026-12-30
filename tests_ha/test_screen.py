"""The family's screen, through a real Home Assistant with its own web pages running.
Invented people and events only."""
import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntityFeature
from settings import box, boxes, opened, save  # noqa: F401
from test_day import MARY, FakeCalendar, FakeList, home  # noqa: F401  (a fixture)

from custom_components.inglenook import board as board_module
from custom_components.inglenook.board import PAGE
from custom_components.inglenook.const import CONF_SCREEN, DOMAIN

PICKED = {
    "on": True, "calendars": ["calendar.family"], "meals": ["calendar.dinners"],
    "chores": ["todo.chores"], "shopping": ["todo.shopping_list"], "rest_after": 3,
}


class Chores(FakeList):
    _attr_name = "Chores"
    entity_id = "todo.chores"
    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self):
        self.list = [TodoItem(summary="Lay the table", uid="a", status=TodoItemStatus.NEEDS_ACTION)]
        self.broken = False

    @property
    def todo_items(self):
        return self.list

    async def async_update_todo_item(self, item):
        if self.broken:
            raise RuntimeError
        self.list = [item]
        self.async_write_ha_state()


@pytest.fixture
def screen(hass, home, hass_ws_client, hass_client_no_auth):  # noqa: F811
    async def start(picked=PICKED):
        _, _, family = await home({**MARY, CONF_SCREEN: picked})
        chores = Chores()
        await hass.data["calendar"].async_add_entities([FakeCalendar("Dinners", "Fish pie")])
        await hass.data["todo"].async_add_entities([chores])
        await hass.async_block_till_done()
        socket = await hass_ws_client(hass)

        async def ask(what="", **more):
            await socket.send_json_auto_id({"type": f"inglenook/board{what}", **more})
            return await socket.receive_json()

        return ask, family, chores

    return start


async def test_what_is_on_it(hass, screen, no_provider):
    ask, _, _ = await screen()
    board = (await ask())["result"]
    assert board["name"] == "Mary" and board["rest_after"] == 180 and board["unread"] is False
    today = board["days"][0]
    assert [(e["time"], e["title"], e["who"]) for e in today["events"]] == [("23:00", "Swimming lesson", ["Family"])]
    assert today["meals"] == ["Fish pie"]
    assert board["chores"] == [{"id": "todo.chores", "name": "Chores", "items": [{"uid": "a", "text": "Lay the table"}]}]
    assert [i["text"] for i in board["shopping"][0]["items"]] == ["Oat milk"]
    # Not the calendar that wasn't picked, nor where anything is
    assert "Secret" not in str(board) and "Larkfield" not in str(board)


async def test_whose_calendars_they_are_so_each_keeps_a_colour(hass, screen, no_provider):
    ask, _, _ = await screen({**PICKED, "calendars": ["calendar.dinners", "calendar.family"]})
    assert (await ask())["result"]["everyone"] == ["Dinners", "Family"]  # in the order they were picked
    # Once the owner has said who lives here, nothing else is given a face
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "family": ["family "]})
    await hass.async_block_till_done()
    assert (await ask())["result"]["everyone"] == ["Family"]


async def test_the_page_is_there_and_needs_no_internet(hass, screen, no_provider, hass_client_no_auth):
    await screen()
    panel = hass.data[DATA_PANELS][PAGE]
    assert panel.require_admin is False
    web = await hass_client_no_auth()
    for file in ("board.js", "cork.webp", "real/clock.webp", "real/pin-red.webp", "fonts/patrick-hand.woff2", "fonts/reenie-beanie.woff2"):
        assert (await web.get(f"/inglenook_screen/{file}")).status == 200
    assert (await web.get("/inglenook_screen/../const.py")).status == 404


async def test_the_address_changes_when_any_file_does(hass, tmp_path, monkeypatch):
    (tmp_path / "real").mkdir()
    (tmp_path / "board.js").write_text("a")
    (tmp_path / "real/clock.webp").write_text("old")
    monkeypatch.setattr(board_module, "_FILES", tmp_path)
    before = board_module._stamp()
    assert before == board_module._stamp()
    (tmp_path / "real/clock.webp").write_text("new")
    assert board_module._stamp() != before


async def test_ticking_something_off_and_putting_it_back(hass, screen, no_provider):
    ask, _, chores = await screen()
    assert (await ask("/tick", list="todo.chores", uid="a", done=True))["success"]
    assert chores.list[0].status == TodoItemStatus.COMPLETED
    assert (await ask())["result"]["chores"][0]["items"] == []
    assert (await ask("/tick", list="todo.chores", uid="a", done=False))["success"]
    assert chores.list[0].status == TodoItemStatus.NEEDS_ACTION


async def test_only_on_lists_that_were_picked(hass, screen, no_provider):
    ask, _, chores = await screen({**PICKED, "chores": []})
    reply = await ask("/tick", list="todo.chores", uid="a", done=True)
    assert reply["error"]["code"] == "not_allowed"
    assert chores.list[0].status == TodoItemStatus.NEEDS_ACTION


async def test_what_cannot_be_read_or_saved_says_so(hass, screen, no_provider, caplog):
    ask, family, chores = await screen({**PICKED, "shopping": ["todo.gone"]})
    family.broken = chores.broken = True
    board = (await ask())["result"]
    assert board["unread"] is True and board["shopping"][0]["items"] is None
    assert not (await ask("/tick", list="todo.chores", uid="a", done=True))["success"]
    assert "Secret dinner" not in caplog.text


@pytest.mark.parametrize("picked", [{}, {**PICKED, "on": False}])
async def test_off_until_it_is_switched_on(hass, home, no_provider, picked):  # noqa: F811
    await home({**MARY, CONF_SCREEN: picked})
    assert PAGE not in hass.data.get(DATA_PANELS, {})


async def test_switching_it_off_takes_the_page_and_the_data_away(hass, screen, no_provider):
    ask, _, _ = await screen()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await save(hass, entry, {CONF_SCREEN: {**PICKED, "on": False}})
    await hass.async_block_till_done()
    assert PAGE not in hass.data[DATA_PANELS]
    assert (await ask())["error"]["code"] == "not_found"
    assert (await ask("/tick", list="todo.chores", uid="a", done=True))["error"]["code"] == "not_allowed"
