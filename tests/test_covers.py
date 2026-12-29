"""Which blinds a room may move, and the words for it. The rule comes first: a garage door
is a "cover" to Home Assistant too. Invented names only."""
import pytest
from test_routing import FakeResult, _Slot

from custom_components.inglenook.controls import CONTROLS, DEFAULT_CONTROLS, scene_is_safe
from custom_components.inglenook.covers import MAY_MOVE, asked_to_change, may_move, reworded
from custom_components.inglenook.place_rule import Config, Place
from custom_components.inglenook.routing import RoomGuard, decide_after_local

NEVER = ("door", "garage", "gate", "window", "damper", "shutter", "", None, "something new")
WAYS = ("HassTurnOn", "HassTurnOff", "HassSetPosition", "HassToggle", "HassOpenCover", "HassCloseCover", "HassStopMoving")


def _result(intent, kind=None, **more):
    result = FakeResult(intent, **more)
    if kind is not None:
        result.entities["device_class"] = _Slot(kind, "device_class")
    result.entities["area"] = _Slot("Garage", "area")
    result.entities_list = list(result.entities.values())
    return result


def _guard(facts, ticked=tuple(CONTROLS), scenes=()):
    """`facts` are the covers there are, and what each says it is."""
    return RoomGuard(
        place=Place.ROOM, config=Config(controls=frozenset(ticked), scenes=frozenset(scenes)),
        resolve_targets=lambda name: set(facts),
        covers_meant=lambda result: {each for each in facts if each.startswith("cover.")},
        may_move=lambda each: may_move(facts.get(each)),
    )


# --- what may never move ----------------------------------------------------

@pytest.mark.parametrize("kind", NEVER)
def test_only_a_blind_that_says_it_is_one_may_move(kind):
    assert not may_move(kind)
    assert kind not in MAY_MOVE


@pytest.mark.parametrize("intent", WAYS)
@pytest.mark.parametrize("kind", NEVER)
def test_a_door_is_refused_by_kind_by_room_and_by_name(intent, kind):
    for result in (_result(intent, kind, domain="cover"), _result(intent, domain="cover"), _result(intent, entity_name="x"),
                   _result(intent, "blind", entity_name="x"), _result(intent, "blind", domain="cover", entity_name="x")):
        guard = _guard({"cover.x": kind})
        assert guard(result) is True
        assert decide_after_local(False, guard) == "refuse"


@pytest.mark.parametrize("intent", WAYS)
def test_one_door_among_the_blinds_stops_them_all(intent):
    """It may have been made to look like a blind, or share a blind's name."""
    guard = _guard({"cover.blind": "blind", "cover.x": "garage"})
    assert guard(_result(intent, "blind", domain="cover")) and guard(_result(intent, entity_name="blind"))


def test_a_guard_that_has_not_been_told_what_things_are_refuses():
    guard = RoomGuard(place=Place.ROOM, config=Config(controls=frozenset(CONTROLS)), resolve_targets=lambda name: {"cover.x"})
    assert guard(_result("HassTurnOn", "blind", domain="cover")) and guard(_result("HassTurnOn", entity_name="x"))


@pytest.mark.parametrize("made_as", ["door", "garage", "gate", "window", "damper", "something new"])
def test_a_door_that_somebody_has_shown_as_a_blind(made_as):
    assert not may_move("blind", made_as)


@pytest.mark.parametrize("name", ["Garage door", "Side gate", "Back door", "Garage"])
def test_a_blind_that_is_called_a_door(name):
    """Some add-ons call everything they work a blind."""
    assert not may_move("blind", names=[name]) and not may_move("blind", names=["Lounge", name])


@pytest.mark.parametrize("name", ["Garage blind", "Back door curtain", "Patio door blinds", "Doorway shade", "Kitchen window"])
def test_a_blind_on_a_door_is_a_blind(name):
    assert may_move("blind", names=[name])


def test_a_group_is_only_as_safe_as_everything_in_it():
    assert may_move("blind", parts=[True, True])
    assert not may_move("blind", parts=[True, False]) and not may_move("blind", parts=[])


def test_a_shutter_moves_only_once_the_owner_says_it_is_a_blind():
    assert not may_move("shutter") and not may_move("shutter", "shutter")
    assert may_move("blind", "shutter")


@pytest.mark.parametrize("members", [["cover.blind"], ["light.a", "cover.garage"], ["fan.a"], ["script.open_up"], ["light.a", "script.open_up"]])
def test_a_scene_is_no_way_round_it(members):
    assert not scene_is_safe(members)


