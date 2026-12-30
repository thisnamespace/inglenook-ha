"""What suits somebody's age, what's half watched, and what counts as having it. Every title is
invented. The posters are in tests_ha/test_films.py, since those need a library this lot does without."""
import importlib.util
import random
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("films_rules", Path(__file__).parents[1] / "custom_components/inglenook/connectors/films_rules.py")
rules = importlib.util.module_from_spec(_spec)
sys.modules["films_rules"] = rules
_spec.loader.exec_module(rules)


@pytest.mark.parametrize("rating, age", [
    ("U", 4), ("PG", 8), ("12", 12), ("12A", 12), ("15", 15), ("18", 18), ("R18", 18),
    ("G", 4), ("PG-13", 13), ("R", 17), ("NC-17", 18), ("TV-Y", 0), ("TV-Y7", 7), ("TV-Y7-FV", 7), ("TV-G", 4), ("TV-PG", 10), ("TV-14", 14), ("TV-MA", 17),
    ("gb/U", 4), ("gb/PG", 8), ("gb/12A", 12), ("gb/15", 15), ("GB/18", 18), ("us/R", 17), ("us/TV-14", 14), ("tv-pg", 10), (" gb/15 ", 15),
    ("0", 0), ("6", 6), ("16", 16), ("de/0", 0), ("de/16", 16), ("fr/12", 12), ("nl/6", 6), ("16+", 16), ("ie/15A", 15), ("za/13", 13),
])
def test_a_rating_as_an_age(rating, age):
    assert rules.age_of(rating) == age


@pytest.mark.parametrize("rating", [
    None, "", " ", "NR", "Not Rated", "Unrated", "None", "X", "M", "Approved", "de/G", "nz/R", "in/U", "au/PG", "ca/PG", "gb/R", "gb/PG-13", "gb/TV-Y", "us/U", "us/15", "gb/7", "19", "21", "99", "-12", "1 2", "12AA",
    "15/PG", "gb/", "/U", "gb/gb/U", "xx/x", "\u0661\u0662", "\uff15", "12.5", "\u00b2", 12, "U, 18", "TV", "gb/U/18",
])
def test_one_that_is_not_known_has_no_age(rating):
    """A letter means something else in another country, so only a number is believed there."""
    assert rules.age_of(rating) is None


FILM = {"type": "movie", "ratingKey": "7", "title": "Moon Harbour", "contentRating": "gb/PG", "duration": "5400000", "summary": "A boat goes missing.", "year": "1998"}
SHOW = {"type": "show", "ratingKey": "8", "title": "Lighthouse Street", "contentRating": "TV-Y", "duration": "1500000", "leafCount": "12", "viewedLeafCount": "0"}


def test_what_suits_an_age():
    assert [age for age in range(19) if rules.suits(FILM, age, None)] == list(range(8, 19))
    for rating in (None, "", "NR", "de/G"):
        unknown = {**FILM, "contentRating": rating}
        assert [age for age in range(19) if rules.suits(unknown, age, None)] == [18]
        assert "age" not in rules.shown(unknown, ())
    assert [age for age in range(19) if rules.suits({**FILM, "contentRating": "18"}, age, None)] == [18]
    assert rules.suits(SHOW, 0, None)


def test_what_there_is_time_for():
    assert rules.suits(FILM, 8, 90) and not rules.suits(FILM, 8, 89)
    assert not rules.suits({**FILM, "duration": "5400001"}, 8, 90)
    for missing in ("", "0", "x", None, "-5"):  # nobody knows how long it is
        assert not rules.suits({**FILM, "duration": missing}, 8, 300) and rules.suits({**FILM, "duration": missing}, 8, None)
        assert "minutes" not in rules.shown({**FILM, "duration": missing}, ())
    assert rules.shown({**FILM, "duration": "5400001"}, ())["minutes"] == 91


def test_one_that_has_been_started_is_not_new():
    assert not rules.suits({**FILM, "viewCount": "1"}, 18, None) and not rules.suits({**FILM, "viewOffset": "9000"}, 18, None)
    assert not rules.suits({**SHOW, "viewedLeafCount": "1"}, 18, None)
    assert not rules.suits({key: value for key, value in SHOW.items() if key != "viewedLeafCount"}, 18, None)  # it doesn't say
    for other in ("episode", "clip", "artist", "", None):
        assert not rules.suits({**FILM, "type": other}, 18, None)


