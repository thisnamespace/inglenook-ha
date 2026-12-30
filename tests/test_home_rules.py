"""What a linked phone may work at home, and how. The attacks come first. Everyone and
everything here is invented."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from custom_components.inglenook import home_acts as acts, home_automations as rules
from custom_components.inglenook.home_link import ALARM, BLIND, GARAGE, HEATING, LIGHT, LOCK, MUSIC, SCENE
from custom_components.inglenook.home_passes import LIFE, MOST_ASKED, Passes
from custom_components.inglenook.home_things import NEEDS_PASS, Seen, kind_of, names_apart

HEATS = {"heats": True}


def lamp(name="Lamp", **more):
    return Seen("light", name=name, **more)


# --- what a thing is --------------------------------------------------------

@pytest.mark.parametrize("domain", [
    "switch", "valve", "camera", "siren", "script", "automation", "button", "input_boolean", "input_button", "group", "water_heater", "remote", "vacuum",
    "humidifier", "fan", "number", "select", "homeassistant", "person", "conversation", "", "something_new",
])
@pytest.mark.parametrize("name", ["Lamp", "Front door", "Garage door"])
def test_nothing_else_is_ever_listed_whatever_it_is_called(domain, name):
    assert kind_of(Seen(domain, name=name, shows="garage", **HEATS)) is None


@pytest.mark.parametrize("shows", [None, "", "window", "damper", "shutter", "something new"])
def test_a_cover_that_is_no_blind_and_no_door_is_left_out(shows):
    assert kind_of(Seen("cover", name="Cover", shows=shows)) is None


@pytest.mark.parametrize("shows, kind", [("garage", GARAGE), ("gate", GARAGE), ("door", GARAGE), ("blind", BLIND), ("curtain", BLIND), ("shade", BLIND), ("awning", BLIND)])
def test_a_cover_is_what_it_says_it_is(shows, kind):
    assert kind_of(Seen("cover", name="Cover", shows=shows)) == kind


def test_a_door_that_somebody_has_shown_as_a_blind_is_neither():
    assert kind_of(Seen("cover", name="Cover", shows="blind", made_as="garage")) is None
    assert kind_of(Seen("cover", name="Garage door", shows="blind")) is None


def test_a_relay_shown_as_a_light_that_is_called_a_gate():
    assert kind_of(lamp("Side gate", relay=True)) is None and kind_of(lamp("Garage", relay=True)) is None
    assert kind_of(lamp("Garage light", relay=True)) == LIGHT and kind_of(lamp("Garage")) == LIGHT


@pytest.mark.parametrize("name", ["Oven", "Hob", "The cooker", "Fridge freezer"])
def test_an_oven_is_not_heating(name):
    assert kind_of(Seen("climate", name=name, **HEATS)) is None


def test_heating_has_to_heat():
    assert kind_of(Seen("climate", name="Hall")) is None and kind_of(Seen("climate", name="Hall", **HEATS)) == HEATING


@pytest.mark.parametrize("shows, kind", [(None, MUSIC), ("speaker", MUSIC), ("receiver", MUSIC), ("tv", None), ("doorbell", None), ("projector", None)])
def test_a_speaker_is_music_and_a_tv_is_not(shows, kind):
    assert kind_of(Seen("media_player", name="Player", shows=shows)) == kind


LOCKED = Seen("lock", name="Front door")
GARAGE_DOOR = Seen("cover", name="Garage", shows="garage")
BLINDS = Seen("cover", name="Blind", shows="blind")


@pytest.mark.parametrize("wrong", [LOCKED, GARAGE_DOOR, Seen("switch"), Seen("cover"), None, Seen("alarm_control_panel"), Seen("light", parts=(LOCKED,)), Seen("light", parts=())])
@pytest.mark.parametrize("domain, shows, right", [("light", None, lamp()), ("cover", "blind", BLINDS), ("media_player", "speaker", Seen("media_player")), ("scene", None, lamp())])
def test_one_wrong_thing_in_a_group_or_a_scene_and_it_is_left_out(wrong, domain, shows, right):
    assert kind_of(Seen(domain, name="All", shows=shows, parts=(right, wrong))) is None
    assert kind_of(Seen(domain, name="All", shows=shows, parts=(right,))) is not None


@pytest.mark.parametrize("domain, shows", [("lock", None), ("alarm_control_panel", None), ("cover", "garage")])
def test_a_group_of_locks_has_only_locks_in_it(domain, shows):
    same = Seen(domain, name="One", shows=shows)
    assert kind_of(Seen(domain, name="All", shows=shows, parts=(same, same))) in NEEDS_PASS
    assert kind_of(Seen(domain, name="All", shows=shows, parts=(same, lamp()))) is None


def test_a_scene_has_to_say_what_it_changes():
    assert kind_of(Seen("scene", name="Film night")) is None and kind_of(Seen("scene", name="Film night", parts=())) is None
    speaker = Seen("media_player", shows="speaker")
    assert kind_of(Seen("scene", name="Film night", parts=(lamp(), speaker, BLINDS))) == SCENE
    for other in (Seen("climate", **HEATS), Seen("media_player", shows="tv"), Seen("switch", name="Tree"), Seen("fan")):
        assert kind_of(Seen("scene", name="Film night", parts=(lamp(), other))) == SCENE  # though a phone isn't shown a plug or a TV by itself
    for other in (Seen("scene", parts=(lamp(),)), Seen("script"), Seen("lock"), Seen("switch", name="Gate")):
        assert kind_of(Seen("scene", name="Film night", parts=(lamp(), other))) is None


def test_two_things_in_one_room_have_different_names():
    """Whichever a phone may use, or "Side door" could be another door tomorrow."""
    apart = names_apart([("lock.a_porch", "hall", "Side door"), ("lock.b_yard", "hall", "side door"), ("lock.c", "den", "Side door")])
    assert apart == {"lock.a_porch": "Side door (a porch)", "lock.b_yard": "side door (b yard)", "lock.c": "Side door"}
    long = names_apart([("light.a", None, "x" * 90), ("light.b", None, "x" * 90)])
    assert len(set(long.values())) == 2 and max(map(len, long.values())) <= 60


# --- what may be asked of it ------------------------------------------------

@pytest.mark.parametrize("act, to", [
    ("brightness", "0"), ("brightness", "101"), ("brightness", "50.5"), ("brightness", "-5"), ("brightness", "+5"), ("brightness", " 5"), ("brightness", "5\n"),
    ("brightness", "٥"), ("brightness", "1e1"), ("brightness", "0x10"), ("brightness", ""), ("brightness", None), ("brightness", 50), ("brightness", True), ("brightness", "007"),
    ("volume", "101"), ("position", "{{ 5 }}"), ("position", ["5"]), ("colour", "red"), ("colour", "#fff"), ("colour", "#ffcc0g"), ("colour", "#ffcc000"), ("colour", "ffcc00"),
    ("temperature", "nan"), ("temperature", "inf"), ("temperature", "20,5"), ("temperature", "-5"), ("temperature", "1e2"), ("temperature", "999"), ("temperature", "20.555"), ("temperature", None),
    ("on", "off"), ("open", "100"), ("start", ""), ("next", 1),
])
def test_odd_numbers_and_text_are_nothing(act, to):
    with pytest.raises(ValueError):
        acts.meant(act, to)


@pytest.mark.parametrize("act, to, means", [
    ("brightness", "1", 1), ("brightness", "100", 100), ("volume", "0", 0), ("position", "55", 55), ("temperature", "20.5", 20.5), ("temperature", "20", 20.0),
    ("colour", "#FFcc00", (255, 204, 0)), ("on", None, None), ("stop", None, None),
])
def test_what_can_be_asked(act, to, means):
    assert acts.meant(act, to) == means


@pytest.mark.parametrize("band, lowest, highest, step, within", [
    ((16, 21), 5, 30, 0.5, (16, 21)), ((2, 50), None, None, None, (5, 35)), (None, 7, 28, 0.5, (7, 28)), (None, None, None, 1, (5, 35)),
    ((16.2, 20.9), 5, 30, 0.5, (16.5, 20.5)), ((30, 34), 5, 25, 0.5, None), (None, "hot", float("nan"), 0, (5, 35)),
])
def test_heating_has_limits(band, lowest, highest, step, within):
    assert acts.limits(band, lowest, highest, step) == within


def test_heating_is_held_to_them():
    assert [acts.held(to, (16, 21), 0.5) for to in (35, 5, 20.2, 21)] == [21, 16, 20, 21]


@pytest.mark.parametrize("kind", [LOCK, GARAGE, ALARM])
def test_a_plain_change_is_never_to_a_door(kind):
    for act in acts.ACTS[kind]:
        assert not acts.is_plain(kind, act)
    assert acts.is_plain(LIGHT, "on") and not acts.is_plain(LIGHT, "unlock") and not acts.is_plain("something", "on")


@pytest.mark.parametrize("kind, act, to, before, after, done", [
    (LIGHT, "on", None, "off", {"state": "on"}, True), (LIGHT, "off", None, "on", {"state": "on"}, False), (LIGHT, "on", None, "on", {"state": "unavailable"}, False),
    (LIGHT, "brightness", 60, "on", {"state": "on", "brightness": 153}, True), (LIGHT, "brightness", 60, "on", {"state": "on", "brightness": 40}, False),
    (LIGHT, "brightness", 60, "on", {"state": "on"}, False), (LIGHT, "colour", (255, 0, 0), "on", {"state": "on", "rgb_color": (250, 8, 3)}, True),
    (LIGHT, "colour", (255, 0, 0), "on", {"state": "on", "rgb_color": (0, 0, 255)}, False),
    (HEATING, "temperature", 20.5, "heat", {"state": "heat", "temperature": 20.5}, True), (HEATING, "temperature", 20.5, "heat", {"state": "heat", "temperature": 18}, False),
    (MUSIC, "play", None, "paused", {"state": "playing"}, True), (MUSIC, "pause", None, "playing", {"state": "playing"}, False), (MUSIC, "pause", None, "playing", {"state": "paused"}, True),
    (MUSIC, "volume", 30, "playing", {"state": "playing", "volume_level": 0.3}, True), (MUSIC, "volume", 30, "playing", {"state": "playing", "volume_level": 0.9}, False),
    (BLIND, "open", None, "closed", {"state": "opening"}, True), (BLIND, "open", None, "closed", {"state": "closed"}, False), (BLIND, "close", None, "open", {"state": "opening"}, False),
    (BLIND, "position", 50, "closed", {"state": "open", "current_position": 51}, True), (BLIND, "position", 50, "closed", {"state": "closed", "current_position": 0}, False),
    (LOCK, "unlock", None, "locked", {"state": "unlocking"}, False), (LOCK, "unlock", None, "locked", {"state": "unlocked"}, True), (LOCK, "unlock", None, "locked", {"state": "open"}, True),
    (LOCK, "lock", None, "unlocked", {"state": "locking"}, False), (LOCK, "lock", None, "unlocked", {"state": "jammed"}, False), (LOCK, "lock", None, "unlocked", {"state": "locked"}, True),
    (GARAGE, "close", None, "open", {"state": "closing"}, False), (GARAGE, "close", None, "open", {"state": "closed"}, True), (GARAGE, "open", None, "closed", {"state": "opening"}, True),
    (ALARM, "arm_away", None, "disarmed", {"state": "arming"}, False), (ALARM, "arm_away", None, "disarmed", {"state": "armed_away"}, True),
    (ALARM, "arm_home", None, "disarmed", {"state": "armed_away"}, False), (ALARM, "disarm", None, "armed_away", {"state": "disarmed"}, True), (ALARM, "disarm", None, "armed_away", {"state": "triggered"}, False),
])
def test_done_means_that_it_changed(kind, act, to, before, after, done):
    after = dict(after)
    assert acts.is_so(kind, act, to, after.pop("state"), after) is done


# --- a pass for a door ------------------------------------------------------

class At:
    now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def passes():
    clock = At()
    made = Passes(clock)
    made.clock = clock
    return made


def test_a_pass_works_once(passes):
    given = passes.make("phone", "lock.front", "unlock", LOCK)
    assert len(given) == 43  # 32 bytes
    assert passes.use("phone", "lock.front", "unlock", LOCK, given)
    assert not passes.use("phone", "lock.front", "unlock", LOCK, given)


@pytest.mark.parametrize("phone, thing, act, kind", [
    ("other", "lock.front", "unlock", LOCK), ("phone", "lock.back", "unlock", LOCK), ("phone", "lock.front", "lock", LOCK), ("phone", "lock.front", "unlock", GARAGE),
])
def test_for_that_phone_that_door_and_that_act(passes, phone, thing, act, kind):
    given = passes.make("phone", "lock.front", "unlock", LOCK)
    assert not passes.use(phone, thing, act, kind, given)
    assert passes.use("phone", "lock.front", "unlock", LOCK, given) is (phone == "other")  # tried once is used up, by the phone it was for


@pytest.mark.parametrize("given", ["", "x", None, 5, ["a"], b"x", "é" * 43, "A" * 43, "A" * 5000])
def test_a_wrong_pass_uses_up_the_right_one(passes, given):
    right = passes.make("phone", "lock.front", "unlock", LOCK)
    assert not passes.use("phone", "lock.front", "unlock", LOCK, given)
    assert not passes.use("phone", "lock.front", "unlock", LOCK, right)


def test_it_does_not_last(passes):
    given = passes.make("phone", "lock.front", "unlock", LOCK)
    passes.clock.now += LIFE
    assert not passes.use("phone", "lock.front", "unlock", LOCK, given)
    given = passes.make("phone", "lock.front", "unlock", LOCK)
    passes.clock.now += LIFE - 0.1
    assert passes.use("phone", "lock.front", "unlock", LOCK, given)


def test_a_new_one_replaces_the_last(passes):
    old, new = (passes.make("phone", "lock.front", "unlock", LOCK) for _ in range(2))
    assert old != new and passes.use("phone", "lock.front", "unlock", LOCK, new)
    old, new = (passes.make("phone", "lock.front", "unlock", LOCK) for _ in range(2))
    assert not passes.use("phone", "lock.front", "unlock", LOCK, old)


def test_only_so_many_can_be_asked_for(passes):
    assert all(passes.make("phone", "lock.front", "unlock", LOCK) for _ in range(MOST_ASKED))
    assert passes.make("phone", "lock.front", "unlock", LOCK) is None and passes.make("other", "lock.front", "unlock", LOCK)
    passes.clock.now += 60
    assert passes.make("phone", "lock.front", "unlock", LOCK)


def test_a_phone_that_goes_takes_its_pass(passes):
    given = passes.make("phone", "lock.front", "unlock", LOCK)
    passes.drop("phone")
    assert not passes.use("phone", "lock.front", "unlock", LOCK, given)


# --- what an automation may say ---------------------------------------------

ID = "6f1d2c3b-0a9e-4d5c-8b7a-112233445566"
SUNSET = {"id": ID, "when": {"type": "sun", "event": "sunset", "offset": -30, "days": ["mon", "fri"]}, "do": [{"thing": "light.lounge", "act": "on"}], "paused": False}


def _with(**more):
    return {**SUNSET, **more}


def test_one_is_kept_just_as_it_was_sent():
    assert rules.checked(SUNSET) == SUNSET
    for when in ({"type": "time", "at": "07:00", "days": []}, {"type": "home", "event": "last_out", "days": []}):
        assert rules.checked(_with(when=when))["when"] == when
    assert rules.checked({key: value for key, value in SUNSET.items() if key != "paused"}) == SUNSET


@pytest.mark.parametrize("wrong", [
    None, [], "x", {}, _with(extra=1), _with(condition="{{ true }}"), _with(id="x"), _with(id=ID.upper()), _with(id=None), _with(paused="no"), _with(paused=1), _with(do=[]), _with(do={}),
    _with(do=[{"thing": "light.lounge", "act": "on"}] * 11), _with(do=[{"thing": "light.lounge", "act": "on", "data": {}}]), _with(do=[{"thing": "light.lounge"}]), _with(do=["light.lounge"]),
    _with(do=[{"thing": "light.lounge", "act": "on", "to": "5"}]), _with(do=[{"thing": "light.lounge", "act": "brightness"}]), _with(do=[{"thing": "light.lounge", "act": "brightness", "to": "{{ 5 }}"}]),
    _with(do=[{"thing": ["light.a"], "act": "on"}]), _with(do=[{"thing": "light." + "x" * 80, "act": "on"}]), _with(do=[{"thing": "all", "act": "on"}]), _with(do=[{"thing": "light.a, lock.b", "act": "on"}]),
    _with(do=[{"thing": "light.lounge", "act": "unlock"}]), _with(do=[{"thing": "light.lounge", "act": "turn_on"}]),
    _with(when=None), _with(when={}), _with(when={"type": "template", "value": "{{ x }}"}), _with(when={"type": "time", "at": "7:00", "days": []}), _with(when={"type": "time", "at": "24:00", "days": []}),
    _with(when={"type": "time", "at": "07:60", "days": []}), _with(when={"type": "time", "at": "07:00\n", "days": []}), _with(when={"type": "time", "at": "07:00"}), _with(when={"type": "time", "at": "{{ x }}", "days": []}),
    _with(when={"type": "time", "at": "07:00", "days": ["monday"]}), _with(when={"type": "time", "at": "07:00", "days": ["mon", "mon"]}), _with(when={"type": "time", "at": "07:00", "days": "mon"}),
    _with(when={"type": "time", "at": "07:00", "days": [["mon"]]}), _with(when={"type": "time", "at": "07:00", "days": [], "offset": 5}),
    _with(when={"type": "sun", "event": "noon", "offset": 0, "days": []}), _with(when={"type": "sun", "event": "sunset", "offset": 121, "days": []}), _with(when={"type": "sun", "event": "sunset", "offset": 1.5, "days": []}),
    _with(when={"type": "sun", "event": "sunset", "offset": True, "days": []}), _with(when={"type": "sun", "event": "sunset", "offset": "0", "days": []}), _with(when={"type": "sun", "event": ["sunset"], "offset": 0, "days": []}),
    _with(when={"type": "home", "event": "last_out", "days": ["mon"]}), _with(when={"type": "home", "event": "anyone", "days": []}), _with(when={"type": ["time"], "at": "07:00", "days": []}),
])
def test_anything_else_is_refused(wrong):
    assert rules.checked(wrong) is None


def test_changing_what_was_sent_afterwards_changes_nothing_that_was_kept():
    sent = {**SUNSET, "do": [{"thing": "light.lounge", "act": "on"}]}
    kept = rules.checked(sent)
    sent["do"][0]["thing"] = "lock.front"
    sent["when"]["days"].append("sun")
    assert kept["do"][0]["thing"] == "light.lounge" and kept["when"]["days"] == ["mon", "fri"]
    SUNSET["when"]["days"].remove("sun")


# --- when -------------------------------------------------------------------

LONDON = ZoneInfo("Europe/London")


def _at(*when, zone=LONDON, fold=0):
    return datetime(*when, tzinfo=zone, fold=fold).astimezone(timezone.utc)


def _next(at, now, *days):
    return rules.next_time({"type": "time", "at": at, "days": list(days)}, now, LONDON, lambda *_: None)


def test_the_next_time_by_the_homes_clock():
    assert _next("07:00", _at(2026, 12, 30, 6, 0)) == _at(2026, 12, 30, 7, 0)
    assert _next("07:00", _at(2026, 12, 30, 7, 0)) == _at(2026, 12, 31, 7, 0)  # not twice in one minute
    assert _next("07:00", _at(2026, 12, 30, 8, 0), "wed") == _at(2027, 1, 6, 7, 0)
    assert _next("07:00", _at(2026, 7, 1, 1, 0)) == datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)


def test_the_hour_that_is_skipped_in_spring():
    """The clocks go from 1 to 2, so half past one doesn't come. It runs once, an hour on."""
    ran = _next("01:30", _at(2027, 3, 28, 0, 0))
    assert ran == datetime(2027, 3, 28, 1, 30, tzinfo=timezone.utc) and ran.astimezone(LONDON).hour == 2
    assert _next("01:30", ran) == _at(2027, 3, 29, 1, 30)


