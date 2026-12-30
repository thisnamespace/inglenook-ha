"""The home link's rules, with nothing of Home Assistant's in them. Everyone here is invented."""
from datetime import date, datetime, timedelta, timezone

import pytest

from custom_components.inglenook import link_fridge as fridge
from custom_components.inglenook import link_message as message
from custom_components.inglenook.home_link import Refused
from custom_components.inglenook.link_steps import Letterbox

TODAY = date(2026, 12, 30)
NOW = int(datetime(2026, 12, 30, 12, tzinfo=timezone.utc).timestamp())
PHONE, OTHER = "7c0e4b1a-52d3-4f6e-9a18-0d3b6f2c9e55", "7c0e4b1a-52d3-4f6e-9a18-0d3b6f2c9e56"


def at(**since):
    return message.written(NOW - timedelta(**since).total_seconds())


def take(kept, phone=PHONE, person="Sam", sent=NOW, now=None, **body):
    body = {"parts": list(fridge.PARTS), **body}
    return fridge.take(kept, phone, person, body, sent, now or max(sent, NOW), TODAY, lambda each: each)


def event(title="Swimming", day="2026-12-30", hour=16, its="a" * 32, **more):
    return {"id": its, "title": title, "start": f"{day}T{hour:02}:00:00Z", "end": f"{day}T{hour + 1:02}:00:00Z", "all_day": False, "who": ["Pip"], **more}


def titles(kept, *linked):
    return [(name, each.title) for name, each in fridge.events(kept, linked or (PHONE,), TODAY, lambda each: each)]


# --- the envelope -----------------------------------------------------------------------


def _envelope(**more):
    import json

    return json.dumps({"v": 1, "kind": "fridge", "phone": PHONE, "n": 7, "t": "2026-12-30T08:10:00Z", "box": "aa", "sig": "bb", **more}).encode()


def test_an_envelope():
    assert message.read(_envelope(extra=1), "fridge").n == 7


@pytest.mark.parametrize("more, error", [
    ({"v": 2}, "version"), ({"v": "1"}, "bad_message"), ({"v": True}, "bad_message"), ({"kind": "leave"}, "bad_message"), ({"phone": PHONE.upper()}, "bad_message"), ({"phone": 3}, "bad_message"),
    ({"n": 0}, "bad_message"), ({"n": 1.0}, "bad_message"), ({"n": True}, "bad_message"), ({"n": "7"}, "bad_message"), ({"n": 2**53}, "bad_message"),
    ({"t": "2026-12-30T08:10:00+00:00"}, "bad_message"), ({"t": "2026-12-30T08:10:00.5Z"}, "bad_message"), ({"t": "2026-06-31T08:10:00Z"}, "bad_message"), ({"t": 5}, "bad_message"), ({"box": None}, "bad_message"),
])
def test_one_that_isnt(more, error):
    with pytest.raises(Refused) as no:
        message.read(_envelope(**more), "fridge")
    assert (no.value.error, no.value.status) == (error, message.STATUS[error])


@pytest.mark.parametrize("raw", [b"", b"[]", b"null", b'{"v": NaN}', b"\xff", b"[" * 100_000])
def test_what_isnt_json(raw):
    with pytest.raises(Refused):
        message.read(raw, "fridge")


def test_a_strangers_is_turned_away_unread():
    assert not message.is_a_strangers(_envelope(), [PHONE])
    assert message.is_a_strangers(_envelope(), [OTHER]) and message.is_a_strangers(_envelope(), [])
    assert message.is_a_strangers(_envelope(junk=[[]] * 30), [PHONE])


def test_the_clocks():
    message.in_time(at(minutes=9), NOW)
    for far in (at(minutes=11), at(minutes=-11)):
        with pytest.raises(Refused) as no:
            message.in_time(far, NOW)
        assert no.value.error == "clock"


# --- the fridge -------------------------------------------------------------------------


