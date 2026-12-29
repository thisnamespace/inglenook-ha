"""What a guest may see and do. The attacks come first. Everyone here is invented."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.inglenook import guest_rules as rules
from custom_components.inglenook.day import Event
from custom_components.inglenook.planner import week

EVERY_PART = frozenset(each for kind in rules.KINDS for each in rules.MAY_HAVE[kind])
FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
NOW = datetime(2027, 1, 12, 18, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("address", ["192.168.1.20", "10.0.0.9", "172.20.0.4", "169.254.3.3", "fd00::5", "fe80::1%eth0", "::ffff:192.168.1.20"])
def test_a_phone_on_the_homes_network(address):
    assert rules.is_at_home(address)


@pytest.mark.parametrize(
    "address",
    [
        "203.0.113.9", "8.8.8.8", "2001:db8::1", "::ffff:203.0.113.9", "172.32.0.1", "11.0.0.1",
        "100.64.0.1", "100.101.102.103", "100.127.255.254", "::ffff:100.101.102.103", "fd7a:115c:a1e0::7",  # the family's private network
        "127.0.0.1", "::1", "::ffff:127.0.0.1",  # a tunnel on this machine
        "", None, "home", "192.168.1.20, 8.8.8.8", "0.0.0.0",
    ],
)
def test_nobody_else(address):
    assert not rules.is_at_home(address)


def test_anything_passed_on_is_turned_away():
    for name in ("X-Forwarded-For", "forwarded", "Via", "CF-Connecting-IP", "X-Real-IP"):
        assert rules.was_passed_on(["Host", name])
    assert not rules.was_passed_on(["Host", "User-Agent", "Origin", "Upgrade"])


GOOD = [
    {"do": "light", "id": "light.lamp", "on": True}, {"do": "light", "id": "light.lamp", "on": True, "level": 40}, {"do": "light", "id": "light.lamp", "on": False},
    {"do": "music", "id": "media_player.kitchen", "press": "pause"}, {"do": "music", "id": "media_player.kitchen", "press": "volume", "level": 0},
    {"do": "warmer", "id": "climate.hall"}, {"do": "heat", "id": "climate.hall", "to": 20.5}, {"do": "as_before", "id": "climate.hall"},
]


@pytest.mark.parametrize("said", GOOD)
def test_what_may_be_asked_for_and_only_with_its_part(said):
    found = rules.asked(said, EVERY_PART)
    assert found and found.entity_id == said["id"]
    assert rules.asked(said, EVERY_PART - {found.part}) is None


@pytest.mark.parametrize("domain", ["lock", "cover", "camera", "switch", "alarm_control_panel", "siren", "valve", "script", "scene", "fan", "input_boolean", "button", "automation"])
def test_never_another_kind_of_thing(domain):
    for said in GOOD:
        assert rules.asked({**said, "id": f"{domain}.front"}, EVERY_PART) is None


@pytest.mark.parametrize(
    "said",
    [
        {}, {"do": "unlock", "id": "lock.front"}, {"do": "inglenook/board"}, {"do": ["light"], "id": "light.lamp", "on": True},
        {"do": "light", "id": "light.lamp"}, {"do": "light", "id": "light.lamp", "on": 1}, {"do": "light", "id": "light.lamp", "on": "true"},
        {"do": "light", "id": "light.lamp", "on": True, "level": 0}, {"do": "light", "id": "light.lamp", "on": True, "level": 101},
        {"do": "light", "id": "light.lamp", "on": True, "level": True}, {"do": "light", "id": "light.lamp", "on": False, "level": 5},
        {"do": "light", "id": ["light.lamp", "lock.front"], "on": True}, {"do": "light", "id": "light.lamp,lock.front", "on": True},
        {"do": "light", "id": "all", "on": True}, {"do": "light", "id": "light.lamp\nlock.front", "on": True}, {"do": "light", "id": "light.lamp\n", "on": True},
        {"do": "music", "id": "media_player.a", "press": "turn_off"}, {"do": "music", "id": "media_player.a", "press": "volume"},
        {"do": "music", "id": "media_player.a", "press": "volume", "level": 1.5}, {"do": "music", "id": "media_player.a", "press": "play", "level": 5},
        {"do": "music", "id": "media_player.a", "press": None},
        {"do": "heat", "id": "climate.hall"}, {"do": "heat", "id": "climate.hall", "to": "21"}, {"do": "heat", "id": "climate.hall", "to": True},
        {"do": "heat", "id": "climate.hall", "to": float("nan")}, {"do": "heat", "id": "climate.hall", "to": float("inf")},
    ],
)
def test_the_wrong_shape_is_refused(said):
    assert rules.asked(said, EVERY_PART) is None


def test_who_starts_with_what():
    usual = {"today", "meals", "bedtimes", "call", "lights", "music"}
    assert rules.parts("babysitter", None) == rules.parts("grandparent", None) == usual
    assert rules.parts("friend", None) == {"wifi"}
    assert rules.parts("plumber", None) == rules.parts("plumber", ["lights"]) == frozenset()


def test_a_tick_cannot_give_more_than_a_kind_of_guest_may_have():
    everything = [*EVERY_PART, "locks", "cameras", "who_is_home"]
    assert rules.parts("friend", everything) == {"wifi", "lights", "music", "heating"}
    assert "allergies" not in rules.parts("grandparent", everything)
    assert rules.parts("babysitter", everything) == EVERY_PART
    assert rules.parts("babysitter", []) == frozenset()


@pytest.mark.parametrize(
    "until, now, day, end",
    [
        ("tonight", datetime(2027, 1, 12, 18), None, datetime(2027, 1, 13, 4)),
        ("tonight", datetime(2027, 1, 13, 1), None, datetime(2027, 1, 13, 4)),
        ("tonight", datetime(2027, 1, 13, 3, 30), None, datetime(2027, 1, 14, 4)),  # too short to be any use
        ("tomorrow", datetime(2027, 1, 12, 18), None, datetime(2027, 1, 14, 4)),
        ("week", datetime(2027, 1, 12, 18), None, datetime(2027, 1, 20, 4)),
        ("date", datetime(2027, 1, 12, 18), date(2027, 1, 12), datetime(2027, 1, 13, 4)),
        ("date", datetime(2027, 1, 12, 18), date(2027, 2, 12), datetime(2027, 2, 13, 4)),
        ("date", datetime(2027, 1, 12, 18), date(2027, 2, 13), None),
        ("date", datetime(2027, 1, 12, 18), date(2027, 1, 11), None),
        ("date", datetime(2027, 1, 12, 18), None, None),
        ("for ever", datetime(2027, 1, 12, 18), None, None),
    ],
)
def test_until_when(until, now, day, end):
    assert rules.ends(until, now, day) == end


def test_a_code_as_somebody_would_type_it():
    assert rules.tidy_code(" k7qm-4xpt ") == "K7QM4XPT"
    for wrong in ("K7QM4XP", "K7QM4XPTT", "K7QM4XP0", "", None, 12345678, ["K7QM4XPT"], "K" * 99):
        assert rules.tidy_code(wrong) == ""


def test_the_heating_stays_within_both_limits():
    assert rules.limits((15, 22), 5, 35) == (15, 22) and rules.limits((15, 30), 16, 25) == (16, 25)
    assert rules.limits(None, 5, 35) is None and rules.limits((15, 18), 20, 30) is None
    assert rules.limits((15, 22), None, "x") == (15, 22)
    assert rules.warmer(18, (15, 22), 0.5) == 20 and rules.warmer(21, (15, 22), 0.5) == 22
    assert rules.warmer(5, (15, 22), 0.5) == 15
    assert rules.on_a_step(20.3, (15, 22), 0.5) == 20.5 and rules.on_a_step(21.4, (15, 21.4), 0.5) == 21
    assert rules.on_a_step(15.1, (15.2, 22), 1) == 16


SET = rules.Set(to=21, was=18, mode="heat", settled=True)
FRESH = rules.Set(to=21, was=18, mode="heat", settled=False)
SOON, LATER = timedelta(seconds=5), timedelta(minutes=30)


@pytest.mark.parametrize(
    "set_, temperature, mode, ago, found",
    [
        (SET, 21, "heat", LATER, "ours"), (SET, 20, "heat", LATER, "theirs"), (SET, 18, "heat", LATER, "theirs"),
        (SET, 21, "off", LATER, "theirs"), (SET, 21, "off", SOON, "theirs"), (SET, 21, "cool", SOON, "theirs"),
        (SET, 21, "auto", SOON, "ours"), (SET, 21, "auto", LATER, "theirs"),
        (FRESH, 21, "heat", SOON, "ours"), (FRESH, 18, "heat", SOON, "wait"), (FRESH, 18, "heat", LATER, "theirs"),
        (FRESH, 21.4, "heat", SOON, "ours"), (FRESH, 16, "heat", SOON, "theirs"), (FRESH, 23, "heat", SOON, "theirs"),
    ],
)
def test_somebody_else_changing_it_wins(set_, temperature, mode, ago, found):
    assert rules.whose(set_, temperature, mode, 0.5, ago) == found


def test_nothing_that_says_the_house_will_be_empty_and_no_surprises():
    at = lambda hour: datetime(2027, 1, 12, hour, tzinfo=timezone.utc)  # noqa: E731
    events = [Event(title, at(17), at(18)) for title in ("Swimming", "Flight to Rome", "Holiday", "Surprise party for Jo", "Private: solicitor")]
    away = Event("Lake house", date(2027, 1, 12), date(2027, 1, 15))
    day = rules.for_a_guest(week(NOW.date(), {"Ella": [*events, away]}, [])[0])
    assert [each["title"] for each in day["events"]] == ["Swimming"]
    assert set(day) == {"date", "events"} and set(day["events"][0]) == {"time", "title", "who"}


def test_what_the_owner_typed():
    assert rules.rows([{"name": " Jo ", "number": "07700 900123"}, {"name": " "}, "Jo", None], "name", "number") == [{"name": "Jo", "number": "07700 900123"}]
    assert rules.rows("Jo", "name") == rules.rows(None, "name") == []
    assert rules.to_dial("+44 (0)7700 900-123") == "+447700900123"
    assert rules.to_dial("(01632) 960 000") == "01632960000" and rules.to_dial("ask Jo") == "" and rules.to_dial('999"><script>') == "999"


def test_nothing_that_talks_to_a_model_knows_about_guests():
    for file in ("brain", "shield", "follow_ups", "recipes", "conversation", "routing"):
        assert "guest_" not in (FOLDER / f"{file}.py").read_text() and "CONF_GUESTS" not in (FOLDER / f"{file}.py").read_text(), file
