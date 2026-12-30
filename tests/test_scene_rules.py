"""What a scene may change and still be run from a room or a phone."""
import pytest

from custom_components.inglenook.scene_rules import Seen, may_change

LAMP = Seen("light", "Corner lamp")


@pytest.mark.parametrize("thing", [
    LAMP, Seen("media_player", "Lounge TV", shows="tv"), Seen("media_player"), Seen("fan", "Bedroom fan"), Seen("climate", "Hall"), Seen("cover", "Study blind", shows="blind"),
    Seen("switch", "Christmas tree", shows="outlet"), Seen("switch", "Garage light"), Seen("switch", "Entry lamps"), Seen("light", "All", parts=(LAMP, LAMP)), Seen("group", "Downstairs", parts=(LAMP, Seen("switch", "Tree"))),
])
def test_whatever_it_needs_to(thing):
    assert may_change(thing)


@pytest.mark.parametrize("thing", [
    None, Seen("lock", "Front door"), Seen("alarm_control_panel"), Seen("siren"), Seen("valve"), Seen("camera"), Seen("script", "Tidy up"), Seen("scene", "Other", parts=(LAMP,)), Seen("automation"), Seen("water_heater"), Seen("input_boolean", "Guests"),
    *(Seen("cover", "Side", shows=shows) for shows in ("garage", "gate", "door", "shutter", "window", None)), Seen("cover", "Garage", shows="blind"), Seen("cover", "Study", shows="blind", made_as="garage"),
    *(Seen("switch", name) for name in ("Garage relay", "Side gate", "Front door", "Unlock", "Door strike", "Siren", "Oven", "Kettle", "Bedroom heater", "Barrier")),
    Seen("switch", "Drive", names=("side gate relay",)), Seen("switch", "Relay 1", by_a_way_in=True), Seen("light", "Garage", relay=True), Seen("climate", "Oven"),
    Seen("light", "All", parts=()), Seen("light", "All", parts=(LAMP, None)), Seen("group", "All", parts=(LAMP, Seen("lock"))), Seen("group", "All"),
])
def test_never_a_way_in_an_alarm_or_a_cooker(thing):
    assert not may_change(thing)
