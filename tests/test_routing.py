"""The room guard and the after-local decision, tested with fake recognise
results. The guard follows Home Assistant's convention: __call__ returns True
when the result should be DROPPED. Default-deny. Invented names only."""
import pytest

from custom_components.inglenook.place_rule import Config, Place
from custom_components.inglenook.routing import (
    RoomGuard,
    decide_after_local,
    intent_allowed_for_room,
)


class _Slot:
    def __init__(self, value):
        self.value = value


class _Intent:
    def __init__(self, name):
        self.name = name


class FakeResult:
    """Duck-types what the intent_filter receives: .intent.name and .entities."""

    def __init__(self, name, domain=None, entity_name=None):
        self.intent = _Intent(name)
        self.entities = {}
        if domain is not None:
            self.entities["domain"] = _Slot(domain)
        if entity_name is not None:
            self.entities["name"] = _Slot(entity_name)


# --- the allow-list predicate (True == allowed) ----------------------------

def test_lights_allowed():
    assert intent_allowed_for_room("HassTurnOn", {"light"}, Config()) is True


def test_turn_on_without_a_domain_is_denied():
    assert intent_allowed_for_room("HassTurnOn", set(), Config()) is False


def test_lock_and_cover_and_camera_and_siren_denied():
    assert intent_allowed_for_room("HassTurnOn", {"lock"}, Config()) is False
    assert intent_allowed_for_room("HassTurnOn", {"cover"}, Config()) is False
    assert intent_allowed_for_room("HassTurnOn", {"camera"}, Config()) is False
    assert intent_allowed_for_room("HassTurnOn", {"switch"}, Config()) is False


def test_timers_and_weather_allowed_without_a_domain():
    assert intent_allowed_for_room("HassStartTimer", set(), Config()) is True
    assert intent_allowed_for_room("HassGetWeather", set(), Config()) is True


def test_unknown_intent_is_denied():
    assert intent_allowed_for_room("HassSomethingNew", {"light"}, Config()) is False


def test_heating_not_handled_here_yet():
    # Climate by voice needs the clamp handler; until then it is not on the
    # allow-list, band or no band.
    assert intent_allowed_for_room("HassClimateSetTemperature", {"climate"}, Config()) is False
    band = Config(climate_band=(15.0, 25.0))
    assert intent_allowed_for_room("HassClimateSetTemperature", {"climate"}, band) is False


# --- the guard: __call__ returns True to DROP ------------------------------

def test_guard_keeps_a_light():
    g = RoomGuard(place=Place.ROOM)
    assert g(FakeResult("HassTurnOn", domain="light")) is False  # not dropped
    assert g.denied_recognised_intent is False


def test_guard_drops_a_lock_and_records_it():
    g = RoomGuard(place=Place.ROOM)
    assert g(FakeResult("HassTurnOn", domain="lock")) is True  # dropped
    assert g.denied_recognised_intent is True


def test_guard_resolves_a_named_entitys_domain():
    g = RoomGuard(place=Place.ROOM, resolve_domains=lambda name: {"lock"})
    assert g(FakeResult("HassTurnOff", entity_name="front door")) is True  # dropped
    assert g.denied_recognised_intent is True

    g2 = RoomGuard(place=Place.ROOM, resolve_domains=lambda name: {"light"})
    assert g2(FakeResult("HassTurnOn", entity_name="kitchen lamp")) is False  # kept


def test_guard_drops_a_name_shared_by_a_light_and_a_lock():
    # Home Assistant chooses between them after the guard, so both must be fine.
    g = RoomGuard(place=Place.ROOM, resolve_domains=lambda name: {"light", "lock"})
    assert g(FakeResult("HassTurnOff", entity_name="side")) is True  # dropped
    assert g.denied_recognised_intent is True


def test_guard_drops_a_name_nothing_answers_to():
    g = RoomGuard(place=Place.ROOM, resolve_domains=lambda name: set())
    assert g(FakeResult("HassTurnOn", entity_name="nothing")) is True  # dropped


def test_music_needs_no_named_player():
    g = RoomGuard(place=Place.ROOM)
    assert g(FakeResult("HassMediaPause")) is False  # kept


# --- refuse vs escalate -----------------------------------------------------

def test_handled_when_local_matched():
    assert decide_after_local(True, RoomGuard(place=Place.ROOM)) == "handled"


def test_refuse_when_a_recognised_intent_was_dropped():
    g = RoomGuard(place=Place.ROOM)
    g(FakeResult("HassTurnOn", domain="lock"))  # dropped
    assert decide_after_local(False, g) == "refuse"


def test_escalate_when_nothing_was_recognised():
    g = RoomGuard(place=Place.ROOM)  # never called
    assert decide_after_local(False, g) == "escalate"