def test_a_whole_message():
    kept = fridge.nothing()
    accepted = take(
        kept, events=[event(), {"id": "b" * 32, "title": "Market", "start": "2026-12-31", "end": "2027-01-01", "all_day": True, "who": []}],
        meals=[{"day": "2026-12-30", "slot": "dinner", "title": "Cottage pie", "uses": "Sunday's roast"}, {"day": "2026-12-30", "slot": "lunch", "title": "Soup"}],
        chores=[{"id": "c1", "at": at(minutes=1), "title": "Feed the fish", "who": "Pip", "due": "2026-12-30"}], shopping=[{"id": "mince", "at": at(minutes=1), "text": "Mince, 650 g", "done": False}, {"id": "milk", "at": at(minutes=1), "gone": True}],
    )
    assert accepted == {"events": 2, "meals": 2, "chores": 1, "shopping": 2}
    assert titles(kept) == [("Pip", "Swimming"), ("", "Market")]
    assert [(each.title, uses) for each, uses in fridge.meals(kept, [PHONE], TODAY)] == [("Cottage pie", "Sunday's roast")]
    assert fridge.to_do(kept, "chores", TODAY) == {"c1": "Feed the fish, Pip"} and fridge.to_do(kept, "shopping", TODAY) == {"mince": "Mince, 650 g"}


def test_two_devices_of_one_person_show_what_was_sent_last():
    kept = fridge.nothing()
    take(kept, OTHER, sent=NOW - 9000, events=[event(hour=15)])
    take(kept, PHONE, sent=NOW - 60, events=[event(hour=16)])
    (found,) = fridge.events(kept, [PHONE, OTHER], TODAY, lambda each: each)
    assert found[1].start.hour == 16
    # And if the one that has the say is taken back, the other's comes out again
    fridge.forget(kept, PHONE)
    assert fridge.events(kept, [OTHER], TODAY, lambda each: each)[0][1].start.hour == 15


def test_two_devices_in_the_same_second():
    for first, last in ((PHONE, OTHER), (OTHER, PHONE)):
        kept = fridge.nothing()
        take(kept, first, events=[event("Choir")])
        take(kept, last, events=[event()])
        assert titles(kept, PHONE, OTHER) == [("Pip", "Swimming")]


def test_each_part_goes_by_itself_and_two_people_both_show():
    kept = fridge.nothing()
    take(kept, OTHER, sent=NOW - 9000, events=[event()], meals=[{"day": "2026-12-30", "slot": "dinner", "title": "Pie"}])
    take(kept, PHONE, sent=NOW - 60, parts=["events"], events=[event("Choir")])
    assert titles(kept, PHONE, OTHER) == [("Pip", "Choir")] and len(fridge.meals(kept, [PHONE, OTHER], TODAY)) == 1
    take(kept, "x" * 36, "Jo", events=[event("Football")])
    assert sorted(titles(kept, PHONE, OTHER, "x" * 36)) == [("Pip", "Choir"), ("Pip", "Football")]


@pytest.mark.parametrize("title", ["Flight to Rome", "Our holiday", "Meet at 14 Oak Drive", "Call 07700 900123", "House empty"])
def test_a_trip_or_an_address_is_left_out(title):
    kept = fridge.nothing()
    said = {"events": [event(title)], "meals": [{"day": "2026-12-30", "slot": "dinner", "title": title}], "chores": [{"id": "c", "at": at(), "title": title}], "shopping": [{"id": "s", "at": at(), "text": title}]}
    assert take(kept, **said) == dict.fromkeys(fridge.PARTS, 0)
    take(kept, events=[event(who=[title])], meals=[{"day": "2026-12-30", "slot": "dinner", "title": "Pie", "uses": title}])
    assert title.casefold() not in str(kept).casefold()


def test_a_week_away_written_as_days():
    kept = fridge.nothing()
    days = [{"id": f"{n}", "title": "Cornwall", "start": f"2026-12-3{n}", "end": "2026-12-31" if n == 0 else "2027-01-01", "all_day": True} for n in (0, 1)]
    assert take(kept, events=days)["events"] == 0


def test_nothing_odd_breaks_it():
    kept = fridge.nothing()
    odd = [None, 5, "x", {}, {"id": 5}, {"id": "a", "at": 5}, {"id": "a", "at": at(), "title": 5, "text": 5}, {"id": "a", "title": "x", "start": "no", "end": None}, {"id": "a", "title": "x", "start": "9999-12-31", "all_day": True}, {"day": "2026-13-01", "slot": "dinner", "title": "x"}]
    assert take(kept, events=odd, meals=odd, chores=odd, shopping=odd) == dict.fromkeys(fridge.PARTS, 0)
    assert take(kept, events="no", meals=5, chores={}, shopping=None) == dict.fromkeys(fridge.PARTS, 0)