def test_a_script_or_scene_with_a_blinds_name():
    for other in ("script.x", "scene.x", "valve.x", "lock.x", "switch.x"):
        assert _guard({"cover.blind": "blind", other: None})(_result("HassTurnOn", entity_name="x"))


# --- what may ---------------------------------------------------------------

@pytest.mark.parametrize("intent", ["HassTurnOn", "HassTurnOff", "HassSetPosition"])
@pytest.mark.parametrize("kind", sorted(MAY_MOVE))
def test_a_blind_moves_once_the_box_is_ticked(intent, kind):
    asked = (_result(intent, kind, domain="cover"), _result(intent, entity_name="x"))
    assert all(_guard({"cover.x": kind}, ["blinds"])(each) is False for each in asked)
    others = [name for name in CONTROLS if name != "blinds"]
    assert all(_guard({"cover.x": kind}, others)(each) is True for each in asked)


def test_a_fan_does_too():
    for each in (_result("HassTurnOn", domain="fan"), _result("HassTurnOff", entity_name="x"), _result("HassFanSetSpeed")):
        assert _guard({"fan.x": None}, ["fans"])(each) is False
        assert _guard({"fan.x": None}, [name for name in CONTROLS if name != "fans"])(each) is True


def test_both_start_switched_off():
    assert not {"blinds", "fans"} & DEFAULT_CONTROLS


def test_no_blinds_in_the_room_is_not_the_same_as_not_allowed():
    guard = _guard({})
    assert guard(_result("HassTurnOn", "blind", domain="cover")) and guard.nothing_there
    guard = _guard({"cover.x": "garage"})
    assert guard(_result("HassTurnOn", "garage", domain="cover")) and not guard.nothing_there


# --- the words --------------------------------------------------------------

@pytest.mark.parametrize("said, meant", [
    ("blinds halfway", "set the blinds to 50 percent"),
    ("open the blinds halfway", "set the blinds to 50 percent"),
    ("close the bedroom curtains half way", "set the bedroom curtains to 50 percent"),
    ("half open the kitchen blind", "set the kitchen blind to 50 percent"),
    ("put the blinds in the study half way down please", "set the blinds in the study to 50 percent"),
    ("open the blinds a quarter", "set the blinds to 25 percent"),
    ("close the blinds a quarter", "set the blinds to 75 percent"),
    ("blinds to 40 percent", "set the blinds to 40 percent"),
    ("bedroom blinds 30%", "set the bedroom blinds to 30 percent"),
    ("put the blinds down", "close the blinds"),
    ("pull up the blinds", "open the blinds"),
    ("pull the blinds up", "open the blinds"),
    ("blinds up", "open the blinds"),
    ("curtains closed", "close the curtains"),
    ("draw the curtains", "close the curtains"),
    ("draw the curtains back", "open the curtains"),
    ("open all the blinds", "open the blinds"),
    ("put the awning out", "open the awning"),
    ("fan on full", "set fan speed to 100 percent"),
    ("turn the fan to 40%", "set fan speed to 40 percent"),
    ("put the bedroom fan on low", "set the bedroom fan to 33 percent"),
])
def test_everyday_ways_to_say_it(said, meant):
    assert reworded(said) == meant


@pytest.mark.parametrize("said", [
    "open the garage door halfway", "garage door up", "put the gate up", "open the garage halfway", "shutters halfway", "open the window halfway",
    "open the blinds", "how do I put up blinds", "what are the best blinds", "blinds", "turn on the lamp", "is the fan on", "I'm a big fan", "",
])
def test_words_that_are_left_alone(said):
    assert reworded(said) is None and asked_to_change(said) is None


@pytest.mark.parametrize("said, do, about", [
    ("stop the blinds", "stop", "open the blinds"),
    ("stop the bedroom curtains", "stop", "open the bedroom curtains"),
    ("fan faster", "faster", "turn on the fan"),
    ("make the fan go faster", "faster", "turn on the fan"),
    ("turn up the study fan", "faster", "turn on the study fan"),
    ("turn the fan down a bit", "slower", "turn on the fan"),
    ("slow the fan down", "slower", "turn on the fan"),
])
def test_what_home_assistant_has_no_sentence_for(said, do, about):
    assert asked_to_change(said) == (do, about)


@pytest.mark.parametrize("said", ["stop the garage door", "stop the gate", "stop", "stop the music", "turn the garage door up", "faster"])
def test_nor_is_a_door_stopped(said):
    assert asked_to_change(said) is None
