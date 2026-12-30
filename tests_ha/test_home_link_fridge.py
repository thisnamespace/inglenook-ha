"""What phones put on the fridge, on the family's screen and by voice, through a real Home
Assistant. Everybody and everything is invented."""
from datetime import timedelta

import pytest
from homeassistant.components import conversation
from homeassistant.components.todo import TodoItem, TodoItemStatus
from homeassistant.core import Context
from homeassistant.util import dt as dt_util
from pretend import ago, linked, soon  # noqa: F401  (a fixture)
from test_day import home  # noqa: F401  (a fixture)
from test_entity import _speaker_in
from test_screen import PICKED, screen  # noqa: F401  (a fixture)

from custom_components.inglenook import link_shared
from custom_components.inglenook.board import async_board
from custom_components.inglenook.const import CONF_CALENDARS, CONF_LISTS
from custom_components.inglenook.link_fridge import QUIET, QUIET_CHILD
from custom_components.inglenook.link_shared import LINK


@pytest.fixture
def expected_lingering_timers():
    return True


def _day(ahead):
    return (dt_util.now().date() + timedelta(days=ahead)).isoformat()


def _titles(board, day=1):
    return [(each["title"], each["who"]) for each in board["days"][day]["events"] if each["title"] != "Swimming lesson"]


def _shopping(board):
    return [each["text"] for one in board["shopping"] for each in one["items"]]


def _line(its, text, **more):
    return {"id": its, "at": ago(minutes=1), "text": text, "done": False, **more}


def _event(its, title, day=1, who=(), **more):
    return {"id": its, "title": title, "who": list(who), **soon(day), **more}


def _fridge(**change):
    return {
        "parts": ["events", "meals", "chores", "shopping"],
        "events": [_event("1", "Sports day", who=["Ella"]), _event("2", "Flight to Rome"), _event("3", "Party at 12 Larkfield Road")],
        "meals": [{"day": _day(1), "slot": "dinner", "title": "Shepherd's pie", "uses": "Sunday's roast"}],
        "chores": [{"id": "c", "at": ago(minutes=1), "title": "Bins out", "who": "Ella", "due": _day(0)}],
        "shopping": [_line("milk", "Milk"), _line("oat milk", "Oat milk")],
        **change,
    }


async def test_it_goes_on_the_screen_and_a_trip_and_an_address_dont(linked, no_provider):  # noqa: F811
    it = await linked()
    answer = await (await it.phone()).ask("fridge", _fridge())
    assert answer["accepted"] == {"events": 1, "meals": 1, "chores": 1, "shopping": 2} and answer["at"].endswith("Z")
    board = await it.board()
    assert _titles(board) == [("Sports day", ["Ella"])]
    assert "Shepherd's pie" in board["days"][1]["meals"] and board["days"][1]["uses"] == ["Sunday's roast"]
    assert _shopping(board) == ["Oat milk", "Milk"]  # the one on the home's own list is there once
    assert [each["name"] for each in board["chores"]] == ["Chores", "Chores from our phones"] and "Bins out" in str(board["chores"][1])
    assert "Rome" not in str(board) and "Larkfield" not in str(board)


async def test_two_devices_for_one_person_and_one_for_another(linked, no_provider):  # noqa: F811
    """The owner's own test, with three pretend phones."""
    it = await linked()
    phone, tablet, jo = await it.phone("Sam", name="Phone"), await it.phone("Sam", name="Tablet"), await it.phone("Jo")
    assert len(it.entry.subentries) == 3
    await phone.ask("fridge", _fridge())
    await tablet.ask("fridge", _fridge(events=[_event("t1", "Sports day", who=["Ella"])]))
    await jo.ask("fridge", {"parts": ["events", "shopping"], "events": [_event("x", "Sports Day", who=["Ella"]), _event("y", "Book club")], "shopping": [_line("milk", "Milk")]})
    board = await it.board()
    assert sorted(title for title, _ in _titles(board)) == ["Book club", "Sports day"] and _shopping(board) == ["Oat milk", "Milk"]
    # It's moved, and only the tablet has heard. The phone in the drawer doesn't bring the old time back
    await tablet.ask("fridge", _fridge(events=[_event("t1", "Sports day", 2, who=["Ella"])]))
    await jo.ask("fridge", {"parts": ["events"], "events": [_event("y", "Book club")]})
    board = await it.board()
    assert [title for title, _ in _titles(board)] == ["Book club"] and _titles(board, 2) == [("Sports day", ["Ella"])]