def test_the_newest_wins_and_what_has_gone_stays_gone():
    kept = fridge.nothing()
    take(kept, shopping=[{"id": "milk", "at": at(minutes=5), "text": "Milk"}])
    take(kept, OTHER, "Jo", shopping=[{"id": "milk", "at": at(minutes=9), "text": "Old milk"}])
    assert fridge.to_do(kept, "shopping", TODAY) == {"milk": "Milk"}
    take(kept, OTHER, "Jo", shopping=[{"id": "milk", "at": at(minutes=5), "text": "Two milks"}])  # a tie goes to the last to arrive
    assert fridge.to_do(kept, "shopping", TODAY) == {"milk": "Two milks"}
    take(kept, shopping=[{"id": "milk", "at": at(minutes=2), "gone": True}])
    take(kept, OTHER, "Jo", shopping=[{"id": "milk", "at": at(minutes=3), "text": "Milk"}])
    assert fridge.to_do(kept, "shopping", TODAY) == {}
    fridge.tidy(kept, NOW + 31 * 86400, TODAY)
    assert kept["shopping"] == {}


def test_a_part_switched_off_takes_only_that_phones():
    kept = fridge.nothing()
    take(kept, events=[event()], shopping=[{"id": "milk", "at": at(), "text": "Milk"}, {"id": "eggs", "at": at(), "text": "Eggs"}])
    take(kept, OTHER, "Jo", shopping=[{"id": "milk", "at": at(minutes=9), "text": "Milk"}])
    take(kept, parts=["chores"])
    assert titles(kept) == [] and fridge.to_do(kept, "shopping", TODAY) == {"milk": "Milk"}
    fridge.forget(kept, OTHER)
    assert kept["shopping"] == {}


# --- ticked at home ------------------------------------------------------------------------


def _chore(kept, phone=PHONE, due="2026-12-30", when=5, title="Bins"):
    take(kept, phone, chores=[{"id": "c", "at": at(minutes=when), "title": title, "due": due}])


def test_a_chore_ticked_at_home_until_a_phone_has_moved_it_on():
    kept = fridge.nothing()
    _chore(kept)
    assert fridge.tick(kept, "chores", "c", True, NOW, TODAY) and fridge.to_do(kept, "chores", TODAY) == {}
    (said,) = fridge.since(kept, 0)["changes"]
    assert (said["what"], said["id"], said["day"]) == ("chore.tick", "c", "2026-12-30") and said["seq"] == NOW
    _chore(kept, when=9)  # a phone that hadn't heard
    _chore(kept, when=-1, title="The bins")  # and one that only renamed it
    assert fridge.to_do(kept, "chores", TODAY) == {} and len(fridge.since(kept, 0)["changes"]) == 1
    take(kept, sent=NOW + 120, chores=[{"id": "c", "at": message.written(NOW + 120), "title": "Bins", "due": "2027-01-06"}])
    assert fridge.since(kept, 0)["changes"] == [] and fridge.to_do(kept, "chores", date(2027, 1, 6)) == {"c": "Bins"}


def test_a_late_chore_is_ticked_for_today_and_an_early_one_for_its_day():
    for due, day in (("2026-12-28", "2026-12-30"), ("2027-01-02", "2027-01-02"), (None, "2026-12-30")):
        kept = fridge.nothing()
        _chore(kept, due=due)
        fridge.tick(kept, "chores", "c", True, NOW, TODAY)
        assert fridge.since(kept, 0)["changes"][0]["day"] == day


def test_putting_a_chore_back_only_before_a_phone_has_heard():
    kept = fridge.nothing()
    _chore(kept)
    fridge.tick(kept, "chores", "c", True, NOW, TODAY)
    assert fridge.tick(kept, "chores", "c", False, NOW, TODAY) and fridge.to_do(kept, "chores", TODAY) and not kept["changes"]
    fridge.tick(kept, "chores", "c", True, NOW, TODAY)
    fridge.since(kept, 0)
    assert not fridge.tick(kept, "chores", "c", False, NOW, TODAY)


def test_shopping_ticked_and_put_back():
    kept = fridge.nothing()
    take(kept, shopping=[{"id": "milk", "at": at(), "text": "Milk"}])
    assert fridge.tick(kept, "shopping", "milk", True, NOW, TODAY) and fridge.tick(kept, "shopping", "milk", False, NOW, TODAY)
    said = fridge.since(kept, 0)
    assert [each["what"] for each in said["changes"]] == ["shopping.tick", "shopping.untick"] and said["last"] == said["changes"][1]["seq"] == NOW + 1
    assert fridge.since(kept, said["last"])["changes"] == [] and fridge.since(kept, said["last"])["last"] == said["last"]
    assert not fridge.tick(kept, "shopping", "nothing", True, NOW, TODAY)