def test_as_a_phone_gets_it():
    assert rules.shown(FILM, ("Family", "Science Fiction")) == {"title": "Moon Harbour", "type": "Film", "note": "1998. A boat goes missing.", "age": 8, "minutes": 90, "kinds": ["Family", "Sci-fi"]}
    assert rules.shown({**SHOW, "summary": ""}, ()) == {"title": "Lighthouse Street", "type": "Programme", "age": 0, "minutes": 25}


def test_kinds_in_plain_words():
    assert rules.kinds(["Action/Adventure", "Sci-Fi & Fantasy", "Animation", "animation", " Biography "]) == ["Action", "Adventure", "Sci-fi", "Fantasy", "Cartoon", "True story"]
    assert rules.kinds([]) == [] and rules.kinds(["", "/", "Biography", "War"]) == ["True story", "War"]


def test_every_mood_is_a_choice_a_phone_can_show():
    assert len({its for its, _ in rules.MOODS}) == len(rules.MOODS) <= 20 and {its for its, _ in rules.MOODS} == set(rules.MOOD_KINDS)
    assert rules.has_mood("Comedy", "funny") and rules.has_mood("Sci-Fi & Fantasy", "magic") and not rules.has_mood("Horror", "funny")


def test_a_different_handful_each_time():
    many = [{"id": str(n), "same": (f"Film {n:03}", ""), "liked": 5.0} for n in range(200)]
    picks = [[each["id"] for each in rules.handful(many, 12, random.Random(n))] for n in range(20)]
    assert all(len(set(each)) == 12 for each in picks) and len({tuple(sorted(each)) for each in picks}) == 20
    assert len({each for pick in picks for each in pick}) > 100  # from all through the alphabet
    assert len(rules.handful(many[:5], 12, random.Random(1))) == 5


def test_better_liked_ones_come_up_more():
    many = [{"id": str(n), "same": (str(n), ""), "liked": 9.0 if n < 50 else 2.0} for n in range(100)]
    chosen = [int(each["id"]) < 50 for n in range(100) for each in rules.handful(many, 10, random.Random(n))]
    assert 0.7 < sum(chosen) / len(chosen) < 1


def test_the_same_film_twice_is_once():
    twice = [{"id": "a", "same": ("moon harbour", "1998"), "liked": 5.0}, {"id": "b", "same": ("moon harbour", "1998"), "liked": 5.0}, {"id": "c", "same": ("moon harbour", "2020"), "liked": 5.0}]
    assert len(rules.handful(twice, 12, random.Random(3))) == 2


@pytest.mark.parametrize("asked, title", [
    ("moon harbour", "Moon Harbour"), ("The Tin Robot", "Tin Robot"), ("tin robot", "The Tin Robot"), ("moon", "Moon Harbour"), ("moon harb", "Moon Harbour"), ("Moon Harbor", "Moon Harbour"), ("cafe noir", "Caf\u00e9 Noir"),
    ("salt and pepper", "Salt & Pepper"), ("sea-dogs", "Sea Dogs"), ("Ella's boat", "Ellas Boat"), ("the garage", "The Garage"), ("Gate Seven", "Gate Seven"), ("The A", "The A"), ("7", "Se7en & 7"), ("\u6708", "\u6708"),
])
def test_have_we_got_it(asked, title):
    assert rules.is_it(asked, title)


@pytest.mark.parametrize("asked, title", [("Moon Harbour", "Moon"), ("frozen pond", "Frost and Ponds"), ("tin robot", "Robot Wars"), ("x", "Xylophone"), ("...", "Moon Harbour"), ("", "Moon Harbour"), ("the", "The Tin Robot"), ("moon", None), ("Moon Harbour 2", "Moon Harbour 3")])
def test_or_not(asked, title):
    assert not rules.is_it(asked, title)