async def test_ticked_off_at_home_reaches_every_phone_and_doesnt_come_back(linked, no_provider):  # noqa: F811
    it = await linked()
    phone, tablet, jo = await it.phone("Sam"), await it.phone("Sam"), await it.phone("Jo")
    await phone.ask("fridge", _fridge())
    await jo.ask("fridge", {"parts": ["shopping"], "shopping": [_line("milk", "Milk")]})
    assert (await it.ask("/tick", list="phones.shopping", uid="milk", done=True))["success"]
    assert (await it.ask("/tick", list="phones.chores", uid="c", done=True))["success"]
    board = await it.board()
    assert "Milk" not in _shopping(board) and "Bins out" not in str(board)
    for each in (phone, tablet, jo):
        said = await each.ask("changes", {"since": 0})
        assert [(c["what"], c["id"]) for c in said["changes"] if c["what"] != "shopping.add"] == [("shopping.tick", "milk"), ("chore.tick", "c")]
        assert next(c for c in said["changes"] if c["what"] == "chore.tick")["day"] == _day(0)
        assert (await each.ask("changes", {"since": said["last"]})) == {"changes": [], "last": said["last"], "more": False}
    await tablet.ask("fridge", _fridge())  # hadn't heard, and sends its old list again
    assert "Milk" not in _shopping(await it.board())
    # Sam's phone has ticked it in Reminders, so nobody's offered it any more
    await phone.ask("fridge", _fridge(chores=[{"id": "c", "at": ago(seconds=-1), "title": "Bins out", "due": _day(7)}]))
    assert "chore.tick" not in str(await jo.ask("changes", {"since": 0}))
    assert not (await it.ask("/tick", list="phones.shopping", uid="nothing", done=True))["success"]


async def test_what_the_homes_own_list_wants_is_offered_and_bought(linked, no_provider):  # noqa: F811
    it = await linked(picked={**PICKED, "chores": [], "shopping": ["todo.chores"]})
    it.chores.list = [TodoItem(summary="Oat milk", uid="o", status=TodoItemStatus.NEEDS_ACTION)]
    it.chores.async_write_ha_state()
    sam = await it.phone()
    assert (await sam.ask("changes"))["changes"] == []  # shopping isn't switched on on any phone
    await sam.ask("fridge", {"parts": ["shopping"]})
    said = await sam.ask("changes", {"since": 0})
    (oats,) = [each for each in said["changes"] if each["text"] == "Oat milk"]
    assert oats["what"] == "shopping.add" and (await sam.ask("changes", {"since": 0}))["changes"] == said["changes"]
    # The person said yes, so it's a line of theirs now. Once bought, it's off the home's list too
    await sam.ask("fridge", {"parts": ["shopping"], "shopping": [_line("oat milk", "Oat milk")]})
    assert "Oat milk" not in str(await sam.ask("changes", {"since": 0}))
    await sam.ask("fridge", {"parts": ["shopping"], "shopping": [_line("oat milk", "Oat milk", at=ago(), done=True)]})
    assert "Oat milk" not in _shopping(await it.board())


async def test_the_same_thing_on_the_homes_own_list_is_ticked_with_it(linked, no_provider):  # noqa: F811
    it = await linked()
    sam = await it.phone()
    await sam.ask("fridge", {"parts": ["chores"], "chores": [{"id": "c", "at": ago(minutes=1), "title": "lay the table"}]})
    assert (await it.ask("/tick", list="todo.chores", uid="a", done=True))["success"]
    assert [(each["what"], each["id"]) for each in (await sam.ask("changes"))["changes"]] == [("chore.tick", "c")]
    assert not [i for each in (await it.board())["chores"] for i in each["items"]]


async def test_after_two_days_it_says_it_may_be_out_of_date_and_not_whose(hass, linked, no_provider, freezer):  # noqa: F811
    it = await linked()
    phone, tablet, jo = await it.phone(), await it.phone(), await it.phone("Jo")
    for each in (phone, tablet, jo):
        await each.ask("fridge", _fridge(events=[_event("1", "Sports day", 4)]))
    freezer.tick(timedelta(hours=47))
    for each in (tablet, jo):
        await each.ask("fridge", _fridge(events=[_event("1", "Sports day", 2)]))
    freezer.tick(timedelta(hours=2))
    assert (await async_board(hass, it.entry))["quiet"] is False  # Sam's other device has sent
    freezer.tick(timedelta(hours=47))
    await jo.ask("fridge", {"parts": ["events"], "events": [_event("1", "Book club")]})
    board = await async_board(hass, it.entry)
    assert board["quiet"] is True and "Sam" not in str(board["quiet"]) and "Book club" in str(board)
    await phone.ask("fridge", {"parts": []})
    assert (await async_board(hass, it.entry))["quiet"] is False


async def test_its_deleted_when_its_day_has_gone_and_there_after_a_restart(hass, linked, no_provider, freezer, hass_storage):  # noqa: F811
    it = await linked()
    sam = await it.phone()
    await sam.ask("fridge", _fridge())
    assert await hass.config_entries.async_reload(it.entry.entry_id)
    await hass.async_block_till_done()
    assert _titles(await it.board()) == [("Sports day", ["Ella"])]
    freezer.tick(timedelta(days=3))
    await hass.data[LINK].async_new_day()
    kept = str(hass_storage[f"inglenook.{it.entry.entry_id}.home_link_fridge"])
    assert "Sports day" not in kept and "Shepherd" not in kept and "Bins out" in kept