def test_the_hour_that_comes_twice_in_autumn():
    first = _next("01:30", _at(2027, 10, 31, 0, 0))
    assert first == datetime(2027, 10, 31, 0, 30, tzinfo=timezone.utc)
    assert _next("01:30", first) == _at(2027, 11, 1, 1, 30)
    # And started up again between the two, it doesn't run for the second
    assert _next("01:30", first + timedelta(minutes=20)) == _at(2027, 11, 1, 1, 30)


def test_by_the_sun():
    def sunset(event, day):
        assert event == "sunset"
        return datetime(day.year, day.month, day.day, 16, 0, tzinfo=timezone.utc)

    when = {"type": "sun", "event": "sunset", "offset": -30, "days": ["fri"]}
    assert rules.next_time(when, _at(2026, 12, 30, 8, 0), LONDON, sunset) == datetime(2027, 1, 1, 15, 30, tzinfo=timezone.utc)
    assert rules.next_time(when, _at(2026, 12, 30, 8, 0), LONDON, lambda *_: None) is None  # where it doesn't set
    assert rules.next_time({"type": "home", "event": "first_in", "days": []}, _at(2026, 12, 30, 8, 0), LONDON, sunset) is None


def test_late_is_missed():
    due = _at(2026, 12, 30, 7, 0)
    assert rules.in_time(due, due + timedelta(seconds=5)) and not rules.in_time(due, due + timedelta(hours=1)) and not rules.in_time(due, due - timedelta(minutes=5))


