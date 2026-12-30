"""What a guest may see and do. The attacks come first. Everyone here is invented."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.inglenook import guest_rules as rules
from custom_components.inglenook.day import Event, says_the_house_is_empty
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
    for name in ("X-Forwarded-For", "forwarded", "Via", "CF-Connecting-IP", "X-Real-IP", "X-Forwarded-Port", "x-forwarded", "CF-Ray", "Tailscale-User-Login", "X-Original-Forwarded-For", "X-Client-IP", "CDN-Loop", "X_Forwarded_For"):
        assert rules.was_passed_on(["Host", name])
    assert not rules.was_passed_on(["Host", "User-Agent", "Origin", "Upgrade", "Viability", "Sec-WebSocket-Key"])


GOOD = [
    {"do": "light", "id": "light.lamp", "on": True}, {"do": "light", "id": "light.lamp", "on": True, "level": 40}, {"do": "light", "id": "light.lamp", "on": False},
    {"do": "music", "id": "media_player.kitchen", "press": "pause"}, {"do": "music", "id": "media_player.kitchen", "press": "volume", "level": 70},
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
        {"do": "music", "id": "media_player.a", "press": None}, {"do": "music", "id": "media_player.a", "press": "volume", "level": 71},
        {"do": "heat", "id": "climate.hall"}, {"do": "heat", "id": "climate.hall", "to": "21"}, {"do": "heat", "id": "climate.hall", "to": True},
        {"do": "heat", "id": "climate.hall", "to": float("nan")}, {"do": "heat", "id": "climate.hall", "to": float("inf")}, {"do": "heat", "id": "climate.hall", "to": 10**400},
    ],
)
def test_the_wrong_shape_is_refused(said):
    assert rules.asked(said, EVERY_PART) is None


def test_who_starts_with_what():
    usual = {"today", "meals", "bedtimes", "call", "allergies", "children", "food", "lights", "music"}
    assert rules.parts("babysitter", None) == rules.parts("grandparent", None) == usual
    assert rules.parts("friend", None) == {"wifi", "lights", "music"}
    assert rules.parts("plumber", None) == rules.parts("plumber", ["lights"]) == frozenset()


def test_a_tick_cannot_give_more_than_a_kind_of_guest_may_have():
    everything = [*EVERY_PART, "locks", "cameras", "who_is_home"]
    assert rules.parts("friend", everything) == {"wifi", "lights", "music", "heating"}
    assert rules.parts("babysitter", everything) == rules.parts("grandparent", everything) == EVERY_PART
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


SET = rules.Set(to=21, mode="heat", before=(18, 17))
TWICE = rules.Set(to=21, mode="heat", before=(18,), asked=(20,))  # and then 21, before it had said anything
SOON, LATER = timedelta(seconds=5), timedelta(minutes=30)


@pytest.mark.parametrize(
    "temperature, mode, preset, settled, found",
    [
        (21, "heat", None, LATER, "ours"), (20, "heat", None, LATER, "theirs"), (18, "heat", None, LATER, "theirs"),
        (21, "off", None, LATER, "theirs"), (21, "off", None, SOON, "theirs"), (21, "cool", None, None, "theirs"),
        (21, "auto", None, SOON, "ours"), (21, "auto", None, LATER, "theirs"), (21, "heat", "hold", SOON, "ours"), (21, "heat", "away", LATER, "theirs"),
        (21, "heat", None, None, "ours"), (16, "heat", None, None, "theirs"), (23, "heat", None, None, "theirs"),
        (18, "heat", None, None, "wait"), (18, "auto", "hold", None, "wait"), (17, "heat", None, None, "wait"),  # however long it takes to say
        (21.5, "heat", None, None, "theirs"), (20.5, "heat", None, None, "theirs"),  # it was only given what fits, so that's a hand
    ],
)
def test_somebody_else_changing_it_wins(temperature, mode, preset, settled, found):
    assert rules.whose(SET, temperature, mode, preset, 0.5, settled) == found


def test_one_that_does_not_say_its_step_may_round():
    assert rules.whose(SET, 21.4, "heat", None, None, None) == "ours" and rules.whose(SET, 21.4, "heat", None, None, SOON) == "theirs"
    assert rules.whose(SET, 22, "heat", None, None, None) == "theirs"


@pytest.mark.parametrize("settled", [None, SOON, LATER])
def test_an_earlier_press_can_be_heard_late(settled):
    assert rules.whose(TWICE, 20, "heat", None, 0.5, settled) == "wait"
    assert rules.whose(TWICE, 19, "heat", None, 0.5, settled) == "theirs"


@pytest.mark.parametrize(
    "title",
    [
        "House empty until 9", "Weekend in Paris", "Back Sunday", "Everyone at Nana's", "Everyone\u2019s out", "Skiing", "Secrets", "Birthday surprises", "Surprise party for Jo", "SUR\u200bPRISE party",
        "Secret surprise cake for Jo", "Private: solicitor", "Mum and Dad out till midnight", "Out for dinner at Nana's 6pm", "Theatre, home late", "Flight to Rome", "Nobody home", "No-one's home",
        "We're all away", "Week in Cornwall", "3 nights in York", "Back on Tuesday", "Don't tell Jo", "Ski week",
        "Nobody in", "Family out", "All out tonight", "No one's in till 5", "Whole family away",
    ],
)
def test_what_a_guest_is_not_shown(title):
    assert not rules.fit_for_a_guest(title)


@pytest.mark.parametrize(
    "title",
    [
        "Skiing lesson at the dry slope", "Back to school", "Weekend clean", "Swimming", "Fish pie", "Takeaway", "Bring library book back", "Bank holiday", "Trip to the dentist", "School trip", "Everyone reads", "Home time 3.15",
        "Week 3 spellings", "Emptying the bins", "Nobody's Perfect rehearsal", "Dad's birthday", "Empty the dishwasher", "Backstroke", "All out of milk", "Family photos", "Handing in homework",
    ],
)
def test_ordinary_things_are_not_hidden(title):
    """From a guest, or from the family themselves."""
    assert rules.fit_for_a_guest(title) and not says_the_house_is_empty(title)


def test_the_family_keep_what_only_a_guest_is_not_shown():
    for title in ("Skiing", "Back Sunday", "Everyone at Nana's", "Weekend in the garden", "Out for dinner at 6"):
        assert not says_the_house_is_empty(title)
    assert says_the_house_is_empty("House empty until 9") and says_the_house_is_empty("Nobody home till 6")


def test_only_the_title_time_and_who():
    event = Event("Swimming", datetime(2027, 1, 12, 17, tzinfo=timezone.utc), datetime(2027, 1, 12, 18, tzinfo=timezone.utc))
    day = rules.for_a_guest(week(NOW.date(), {"Ella": [event]}, [])[0])
    assert day == {"date": "2027-01-12", "events": [{"time": "17:00", "title": "Swimming", "who": ["Ella"]}]}


def test_what_the_owner_typed():
    assert rules.rows([{"name": " Jo ", "number": "07700 900123"}, {"name": " "}, "Jo", None], "name", "number") == [{"name": "Jo", "number": "07700 900123"}]
    assert rules.rows("Jo", "name") == rules.rows(None, "name") == []


@pytest.mark.parametrize(
    "number, dials",
    [
        ("999", "999"), (" 112 ", "112"), ("07700 900123", "07700900123"), ("(01632) 960 000", "01632960000"), ("01632-960-000", "01632960000"),
        ("+44 7700 900123", "+447700900123"), ("+44 (0)7700 900-123", "+447700900123"), ("(555) 123-4567", "5551234567"), ("+1 (555) 123-4567", "+15551234567"),
        # Each of these would dial something else
        ("999 or 112", ""), ("07700 900123 / 020 7946 0000", ""), ("07700 900123 (after 6)", ""), ("01632 960001 ext 12", ""), ("0044 (0)7700 900123", ""),
        ("07700 900123 020 7946 0000", ""), ("ask Jo", ""), ("", ""), ("9", ""), ("*#06#", ""), ("(0) 1632 960 000", ""), ("+44 (01632) 960 000", ""), ("(after 6) 07700 900123", ""), ("(555) 123-4567 (after 6)", ""), ('999"><script>', ""), ("999,,1", ""), ("+", ""), ("\u0669\u0669\u0669", ""),
    ],
)
def test_only_one_plain_number_can_be_dialled(number, dials):
    assert rules.to_dial(number) == dials


def test_a_proxy_on_this_machine_is_told_by_its_address():
    assert rules.is_this_machine("192.168.1.10", "192.168.1.10") and rules.is_this_machine("::ffff:192.168.1.10", "192.168.1.10")
    assert rules.is_this_machine("", "192.168.1.10") and rules.is_this_machine("192.168.1.50", "")  # it can't tell
    assert not rules.is_this_machine("192.168.1.50", "192.168.1.10")
    assert rules.is_this_machine("192.168.1.11", "192.168.1.10", {"192.168.1.11"})  # it has two


def test_only_by_an_address_that_was_given_out():
    here = "192.168.1.10"
    assert rules.is_the_right_name("192.168.1.10:8140", here, None) and rules.is_the_right_name("Guests.example.com:8140", here, "guests.example.com")
    for host in ("bad.example:8140", "", ":8140", "guests.example.com.bad.example", "192.168.1.11:8140"):
        assert not rules.is_the_right_name(host, here, "guests.example.com"), host


def test_nothing_that_talks_to_a_model_knows_about_guests():
    for file in ("brain", "shield", "follow_ups", "recipes", "conversation", "routing"):
        assert "guest_" not in (FOLDER / f"{file}.py").read_text() and "CONF_GUESTS" not in (FOLDER / f"{file}.py").read_text(), file


def test_only_what_somebody_typed_and_nobody_will_see_is_worth_saying():
    typed = {"allergies": "Peanuts", "children": [{"name": "Pip", "routine": "Bath"}], "food": [{"time": "10:00:00", "what": "Snack"}]}
    everybody = {kind: ["allergies", "children", "food"] for kind in ("babysitter", "grandparent")}
    assert rules.unseen({**typed, **everybody}) == []
    assert rules.unseen({**typed, **everybody, "grandparent": ["children"]}) == ["allergies", "food"]
    assert rules.unseen({"allergies": "  ", "children": [], "food": [{"what": ""}], "babysitter": [], "grandparent": []}) == []
    assert rules.unseen(typed) == []  # nobody has chosen yet, so they have what they start with