def test_the_number_never_goes_back_even_after_a_backup():
    kept = fridge.nothing()
    take(kept, shopping=[{"id": "milk", "at": at(), "text": "Milk"}])
    for n in range(5):
        fridge.tick(kept, "shopping", "milk", n % 2 == 0, NOW, TODAY)
    seen = kept["seq"]
    restored = fridge.nothing()
    take(restored, shopping=[{"id": "milk", "at": at(), "text": "Milk"}])
    fridge.tick(restored, "shopping", "milk", True, NOW + 60, TODAY)
    assert restored["seq"] > seen


def test_many_come_two_hundred_at_a_time():
    kept = fridge.nothing()
    kept["changes"] = [{"seq": n, "at": NOW, "what": "shopping.tick", "id": str(n)} for n in range(1, 251)]
    first = fridge.since(kept, 0)
    assert len(first["changes"]) == 200 and first["last"] == 200 and first["more"] is True
    rest = fridge.since(kept, 200)
    assert len(rest["changes"]) == 50 and rest["last"] == 250 and rest["more"] is False


def test_what_the_home_wants_is_offered_once():
    kept = fridge.nothing()
    take(kept, shopping=[{"id": "milk", "at": at(), "text": "Milk"}])
    fridge.offer(kept, ["Milk", "Oat milk"], NOW)
    fridge.offer(kept, ["Milk", "Oat milk"], NOW + 5)
    (said,) = fridge.since(kept, 0)["changes"]
    assert said["what"] == "shopping.add" and said["text"] == "Oat milk"
    take(kept, shopping=[{"id": "oat milk", "at": at(), "text": "Oat milk, 2 l"}])  # one of them has said yes
    fridge.offer(kept, ["Milk", "Oat milk"], NOW + 6)
    assert fridge.since(kept, 0)["changes"] == []
    fridge.offer(kept, ["Milk", "Jam"], NOW + 7)
    fridge.offer(kept, ["Milk"], NOW + 9)  # somebody has bought it
    assert fridge.since(kept, 0)["changes"] == []
    take(kept, shopping=[{"id": "milk", "at": at(), "text": "Milk", "done": True}])
    fridge.offer(kept, ["Milk"], NOW + 10)  # and it's wanted again
    assert len(fridge.since(kept, 0)["changes"]) == 1


def test_a_clock_that_was_ahead_is_put_right():
    kept = fridge.nothing()
    later = NOW + 30 * 86400
    take(kept, sent=later, now=later, events=[event()], shopping=[{"id": "milk", "at": message.written(later), "text": "Old"}])
    fridge.tidy(kept, NOW, TODAY)
    take(kept, events=[event("Choir")], shopping=[{"id": "milk", "at": at(minutes=1), "text": "New"}])
    assert titles(kept) == [("Pip", "Choir")] and fridge.to_do(kept, "shopping", TODAY) == {"milk": "New"}


def test_quiet_goes_by_the_person_and_not_the_device():
    kept = fridge.nothing()
    take(kept, OTHER, now=NOW - 3 * 86400, sent=NOW - 3 * 86400)
    assert fridge.is_quiet(kept, [OTHER], NOW)
    take(kept, PHONE)
    assert not fridge.is_quiet(kept, [OTHER, PHONE], NOW)


@pytest.mark.parametrize("junk", ["a@" * 90_000, "1 " * 90_000, "A" * 180_000, "07" * 90_000])
def test_a_very_long_title_takes_no_time(junk):
    from time import perf_counter

    begun = perf_counter()
    take(fridge.nothing(), events=[event(junk, who=[junk] * 6)] * 100, chores=[{"id": "a", "at": at(), "title": junk, "who": junk}] * 100, meals=[{"day": "2026-12-30", "slot": "dinner", "title": junk, "uses": junk}] * 100)
    assert perf_counter() - begun < 1


# --- the letterbox --------------------------------------------------------------------------


def _steps(n=5, box="c" * 40, name="5f0c1e6a9b2d47388c11d0aa42be7f93", until=3600, **more):
    return {"v": 1, "mailbox": name, "n": n, "until": message.written(NOW + until), "key": "k" * 43, "box": box, **more}