# --- who's in ---------------------------------------------------------------

IN, OUT, UNSURE = rules.IN, rules.OUT, rules.UNSURE


@pytest.mark.parametrize("state, heard, tracked, where", [
    ("home", 0, True, IN), ("not_home", 0, True, OUT), ("School", 0, True, OUT), ("unknown", 0, True, UNSURE), ("unavailable", 0, True, UNSURE), (None, 0, True, UNSURE),
    ("not_home", 30, True, UNSURE), ("not_home", 0, False, UNSURE), ("home", 0, False, UNSURE),
])
def test_somebody_not_heard_from_is_not_out(state, heard, tracked, where):
    assert rules.where(state, timedelta(hours=heard), tracked) == where


@pytest.mark.parametrize("before, now, last, event", [
    (OUT, [IN, OUT], OUT, "first_in"), (IN, [OUT, OUT], IN, "last_out"), (IN, [OUT, UNSURE], IN, None), (IN, [OUT, IN], IN, None), (None, [OUT, OUT], None, None), (None, [IN], None, None),
    (OUT, [UNSURE, OUT], OUT, None), (IN, [], IN, None),
])
def test_first_in_and_last_out(before, now, last, event):
    assert rules.turned(last, now)[1] == event


def test_not_known_for_a_while_changes_nothing():
    last, event = rules.turned(IN, [OUT, UNSURE])
    assert (last, event) == (IN, None) and rules.turned(last, [OUT, OUT]) == (OUT, "last_out")
    assert rules.turned(OUT, [UNSURE, OUT]) == (OUT, None)


def test_every_act_in_the_contract_has_one_way_to_be_done():
    from pathlib import Path

    source = (Path(__file__).parents[1] / "custom_components/inglenook/home_control.py").read_text()
    names = {"light": "LIGHT", "music": "MUSIC", "heating": "HEATING", "blind": "BLIND", "scene": "SCENE", "lock": "LOCK", "garage": "GARAGE", "alarm": "ALARM"}
    table = source[source.index("_SERVICES = {"):source.index("_FEATURES = {")]
    assert table.count('"): ("') == sum(len(every) for every in acts.ACTS.values())
    for kind, every in acts.ACTS.items():
        assert all(f'({names[kind]}, "{act}")' in table for act in every)