def test_half_watched():
    half = {**FILM, "viewOffset": "2400000"}
    assert rules.half(half, ())["note"] == "50 minutes left." and rules.half(half, ())["title"] == "Moon Harbour"
    part = {"type": "episode", "title": "Fog", "grandparentTitle": "Lighthouse Street", "parentIndex": "1", "index": "3", "duration": "1500000", "viewOffset": "1470000", "contentRating": "TV-PG"}
    assert rules.half(part, ()) == {"title": "Lighthouse Street", "type": "Programme", "note": "Series 1, episode 3, Fog. 1 minute left.", "age": 10, "minutes": 25}
    assert rules.half({**part, "parentIndex": "0"}, ())["note"] == "Fog. 1 minute left."  # a special
    assert rules.half({**half, "duration": ""}, ())["note"] == "Started."
    for not_started in ({**FILM}, {**FILM, "viewOffset": "0"}, {**half, "type": "clip"}, {**half, "type": "show"}):
        assert rules.half(not_started, ()) is None


@pytest.mark.parametrize("its, ok", [
    ({"type": "movie", "agent": "tv.plex.agents.movie", "key": "1"}, True), ({"type": "show", "agent": "tv.plex.agents.series", "key": "2", "hidden": "0"}, True),
    ({"type": "movie", "agent": "com.plexapp.agents.none", "key": "3"}, False), ({"type": "movie", "agent": "tv.plex.agents.none", "key": "3"}, False),  # home videos
    ({"type": "movie", "key": "3"}, False), ({"type": "movie", "agent": "tv.plex.agents.movie", "key": "1", "hidden": "2"}, False), ({"type": "movie", "agent": "tv.plex.agents.movie", "key": "1/../../x"}, False),
    ({"type": "photo", "agent": "x", "key": "4"}, False), ({"type": "artist", "agent": "x", "key": "5"}, False),
])
def test_which_libraries(its, ok):
    assert rules.is_for_watching(its) is ok


@pytest.mark.parametrize("path, ok", [
    ("/library/metadata/7/thumb/1700000000", True), ("/library/metadata/7/thumb", False), ("http://elsewhere.example/x.jpg", False), ("@elsewhere.example/library/metadata/7/thumb/1", False), ("//elsewhere.example/x", False),
    ("/library/metadata/7/thumb/1?url=http://elsewhere.example", False), ("/library/metadata/7/../../thumb/1", False), ("/library/metadata/7/thumb/1\n", False), ("", False), (None, False), ("/photo/:/transcode", False),
])
def test_where_a_poster_may_come_from(path, ok):
    """The sign-in goes with each request, so it's only ever to the server's own posters."""
    assert rules.is_a_poster(path) is ok


def test_whose_it_is():
    on_it = [("0", ""), ("1", "sam"), ("6002", "Ella"), ("6003", " "), ("x", "Pip"), ("6004", "Jo")]
    me, people = rules.who(5001, "Sam", {"sam"}, on_it, "sam@acorn.example")
    assert me == "p-5001" and people == [{"id": "p-5001", "name": "Sam"}, {"id": "p-6002", "name": "Ella"}, {"id": "p-6004", "name": "Jo"}]
    # An ordinary account isn't shown the list, and is only ever itself
    assert rules.who(6002, "Ella", {"ella"}, None, "sam") == ("p-6002", [{"id": "p-6002", "name": "Ella"}])


def test_when_it_cannot_be_told_nobody_is_named():
    on_it = [("1", "sam"), ("6002", "Ella")]
    # Let in as the owner, and signed in as somebody else: whose viewing it shows can't be known
    assert rules.who(6002, "Ella", {"ella"}, on_it, "sam@acorn.example") == (None, [{"id": "p-6002", "name": "Ella"}])
    assert rules.who(None, "", set(), on_it, "sam@acorn.example") == (None, [{"id": "p-6002", "name": "Ella"}])
    assert rules.who(None, "", set(), None, None) == (None, []) and rules.who(5001, "", {""}, [("1", "")], "") == (None, [])
    for odd in (0, -1, True, "5001", 1):  # 1 is whoever owns that server, which isn't one person
        assert rules.who(odd, "Sam", {"sam"}, on_it, "sam")[0] is None
