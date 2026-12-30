"""What the home can offer a phone, and what a phone may ask of it. Everything here is invented."""
import json

import pytest

from custom_components.inglenook import ability_rules as rules
from custom_components.inglenook.ability_rules import Ability, Cannot, Need


def pick(**more):
    its = {"id": "watch.pick", "name": "What shall we watch", "about": "Suggests films you have.", "sort": "watching", "say": ("what shall we watch",), "does": "read"}
    return Ability(**{**its, **more})


ASK = pick(id="requests.film", name="Ask for a film", about="Asks your home to get a film.", sort="requests", say=("ask for the film {title}",), needs=(Need("title", "words", "Film", must=True),), does="change", undo=True)


def test_as_a_phone_reads_it():
    assert ASK.shown() == {
        "id": "requests.film", "v": 1, "name": "Ask for a film", "about": "Asks your home to get a film.", "sort": "requests", "say": ["ask for the film {title}"],
        "needs": [{"id": "title", "is": "words", "name": "Film", "must": True}], "does": "change", "undo": True,
    }
    many = pick(needs=(Need("minutes", "minutes", "Longest", least=10, most=300), Need("mood", "choice", "Kind of thing", choices=(("funny", "Something funny"),))))
    assert many.shown()["needs"] == [
        {"id": "minutes", "is": "minutes", "name": "Longest", "must": False, "least": 10, "most": 300},
        {"id": "mood", "is": "choice", "name": "Kind of thing", "must": False, "choices": [{"id": "funny", "name": "Something funny"}]},
    ]


@pytest.mark.parametrize("words", [
    "Unlock the front door", "Is the back door shut", "Open the garage", "Garage", "Side gate", "Set the alarm", "Alarms", "Show the camera", "webcam", "Home security", "doorbell", "Entry phone", "entryphone",
    "Siren", "Baby monitor", "Let the cleaner in", "let them in", "LOCKED", "deadlock now", "door-bell", "The CCTV", "Intercom", "Latch", "burglar", "L\u043eck",  # the o is Cyrillic
])
def test_never_offered_whoever_made_it(words):
    for where in ({"name": words}, {"about": f"This will {words}."}, {"say": ("what shall we watch", words)}, {"needs": (Need("a", "choice", "Which", choices=(("x", words),)),)}, {"needs": (Need("a", "words", words),)}):
        assert not rules.may_be_offered(pick(**where)), where


@pytest.mark.parametrize("its", ["lock.front", "front_door", "garage", "camera.hall", "a b", "", "A", "x" * 65, "café"])
def test_nor_by_its_id(its):
    assert not rules.may_be_offered(pick(id=its))


@pytest.mark.parametrize("words", ["What shall we watch", "Outdoor photos", "The block of flats", "Clock", "Navigate", "Investigate", "Alarming news", "Indoors", "Gateau recipe", "Let us begin", "Delicate", "The Secret Garden"])
def test_ordinary_words_are_fine(words):
    assert rules.may_be_offered(pick(name=words, say=(words.lower(),)))


@pytest.mark.parametrize("wrong", [
    {"name": ""}, {"name": "x" * 41}, {"about": "x" * 141}, {"about": "two\nlines"}, {"sort": "x" * 31}, {"does": "maybe"}, {"say": ("x",) * 13}, {"say": ("x" * 81,)}, {"v": 0}, {"undo": True},
    {"say": ("find {title}",)}, {"needs": (Need("a", "words", "A"),) * 2}, {"needs": tuple(Need(f"n{n}", "words", "A") for n in range(7))}, {"needs": (Need("a", "colour", "A"),)},
    {"needs": (Need("a", "number", "A"),)}, {"needs": (Need("a", "choice", "A"),)}, {"say": ("what is it",)}, {"say": ("find",)},
])
def test_one_that_is_not_right_is_left_out(wrong):
    assert not rules.may_be_offered(pick(**wrong))


# --- what a phone sends ----------------------------------------------------------

FULL = pick(needs=(
    Need("age", "age", "Age", must=True, least=0, most=18), Need("minutes", "minutes", "Longest", least=10, most=300), Need("day", "day", "Day"),
    Need("mood", "choice", "Kind", choices=(("funny", "Funny"),)), Need("word", "words", "About"), Need("photo", "thing", "Photo"),
))


def test_what_it_is_told_is_read_as_what_it_is():
    import datetime

    said = rules.told(FULL, {"age": "7", "minutes": "90", "day": "2026-12-30", "mood": "funny", "word": " the sea ", "photo": "h1"})
    assert said == {"age": 7, "minutes": 90, "day": datetime.date(2026, 12, 30), "mood": "funny", "word": "the sea", "photo": "h1"}
    assert rules.told(FULL, {"age": "0"}) == {"age": 0} and rules.told(pick(), None) == {}