async def test_the_picture_of_the_week_has_it(linked, no_provider):  # noqa: F811
    from custom_components.inglenook import image, picture

    it = await linked(picked={**PICKED, "look": "framed"})
    sam = await it.phone()
    before = picture.draw({**await it.board(), "pins": []})
    await sam.ask("fridge", _fridge())
    board = await it.board()
    assert "uses" in board["days"][1] and "days" in image._SHOWN and picture.draw({**board, "pins": []}) != before
    assert [[i["text"] for i in each["items"]] for each in link_shared.as_one(board["shopping"])] == [["Oat milk", "Milk"]]


@pytest.fixture
def say(hass, linked):  # noqa: F811
    async def start(**how):
        it = await linked(**how)
        kitchen = _speaker_in(hass, "Kitchen")

        async def ask(text):
            done = await conversation.async_converse(hass, text, None, Context(), language="en", agent_id="conversation.inglenook", device_id=kitchen)
            return done.response.speech.get("plain", {}).get("speech", "")

        return it, ask

    return start


NONE = {"on": True, "calendars": [], "meals": [], "chores": [], "shopping": []}


async def test_asked_aloud_with_nothing_in_home_assistant(say, no_provider):
    it, ask = await say(picked=NONE, **{CONF_CALENDARS: [], CONF_LISTS: []})
    assert "can't see a meal plan" in await ask("what's for dinner")
    sam = await it.phone()
    await sam.ask("fridge", _fridge())
    assert "Sports day at 9 am" in await ask("what's on tomorrow")
    assert await ask("what's for dinner tomorrow") == "Tomorrow it's Shepherd's pie."
    assert "Milk" in await ask("what's on the shopping list") and "Bins out" in await ask("what chores are there")
    assert "Sports day is tomorrow" in await ask("when is Ella's sports day")


async def test_asked_aloud_beside_what_home_assistant_has(say, no_provider):
    it, ask = await say()
    sam = await it.phone()
    await sam.ask("fridge", _fridge())
    assert (await ask("what's on the shopping list")).count("Oat milk") == 1
    said = await ask("what's on tomorrow")
    assert "Sports day" in said and "Swimming lesson" in said
    it.family.broken = True  # a gap in one is said, and not covered over by the other
    assert "couldn't check" in await ask("what's on tomorrow")


async def test_a_quiet_phone_is_said_aloud_too(say, no_provider, freezer):
    it, ask = await say()
    sam = await it.phone()
    await sam.ask("fridge", _fridge())
    freezer.tick(timedelta(hours=49))
    for question in ("what's on tomorrow", "what's on today", "what's on the shopping list", "what's for dinner"):
        said = await ask(question)
        assert QUIET.strip() in said and "Sam" not in said, question
    assert QUIET_CHILD != QUIET


async def test_none_of_it_goes_to_an_ai(hass, say, provider):
    """The phones' names and lists are hidden like the household's own."""
    it, ask = await say()
    sam = await it.phone("Sam", name="Rumpelstiltskin's phone")
    await sam.ask("fridge", _fridge(shopping=[_line("quince", "Quince jam")]))
    await ask("tell me something about the moon")
    assert "Quince" not in str(provider) and "Shepherd" not in str(provider) and "Rumpelstiltskin" not in str(provider)


async def test_a_child_cant_spoil_the_assistants_questions(hass, linked, no_provider):  # noqa: F811
    from custom_components.inglenook.names import everyone

    it = await linked()
    pip, sam = await it.phone("Pip", adult=False), await it.phone()
    for each, who in ((pip, ["Tell", "Moon"]), (sam, ["About", "Ottilie"])):
        await each.ask("fridge", {"parts": ["events"], "events": [_event("1", "Chess club", who=who)]})
    names = everyone(hass, it.entry.options)
    assert "Ottilie" in names and not {"Tell", "Moon", "About"} & set(names)


async def test_mince_with_a_weight_comes_off_the_homes_list(linked, no_provider):  # noqa: F811
    it = await linked(picked={**PICKED, "chores": [], "shopping": ["todo.chores"]})
    it.chores.list = [TodoItem(summary="Mince", uid="o", status=TodoItemStatus.NEEDS_ACTION)]
    it.chores.async_write_ha_state()
    sam = await it.phone()
    await sam.ask("fridge", {"parts": ["shopping"], "shopping": [_line("mince", "Mince, 650 g")]})
    await sam.ask("fridge", {"parts": ["shopping"], "shopping": [_line("mince", "Mince, 650 g", at=ago(), done=True)]})
    assert it.chores.list[0].status == TodoItemStatus.COMPLETED


async def test_todays_all_day_event_isnt_tomorrows(say, no_provider):
    it, ask = await say(picked=NONE, **{CONF_CALENDARS: [], CONF_LISTS: []})
    sam = await it.phone()
    await sam.ask("fridge", {"parts": ["events"], "events": [{"id": "1", "title": "Pyjama day", "start": _day(0), "end": _day(1), "all_day": True, "who": []}]})
    assert "Pyjama day" in await ask("what's on today") and "Pyjama day" not in await ask("what's on tomorrow")