def test_an_envelope_is_put_and_collected_and_kept():
    box, name = Letterbox(), _steps()["mailbox"]
    assert box.swap("a", {"put": [_steps()], "for": [name]}, NOW) == {"put": [name], "found": [_steps()]}
    for _ in range(2):
        assert box.swap("b", {"for": [name, "0" * 32]}, NOW)["found"] == [_steps()]


def test_only_a_higher_number_takes_its_place():
    box, name = Letterbox(), _steps()["mailbox"]
    box.swap("a", {"put": [_steps(5)]}, NOW)
    assert box.swap("a", {"put": [_steps(5, "d" * 40)]}, NOW)["put"] == [name]
    assert box.swap("a", {"put": [_steps(4)]}, NOW)["put"] == []
    assert box.swap("b", {"for": [name]}, NOW)["found"][0]["box"] == "c" * 40
    box.swap("a", {"put": [_steps(6, "d" * 40)]}, NOW)
    assert box.swap("b", {"for": [name]}, NOW)["found"][0]["box"] == "d" * 40


def test_it_goes_at_its_time_or_with_its_phone():
    box, name = Letterbox(), _steps()["mailbox"]
    box.swap("a", {"put": [_steps()]}, NOW)
    assert box.swap("b", {"for": [name]}, NOW + 3600)["found"] == []
    box.swap("a", {"put": [_steps()]}, NOW)
    box.forget("a")
    assert box.swap("b", {"for": [name]}, NOW)["found"] == []


@pytest.mark.parametrize("bad", [None, 5, {}, _steps(v=2), _steps(v=True), _steps(name="X" * 32), _steps(n=-1), _steps(n=2**63 + 1), _steps(n=1.0), _steps(until=-5), _steps(until=27 * 3600), _steps(key="short"), _steps(box="x" * 1400), _steps(box="<b>")])
def test_what_isnt_an_envelope_is_left_out(bad):
    assert Letterbox().swap("a", {"put": [bad]}, NOW)["put"] == []


def test_its_limits():
    many = lambda n, start=0: [_steps(name=f"{start + each:032x}") for each in range(n)]  # noqa: E731
    for body in ({"put": many(33)}, {"for": ["a"] * 65}):
        with pytest.raises(Refused) as no:
            Letterbox().swap("a", body, NOW)
        assert no.value.error == "too_big"
    box = Letterbox()
    box.swap("a", {"put": many(32)}, NOW)
    box.swap("a", {"put": many(32, 32)}, NOW)
    with pytest.raises(Refused):
        box.swap("a", {"put": many(1, 64)}, NOW)
    assert box.swap("a", {"put": many(1)}, NOW)["put"] and box.swap("b", {"put": many(1, 64)}, NOW)["put"]
    assert "mailbox" not in repr(box)


# --- what a review found ----------------------------------------------------------------------


def test_one_phone_cant_fill_the_list_for_everybody():
    kept = fridge.nothing()
    for n in range(12):
        take(kept, OTHER, "Pip", shopping=[{"id": f"{n}-{each}", "at": at(minutes=n), **({"gone": True} if n % 2 else {"text": f"Thing {each}"})} for each in range(100)])
    assert len(kept["shopping"]) <= 300
    assert take(kept, shopping=[{"id": "milk", "at": at(), "text": "Milk"}])["shopping"] == 1


@pytest.mark.parametrize("title", ["Party at 14 oak drive", "Meet at 12 Main Boulevard", "Call 555 010 9999", "Ring (555) 010-9999", "12 Oak Park"])
def test_addresses_written_other_ways(title):
    assert fridge.says_where(title)


@pytest.mark.parametrize("title", ["2 hour drive", "Drive 20 miles", "10 press-ups in a row", "3 shops close early", "Buy 6 eggs", "Mince, 650 g", "5 minute walk in the gardens"])
def test_what_isnt_an_address(title):
    assert not fridge.says_where(title)


def test_half_a_week_away_on_each_of_two_phones():
    kept = fridge.nothing()
    day = lambda n: {"id": str(n), "title": "Cornwall", "start": f"2027-01-0{n}", "end": f"2027-01-0{n + 1}", "all_day": True}  # noqa: E731
    take(kept, events=[day(1), day(3)])
    take(kept, OTHER, "Jo", events=[day(2), day(4)])
    assert titles(kept, PHONE, OTHER) == []


def test_somebody_who_shares_nothing_any_more_isnt_out_of_date():
    kept = fridge.nothing()
    take(kept, sent=NOW - 9 * 86400, now=NOW - 9 * 86400, parts=[])
    assert not fridge.is_quiet(kept, [PHONE], NOW)
