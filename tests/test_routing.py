"""The room guard and the after-local decision, tested with fake recognise
results. Default-deny: only the allow-list gets through. Invented names only."""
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


# --- the allow-list predicate ---------------------------------------------

def test_lights_allowed():
    assert intent_allowed_for_room("HassTurnOn", "light", Config()) is True


def test_turn_on_without_a_domain_is_denied():
    # Can't confirm it's a light, so deny (safe).
    assert intent_allowed_for_room("HassTurnOn", None, Config()) is False


def test_lock_and_cover_and_camera_denied():
    assert intent_allowed_for_room("HassTurnOn", "lock", Config()) is False
    assert intent_allowed_for_room("HassTurnOn", "cover", Config()) is False
    assert intent_allowed_for_room("HassTurnOn", "camera", Config()) is False
    # A siren is a switch; switch is not on the allow-list, so denied.
    assert intent_allowed_for_room("HassTurnOn", "switch", Config()) is False


def test_timers_and_weather_allowed_without_a_domain():
    assert intent_allowed_for_room("HassStartTimer", None, Config()) is True
    assert intent_allowed_for_room("HassGetWeather", None, Config()) is True


def test_unknown_intent_is_denied():
    assert intent_allowed_for_room("HassSomethingNew", "light", Config()) is False


def test_climate_off_until_band_then_on():
    assert intent_allowed_for_room("HassClimateSetTemperature", "climate", Config()) is False
    cfg = Config(climate_band=(15.0, 25.0))
    assert intent_allowed_for_room("HassClimateSetTemperature", "climate", cfg) is True


# --- the guard records denials ---------------------------------------------

def test_guard_allows_a_light_and_records_nothing():
    g = RoomGuard(place=Place.ROOM)
    assert g(FakeResult("HassTurnOn", domain="light")) is True
    assert g.denied_recognised_intent is False


def test_guard_denies_a_lock_and_records_it():
    g = RoomGuard(place=Place.ROOM)
    assert g(FakeResult("HassTurnOn", domain="lock")) is False
    assert g.denied_recognised_intent is True


def test_guard_resolves_a_named_entitys_domain():
    g = RoomGuard(place=Place.ROOM, resolve_domain=lambda name: "lock")
    # "unlock the front door" resolves to a lock -> denied.
    assert g(FakeResult("HassTurnOff", entity_name="front door")) is False
    assert g.denied_recognised_intent is True

    g2 = RoomGuard(place=Place.ROOM, resolve_domain=lambda name: "light")
    assert g2(FakeResult("HassTurnOn", entity_name="kitchen lamp")) is True


# --- refuse vs escalate -----------------------------------------------------

def test_handled_when_local_matched():
    g = RoomGuard(place=Place.ROOM)
    assert decide_after_local(True, g) == "handled"


def test_refuse_when_a_recognised_intent_was_denied():
    g = RoomGuard(place=Place.ROOM)
    g(FakeResult("HassTurnOn", domain="lock"))  # denied
    assert decide_after_local(False, g) == "refuse"


def test_escalate_when_nothing_was_recognised():
    g = RoomGuard(place=Place.ROOM)
    # guard never called (hassil recognised nothing) -> general question
    assert decide_after_local(False, g) == "escalate"
