"""Which photos a phone may see, how they're found, and what's worth an album. Invented photos and people."""
import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("photos_rules", Path(__file__).parents[1] / "custom_components/inglenook/connectors/photos_rules.py")
rules = importlib.util.module_from_spec(_spec)
sys.modules["photos_rules"] = rules
_spec.loader.exec_module(rules)


def asset(n=1, day="2026-08-14", at="10:00", **more):
    return {
        "id": f"a{n}", "ownerId": "sam", "type": "IMAGE", "originalFileName": f"IMG_{n}.HEIC", "originalMimeType": "image/heic", "isArchived": False, "isTrashed": False, "isOffline": False,
        "visibility": "timeline", "localDateTime": f"{day}T{at}:00.000Z", "exifInfo": {"city": "Sandy Bay", "state": "Devon", "country": "England", "description": ""}, "people": [], **more,
    }


def photos(*assets, album="Family", who=("sam", "jo")):
    return [rules.photo(each, album, frozenset(who)) for each in assets]


def test_a_photo():
    its = rules.photo(asset(people=[{"id": "p1", "name": "Ella"}, {"id": "p2", "name": ""}, {"id": "p3", "name": "Pip", "isHidden": True}]))
    assert (its.id, its.day, its.place, its.people) == ("a1", date(2026, 8, 14), "Sandy Bay", (("p1", "Ella"), ("p2", "")))


@pytest.mark.parametrize("wrong", [
    {"type": "VIDEO"}, {"isArchived": True}, {"isTrashed": True}, {"isOffline": True}, {"visibility": "archive"}, {"visibility": "locked"}, {"visibility": "hidden"}, {"visibility": None}, {"isArchived": None}, {"isTrashed": None},
    {"originalFileName": "IMG_1.PNG", "originalMimeType": "image/png"}, {"originalFileName": "Screenshot_2026.jpg"}, {"originalFileName": "screen shot 3.jpeg"}, {"originalFileName": "Scan 4.jpg"}, {"originalFileName": "Scanned_5.jpg"},
    {"originalFileName": "Document.jpg"}, {"originalFileName": "a.gif", "originalMimeType": "image/gif"}, {"localDateTime": "x"}, {"ownerId": None, "id": None, "localDateTime": None},
], ids=str)
def test_what_is_left_out(wrong):
    assert rules.photo(asset(**wrong)) is None


def test_what_cannot_be_told_is_left_out():
    for gone in ("isTrashed", "isArchived", "ownerId", "id", "localDateTime"):
        its = asset()
        del its[gone]
        assert rules.photo(its) is None, gone
    assert rules.photo(asset(originalFileName="Scandinavia.jpg"))  # only the word, not part of one
    old = asset()
    del old["visibility"], old["originalMimeType"]  # an older version doesn't say, and says archived in its own field
    assert rules.photo(old)


def test_who_an_album_is_shared_with():
    new = {"albumUsers": [{"role": "owner", "user": {"id": "sam"}}, {"role": "editor", "user": {"id": "jo"}}]}
    old = {"ownerId": "sam", "albumUsers": [{"role": "editor", "user": {"id": "jo"}}]}
    assert rules.shared_with(new) == rules.shared_with(old) == {"sam", "jo"}
    assert rules.shared_with({"ownerId": "sam", "albumUsers": [], "shared": True, "hasSharedLink": True}) == {"sam"}  # a link isn't a person


def test_one_of_each():
    (its,) = rules.join([*photos(asset(people=[{"id": "p1", "name": "Ella"}])), *photos(asset(), album="Sea", who=("sam", "gran"))]).values()
    assert its.albums == ("Family", "Sea") and its.people == (("p1", "Ella"),) and its.seen_by == {"sam", "jo", "gran"}


def test_finding_by_what_is_known():
    ella = asset(1, people=[{"id": "p1", "name": "Ella"}])
    cake = asset(2, day="2025-05-02", exifInfo={"city": "Hilltown", "description": "Pip's lemon cake"})
    every = photos(ella, cake)

    def found(words):
        some, left = rules.look(every, words)
        return [each.id for each in some], left

    assert found("photos of Ella") == (["a1"], "")
    assert found("Ella's") == (["a1"], "")
    assert found("pip in hilltown") == (["a2"], "")
    assert found("sandy bay") == (["a1"], "")
    assert found("May 2025") == (["a2"], "")
    assert found("Ella on a swing") == (["a1"], "swing")
    assert found("a red boat") == (["a1", "a2"], "red boat")
    assert found("Ella with a cake") == (["a1", "a2"], "ella cake")  # both known, never together
    assert found("photos") == (["a1", "a2"], "")


def test_days_and_places():
    every = photos(asset(1), asset(2, day="2026-08-16"), asset(3, day="2024-08-14", exifInfo={"city": "Hilltown"}))
    ids = lambda some: [each.id for each in some]  # noqa: E731
    assert ids(rules.narrow(every, date(2026, 8, 14), date(2026, 8, 15))) == ["a1"]
    assert ids(rules.narrow(every, place="the Sandy bay")) == [] and ids(rules.narrow(every, place="devon")) == ["a1", "a2"]
    assert ids(rules.narrow(every, place="?")) == []
    assert ids(rules.this_day(every, date(2026, 8, 14))) == ["a3"]
    assert ids(rules.this_day(every, date(2028, 8, 14))) == ["a1", "a3"]


def _away(start=1, many=10, day=14, city="Sandy Bay", **more):
    return [asset(start + n, day=f"2026-08-{day + n // 5:02}", at=f"{10 + n % 5}:00", exifInfo={"city": city}, **more) for n in range(many)]


def test_days_away_are_worth_an_album():
    home = [asset(100 + n, day=f"2026-07-{1 + n:02}", exifInfo={"city": "Hilltown"}) for n in range(20)]
    every = photos(*home, *_away())
    (one,) = rules.groups(every, rules.most_usual_place(every))
    assert one.place == "Sandy Bay" and len(one.photos) == 10 and [each.id for each in one.photos] == [f"a{n}" for n in range(1, 11)]
    assert one.id != rules.groups(photos(*_away(many=11), album=""))[0].id == rules.groups(photos(*_away(many=11), album=""))[0].id
    assert rules.groups(photos(*_away(many=7), album="")) == []
    assert rules.groups(photos(*[asset(n, exifInfo={}) for n in range(20)], album="")) == []  # nowhere, so it can't be told they were away
    # Two places are two groups, and the newest is first
    two = rules.groups(photos(*_away(), *_away(50, city="Moor End", day=16), album=""))
    assert [each.place for each in two] == ["Moor End", "Sandy Bay"]
    # One that has an album of its own isn't suggested
    assert rules.groups([*photos(*_away(), album="Sandy Bay")]) == []
    assert rules.groups(list(rules.join([*photos(*home, *_away()), *photos(*_away(), album="Our week away")]).values()), "Hilltown") == []


def test_an_album_is_only_for_who_has_them_already():
    both = [*photos(*_away(many=6), who=("sam", "jo", "gran")), *photos(*_away(20, 6, 15), who=("sam", "jo")), *photos(*[asset(200 + n, day=f"2026-06-{n + 1:02}") for n in range(20)])]
    assert rules.groups(both)[0].everyone == {"sam", "jo"}


def test_a_question_is_never_who():
    stranger = [{"id": "p2", "name": ""}]
    assert rules.question(rules.photo(asset(people=stranger))) == "what"
    assert rules.question(rules.photo(asset(people=stranger, exifInfo={}))) == "where"
    assert rules.question(rules.photo(asset(exifInfo={"description": "Us"}))) is None