@pytest.mark.parametrize("sent, why", [
    (None, "needs"), ({}, "needs"), ({"minutes": "90"}, "needs"), ({"age": ""}, "needs"), ({"age": 7}, "needs"), ({"age": "7.5"}, "needs"), ({"age": "-1"}, "needs"), ({"age": "19"}, "needs"), ({"age": "\u0667"}, "needs"), ({"age": "07"}, "needs"),
    ({"age": "7", "minutes": "9"}, "needs"), ({"age": "7", "day": "30/12/2026"}, "needs"), ({"age": "7", "day": "2026-02-30"}, "needs"), ({"age": "7", "mood": "sad"}, "needs"), ({"age": "7", "word": "x" * 201}, "needs"),
    ({"age": "7", "word": "two\nlines"}, "needs"), ({"age": "7", "photo": "x" * 65}, "needs"), ({"age": "7", "photo": ["h1"]}, "needs"), ({"age": "7", "extra": "x"}, "needs"), ("age", "needs"), ([], "needs"),
])
def test_anything_else_is_not_guessed_at(sent, why):
    with pytest.raises(Cannot) as found:
        rules.told(FULL, sent)
    assert found.value.why == why


# --- what goes back ---------------------------------------------------------------

def test_an_answer_is_cut_to_what_a_phone_can_draw():
    items = [{"id": "x" * 80, "title": "T" * 200, "note": "n" * 500, "kinds": ["a b c d", "space films"] + ["k"] * 9, "minutes": 96, "unknown": 1, "age": 99, "people": [{"id": str(n), "name": "N" * 90, "born": "x"} for n in range(20)]}] * 60
    shown = rules.fit([{"is": "list", "title": "t" * 90, "items": items}, {"is": "line", "text": "l" * 900}, {"is": "figure", "name": "Left", "value": float("nan"), "unit": "GB"}, {"is": "progress", "name": "A", "done": 140}, {"is": "odd"}] + [{"is": "line", "text": "x"}] * 9)
    assert len(shown) == 6 and [each["is"] for each in shown] == ["list", "line", "progress", "line", "line", "line"]
    item = shown[0]["items"][0]
    assert len(shown[0]["items"]) == 40 and len(shown[0]["title"]) == 60 and len(item["title"]) == 100 and len(item["note"]) == 200 and len(item["id"].encode()) <= 64
    assert item["kinds"] == ["space films", "k", "k", "k", "k"] and "unknown" not in item and "age" not in item and len(item["people"]) == 12 and set(item["people"][0]) == {"id", "name"}
    assert len(shown[1]["text"]) == 400 and shown[2]["done"] == 100
    json.dumps(shown, allow_nan=False)


def test_pictures_stop_before_there_are_too_many():
    a_picture = "A" * 80_000  # 60,000 bytes
    shown = rules.fit([{"is": "list", "items": [{"id": str(n), "title": "", "picture": a_picture} for n in range(5)]}])
    assert [("picture" in each) for each in shown[0]["items"]] == [True, True, True, False, False]
    assert "picture" not in rules.fit([{"is": "thing", "item": {"id": "a", "title": "", "picture": "A" * 200_004}}])[0]["item"]


def test_a_week_and_a_question():
    week = rules.fit([{"is": "week", "title": "On this week", "days": [{"day": f"2026-12-{n:02}", "items": [{"id": "a", "title": "x"}] * 20} for n in range(1, 12)]}])[0]
    assert len(week["days"]) == 7 and all(len(each["items"]) == 10 for each in week["days"])
    asked = rules.fit([{"is": "question", "about": "where", "photo": {"id": "h1", "title": "", "shared": True, "type": "photo"}, "unknown": 1, "child": False, "why": "x"}])[0]
    assert asked == {"is": "question", "about": "where", "photo": {"id": "h1", "title": "", "shared": True, "type": "photo"}, "unknown": 1, "child": False}


def test_a_list_goes_a_page_at_a_time():
    every = [pick(id=f"watch.n{n}") for n in range(130)]
    first = rules.page(every, 0, [{"id": "p", "name": "Ella"}])
    assert len(first["list"]) == 40 and first["next"] == 40 and first["of"] == 120 and first["people"] == [{"id": "p", "name": "Ella"}]
    second = rules.page(every, 40, [{"id": "p", "name": "Ella"}])
    assert second["list"][0]["id"] == "watch.n40" and "people" not in second
    assert "next" not in rules.page(every, 80, []) and rules.page(every, 500, [])["list"] == []
