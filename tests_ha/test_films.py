"""Films and programmes, asked for by a phone, through a real Home Assistant, its own integration
for the service and the service's own library. Only the servers are pretend: small ones on this
machine, that answer as a real one does. Every title and person is invented."""
import base64
import logging
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import quoteattr

import plexapi.myplex
import pytest
from homeassistant.config_entries import ConfigEntryState
from PIL import Image
from pretend import linked, pretend  # noqa: F401  (a fixture)
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_day import home  # noqa: F401  (a fixture)
from test_screen import screen  # noqa: F401  (a fixture)

from custom_components.inglenook import ability_rules
from custom_components.inglenook.connectors import films, films_rules
from custom_components.inglenook.connectors.films import ABILITIES, Films
from custom_components.inglenook.link_shared import LINK

TOKEN = "pretend-sign-in-that-nobody-may-see"


def _xml(tag, inside="", /, **attrs):
    return f"<{tag} {' '.join(f'{key}={quoteattr(str(value))}' for key, value in attrs.items() if value is not None)}>{inside}</{tag}>"


def _poster(size=(600, 900), kind="JPEG", noisy=False):
    made = Image.frombytes("RGB", size, random.Random(1).randbytes(size[0] * size[1] * 3)) if noisy else Image.new("RGB", size, "#204060")
    made.paste("#f0c040", (size[0] // 4, size[1] // 4, size[0] // 2, size[1] // 2))
    out = BytesIO()
    made.save(out, kind)
    return out.getvalue()


def film(key, title, rating="gb/PG", minutes=90, genres=("Family",), section="1", **more):
    return {"ratingKey": key, "type": "movie", "title": title, "contentRating": rating, "duration": minutes and minutes * 60_000, "summary": f"All about {title}.", "year": 2001, "thumb": f"/library/metadata/{key}/thumb/1700000000", "librarySectionID": section, "genres": genres, **more}


def show(key, title, rating="TV-G", minutes=25, genres=("Animation",), seen=0, **more):
    return film(key, title, rating, minutes, genres, "2", type="show", leafCount=10, viewedLeafCount=seen, **more)


class Library:
    """A pretend server. It keeps what it was asked, and breaks when it's told to."""

    def __init__(self, name="Attic", owner="sam", owned=True):
        self.name, self.owner, self.owned, self.asked, self.slow, self.drips, self.broken, self.lock = name, owner, owned, [], {}, {}, {}, threading.Lock()
        self.sections = [
            {"key": "1", "type": "movie", "title": "Films", "agent": "tv.plex.agents.movie"}, {"key": "2", "type": "show", "title": "Programmes", "agent": "tv.plex.agents.series"},
            {"key": "3", "type": "movie", "title": "Our videos", "agent": "com.plexapp.agents.none"}, {"key": "4", "type": "artist", "title": "Music", "agent": "tv.plex.agents.music"},
        ]
        self.items, self.going = [], []
        self.accounts = [(0, ""), (1, owner), (6002, "Ella"), (6003, "Pip")]
        self.poster = _poster()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.http.daemon_threads = False  # so that closing waits for them
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()

    def paths(self):
        return [path for path, _, _ in self.asked]

    def _handler(self):
        library = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                at = urlsplit(self.path)
                query = {key: value[0] for key, value in parse_qs(at.query, keep_blank_values=True).items()}
                with library.lock:
                    library.asked.append((at.path, query, {"method": self.command, **self.headers}))
                time.sleep(library.slow.get(at.path, 0))
                status, body = library.broken.get(at.path) or library.answer(at.path, query, self.headers)
                try:
                    self.send_response(status)
                    if status == 302:
                        self.send_header("Location", body)
                        body = ""
                    raw = body if isinstance(body, bytes) else f'<?xml version="1.0" encoding="UTF-8"?>\n{body}'.encode()
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    pieces = library.drips.get(at.path, 1)  # a tenth of a second between them
                    for n in range(pieces):
                        self.wfile.write(raw[len(raw) * n // pieces : len(raw) * (n + 1) // pieces])
                        time.sleep(0.1 if pieces > 1 else 0)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_POST = do_PUT = do_DELETE = do_GET

        return Handler

    def answer(self, path, query, headers):
        if headers.get("X-Plex-Token") != TOKEN:
            return 401, "<html>Unauthorized</html>"
        most = int(headers.get("X-Plex-Container-Size", 10_000))
        if path == "/":
            return 200, _xml("MediaContainer", friendlyName=self.name, machineIdentifier=f"machine-{self.name}", myPlexUsername=f"{self.owner}@acorn.example", version="1.43.0")
        if path == "/accounts":
            if not self.owned:
                return 401, "<html>Unauthorized</html>"
            return 200, _xml("MediaContainer", "".join(_xml("Account", id=its, key=f"/accounts/{its}", name=name) for its, name in self.accounts))
        if path == "/library/sections":
            return 200, _xml("MediaContainer", "".join(_xml("Directory", '<Location id="1" path="/films"/>', **each) for each in self.sections))
        if path.startswith("/library/sections/") and path.endswith("/genre"):
            names = sorted({genre for each in self.items if each["librarySectionID"] == path.split("/")[3] for genre in each["genres"]})
            return 200, _xml("MediaContainer", "".join(_xml("Directory", key=self._genre(name), title=name, type="genre") for name in names))
        if path.startswith("/library/sections/") and path.endswith("/all"):
            there = [each for each in self.items if each["librarySectionID"] == path.split("/")[3] and each["type"] == {"1": "movie", "2": "show"}[query["type"]]]
            if query.get("unwatched") == "1":
                there = [each for each in there if not each.get("viewCount")]
            if "duration<<" in query:
                there = [each for each in there if (each["duration"] or 0) < int(query["duration<<"])]
            if "genre" in query:
                there = [each for each in there if {self._genre(name) for name in each["genres"]} & set(query["genre"].split(","))]
            return 200, self._items(there[:most])  # not at random, which is the worst that a real one would do
        if path == "/hubs/continueWatching/items":
            return 200, self._items(self.going[:most])
        if path == "/hubs/search":  # by near enough, and by who's in it
            words = query["query"].lower().split()
            there = [each for each in self.items if any(word[:4] in each["title"].lower() for word in words) or each.get("actor", "").lower() == query["query"].lower()]
            hubs = [(kind, [each for each in there if each["type"] == kind]) for kind in ("movie", "show", "artist")]
            return 200, _xml("MediaContainer", "".join(_xml("Hub", self._each(some[: int(query.get("limit", 3))]), type=kind, title=kind, size=len(some)) for kind, some in hubs))
        if path == "/photo/:/transcode":
            return (200, self.poster) if films_rules.is_a_poster(query["url"]) else (400, "")
        if path.endswith("/thumb/1700000000"):
            return 200, self.poster
        return 404, "<html>Not Found</html>"

    def _genre(self, name):
        return str(100 + sorted({genre for each in self.items for genre in each["genres"]}).index(name))

    def _each(self, items):
        return "".join(
            _xml("Directory" if each["type"] == "show" else "Video", "".join(_xml("Genre", tag=name) for name in each["genres"]), key=f"/library/metadata/{each['ratingKey']}", **{key: value for key, value in each.items() if key not in ("genres", "actor")})
            for each in items
        )

    def _items(self, items):
        return _xml("MediaContainer", self._each(items), size=len(items), totalSize=len(items))


def _account(url, number=5001, name="sam", title="Sam"):
    """The accounts website, for the integration as it starts. Inglenook never asks it anything."""
    about = _xml("user", '<subscription active="0"/><profile autoSelectAudio="1"/>', id=number, username=name, title=title, email=f"{name}@acorn.example", scrobbleTypes="1", authToken=TOKEN)
    return patch.multiple(plexapi.myplex.MyPlexAccount, key=f"{url}/pretend/user"), about


@pytest.fixture
async def shelf(hass, linked, socket_enabled, monkeypatch):  # noqa: F811
    """A home with the service's own integration set up, for as many servers as are wanted."""
    monkeypatch.setattr("homeassistant.components.plex.PLATFORMS", frozenset())
    monkeypatch.setattr("plexwebsocket.PlexWebsocket.listen", _nothing)
    monkeypatch.setattr("plexapi.gdm.GDM.scan", lambda *_, **__: None)
    made = []

    async def start(*libraries, number=5001, name="sam", title="Sam", picked=None):
        site = Library("Accounts")
        made.extend([site, *libraries])
        where, about = _account(site.url, number, name, title)
        site.broken = {"/pretend/user": (200, about), "/pretend/users": (200, _xml("MediaContainer"))}
        monkeypatch.setattr(plexapi.myplex.MyPlexUser, "key", f"{site.url}/pretend/users")
        entries = []
        with where:
            for its in libraries:
                entry = MockConfigEntry(domain="plex", title=its.name, unique_id=f"machine-{its.name}", options={"media_player": {}}, data={"server": its.name, "server_id": f"machine-{its.name}", "server_config": {"url": its.url, "token": TOKEN, "verify_ssl": True}})
                entry.add_to_hass(hass)
                await hass.config_entries.async_setup(entry.entry_id)
                await hass.async_block_till_done()
                assert entry.state is ConfigEntryState.LOADED
                entries.append(entry)
        it = await linked()
        hass.config_entries.async_update_entry(it.entry, options={**it.entry.options, "services": {"films": [each.entry_id for each in entries] if picked is None else picked}})
        await hass.async_block_till_done()
        phone = await it.phone(kinds=["services"])
        for each in made:
            each.asked.clear()

        async def do(name, start=None, **told):
            said = await phone.ask("do", {"id": name, "v": 1, "with": told, **({"from": start} if start else {})})
            return said["result"]["why"] if "result" in said else said["show"]

        return SimpleNamespace(do=do, phone=phone, entries=entries, it=it, site=site, source=hass.data[LINK].extras._abilities._sources[-1])

    yield start
    for each in made:
        each.close()


async def _nothing(*_):
    return None


def _full(name="Attic", **more):
    its = Library(name, **more)
    its.items = [
        film(11, "Moon Harbour", "gb/PG", 90, ("Family", "Adventure"), viewCount=None), film(12, "The Tin Robot", "gb/U", 70, ("Animation", "Comedy")), film(13, "Night Ferry", "gb/15", 110, ("Horror",), actor="Jo Reed"),
        film(14, "The Garage", "gb/12A", 100, ("Comedy",)), film(15, "Gate Seven", "gb/18", 120, ("Thriller",)), film(16, "Lost Reel", None, 60, ("Comedy",)), film(17, "Old Fog", "NR", 60), film(18, "Paper Boats", "gb/U", None),
        film(19, "Seen It", "gb/U", 60, viewCount=2), film(20, "Pip's birthday", None, 5, (), "3"), show(21, "Lighthouse Street", "TV-Y"), show(22, "Harbour Lights", "TV-MA", 50, ("Drama",)), show(23, "Half Term", "TV-G", seen=3),
    ]
    return its


def _titles(show_):
    return {each["title"] for each in show_[0]["items"]}


# --- what's offered ---------------------------------------------------------------------

async def test_what_a_phone_is_offered(hass, shelf):
    home_ = await shelf(_full())
    said = await home_.phone.ask("abilities", {"from": 0})
    assert [each["id"] for each in said["list"]] == ["watch.pick", "watch.half", "watch.have"] and {(each["does"], each["sort"], each["undo"]) for each in said["list"]} == {("read", "watching", False)}
    assert said["people"] == [{"id": "p-5001", "name": "Sam"}, {"id": "p-6002", "name": "Ella"}, {"id": "p-6003", "name": "Pip"}]
    assert [(each["id"], each["must"]) for each in said["list"][0]["needs"]] == [("age", True), ("minutes", False), ("mood", False)]
    assert await Films.found(hass) == {home_.entries[0].entry_id: "Attic"}


@pytest.mark.parametrize("its", ABILITIES, ids=lambda its: its.id)
def test_each_may_be_offered(its):
    assert ability_rules.may_be_offered(its) and its.does == ability_rules.READ
    assert all(ability_rules._has_its_own(each) and not ability_rules.is_guarded(each) for each in its.say)


async def test_the_list_stays_the_same_while_a_server_is_away(hass, shelf):
    """A phone turns off one that goes, and somebody would have to say yes again."""
    attic = _full()
    home_ = await shelf(attic)
    before = (await home_.phone.ask("abilities"))["list"]
    attic.broken = dict.fromkeys(("/", "/accounts", "/library/sections"), (500, ""))
    assert (await home_.phone.ask("abilities"))["list"] == before
    await hass.config_entries.async_unload(home_.entries[0].entry_id)
    assert (await home_.phone.ask("abilities"))["list"] == before and await home_.do("watch.pick", age="18") == "not_reached"
    await hass.config_entries.async_remove(home_.entries[0].entry_id)
    assert (await home_.phone.ask("abilities"))["list"] == [] and await Films.found(hass) == {}


async def test_inglenook_does_without_the_integration(hass, linked):  # noqa: F811
    assert await Films.found(hass) == {}
    source = Films(hass, None, ["gone"])
    assert await source.abilities() == [] and await source.people() == []
    assert "homeassistant.components.plex" not in open(films.__file__).read() and "plexapi" not in open(films.__file__).read()


# --- what shall we watch ----------------------------------------------------------------

@pytest.mark.parametrize("age, right", [
    (0, {"Lighthouse Street"}), (4, {"Lighthouse Street", "The Tin Robot", "Paper Boats"}), (8, {"Lighthouse Street", "The Tin Robot", "Paper Boats", "Moon Harbour"}),
    (12, {"Lighthouse Street", "The Tin Robot", "Paper Boats", "Moon Harbour", "The Garage"}),
    (17, {"Lighthouse Street", "The Tin Robot", "Paper Boats", "Moon Harbour", "The Garage", "Night Ferry", "Harbour Lights"}),
    (18, {"Lighthouse Street", "The Tin Robot", "Paper Boats", "Moon Harbour", "The Garage", "Night Ferry", "Harbour Lights", "Gate Seven", "Lost Reel", "Old Fog"}),
])
async def test_only_what_suits_the_age(shelf, age, right):
    said = await (await shelf(_full())).do("watch.pick", age=str(age))
    assert _titles(said) == right
    ages = {each["title"]: each.get("age") for each in said[0]["items"]}
    assert all((its is None) == (title in ("Lost Reel", "Old Fog")) for title, its in ages.items()) and all(its <= age for its in ages.values() if its is not None)


async def test_time_and_kind(shelf):
    attic = _full()
    home_ = await shelf(attic)
    assert _titles(await home_.do("watch.pick", age="18", minutes="70")) == {"The Tin Robot", "Lost Reel", "Old Fog", "Lighthouse Street", "Harbour Lights"}
    assert _titles(await home_.do("watch.pick", age="18", mood="funny")) == {"The Tin Robot", "The Garage", "Lost Reel"}
    assert _titles(await home_.do("watch.pick", age="12", mood="funny", minutes="80")) == {"The Tin Robot"}
    assert await home_.do("watch.pick", age="4", mood="scary") == [{"is": "line", "text": "Nothing fits that. Try another kind, or more time."}]
    for told in ({}, {"age": "19"}, {"age": "7", "minutes": "5"}, {"age": "7", "mood": "Comedy"}):
        assert await home_.do("watch.pick", **told) == "needs"


async def test_one_as_a_phone_gets_it(shelf):
    attic = _full()
    attic.items = attic.items[:1]
    home_ = await shelf(attic)
    (listed,) = await home_.do("watch.pick", age="9")
    (its,) = listed["items"]
    picture = its.pop("picture")
    assert not set(picture) & set("+/=")  # base64url with no padding, as the phone reads it
    raw = base64.urlsafe_b64decode(picture + "=" * (-len(picture) % 4))
    assert its == {"id": f"{home_.entries[0].entry_id}-11", "title": "Moon Harbour", "type": "Film", "note": "2001. All about Moon Harbour.", "age": 8, "minutes": 90, "kinds": ["Family", "Adventure"]}
    with Image.open(BytesIO(raw)) as made:
        assert made.format == "JPEG" and max(made.size) == 240 and len(raw) <= 8_500


async def test_a_different_handful_from_all_of_a_long_list(shelf):
    attic = Library()
    attic.items = [film(n, f"Film {n:03}") for n in range(100, 400)]
    home_ = await shelf(attic)
    picks = [frozenset(_titles(await home_.do("watch.pick", age="10"))) for _ in range(4)]
    assert all(len(each) == 12 for each in picks) and len(set(picks)) == 4 and max(max(picks)) > "Film 250"
    assert [query["sort"] for path, query, _ in attic.asked if path.endswith("/all")] == ["random"] * 8


# --- carry on watching ------------------------------------------------------------------

GOING = [
    film(31, "Night Ferry", "gb/15", 100, viewOffset=4_000_000, lastViewedAt=1_700_000_100), film(32, "Seen the end", "gb/U", 100),
    film(33, "Fog", "TV-PG", 25, section="2", type="episode", grandparentTitle="Lighthouse Street", grandparentThumb="/library/metadata/21/thumb/1700000000", parentIndex=1, index=3, viewOffset=600_000, lastViewedAt=1_700_000_200),
    film(34, "Pip's birthday", None, 5, (), "3", viewOffset=60_000), film(35, "From nowhere", section=None, viewOffset=60_000),
]


async def test_what_is_half_watched_says_whose(shelf):
    attic = _full()
    attic.going = GOING
    home_ = await shelf(attic)
    (listed,) = await home_.do("watch.half")
    assert [(each["title"], each["whose"], each["note"]) for each in listed["items"]] == [("Lighthouse Street", "p-5001", "Series 1, episode 3, Fog. 15 minutes left."), ("Night Ferry", "p-5001", "34 minutes left.")]
    assert all(each["picture"] for each in listed["items"])
    attic.going = []
    assert await home_.do("watch.half") == [{"is": "line", "text": "Nothing's half watched."}]


async def test_somebody_who_does_not_own_the_server(shelf):
    """They see only their own, and aren't told who else there is."""
    attic = _full(owned=False)
    attic.going = GOING
    home_ = await shelf(attic, number=6002, name="ella", title="Ella")
    assert (await home_.phone.ask("abilities"))["people"] == [{"id": "p-6002", "name": "Ella"}]
    assert {each["whose"] for each in (await home_.do("watch.half"))[0]["items"]} == {"p-6002"}


async def test_nothing_when_it_cannot_be_told_whose_it_is(shelf):
    attic = _full(owner="jo")  # let in as its owner, but signed in as somebody else
    attic.going = GOING
    home_ = await shelf(attic)
    assert await home_.do("watch.half") == [{"is": "line", "text": "Home can't tell whose viewing this is, so it isn't shown."}]
    assert "/hubs/continueWatching/items" not in attic.paths()
    assert [each["name"] for each in (await home_.phone.ask("abilities"))["people"]] == ["Ella", "Pip"]
    # Nor when the integration never found out who it's signed in as
    attic.owner, attic.accounts = "sam", [(1, "sam")]
    home_.entries[0].runtime_data.server._plex_account = None
    assert (await home_.do("watch.half"))[0]["is"] == "line" and (await home_.phone.ask("abilities"))["people"] == []
    attic.broken["/accounts"] = (500, "")
    assert await home_.do("watch.half") == "not_reached"


async def test_what_was_watched_is_not_said_anywhere_else(shelf):
    attic = _full()
    home_ = await shelf(attic)
    for said in (await home_.do("watch.pick", age="18"), await home_.do("watch.have", title="Seen It")):
        assert all("whose" not in each and "watch" not in each.get("note", "").lower() and "count" not in each for each in said[0]["items"])


# --- have we got it ---------------------------------------------------------------------

async def test_have_we_got_it(shelf):
    home_ = await shelf(_full())
    (listed,) = await home_.do("watch.have", title="tin robot")
    assert [(each["title"], each["place"], each["age"]) for each in listed["items"]] == [("The Tin Robot", "Films", 4)]
    for title in ("The Garage", "Gate Seven", "Seen It", "Moon Harbor"):  # a door is only a word here
        assert len((await home_.do("watch.have", title=title))[0]["items"]) == 1, title
    assert "age" not in (await home_.do("watch.have", title="Old Fog"))[0]["items"][0]
    assert {each["place"] for each in (await home_.do("watch.have", title="harbour"))[0]["items"]} == {"Films", "Programmes"}
    for title in ("Jo Reed", "Moon Landing", "Pip's birthday", "a & b=c?d#e/../f"):  # who's in it, near enough, a home video, and nonsense
        assert await home_.do("watch.have", title=title) == [{"is": "line", "text": f"There isn't one called \u201c{title}\u201d."}]


# --- two servers ------------------------------------------------------------------------

async def test_two_are_joined_and_one_may_be_away(hass, shelf):
    attic, shed = _full(), Library("Shed", owner="jo", owned=False)
    shed.items = [film(11, "Moon Harbour"), film(12, "Sea Dogs", "gb/U", 80)]
    shed.going = [film(12, "Sea Dogs", "gb/U", 80, viewOffset=60_000)]
    home_ = await shelf(attic, shed)
    picked = [each["title"] for each in (await home_.do("watch.pick", age="8"))[0]["items"]]
    assert sorted(picked) == ["Lighthouse Street", "Moon Harbour", "Paper Boats", "Sea Dogs", "The Tin Robot"]  # one Moon Harbour
    assert [each["place"] for each in (await home_.do("watch.have", title="Moon Harbour"))[0]["items"]] == ["Films, Attic", "Films, Shed"]
    assert [each["whose"] for each in (await home_.do("watch.half"))[0]["items"]] == ["p-5001"]  # the same person on both
    shed.broken = {"/library/sections": (500, "")}
    assert "Moon Harbour" in _titles(await home_.do("watch.pick", age="8"))
    more = {"is": "line", "text": "One of your libraries couldn't be reached, so there may be more."}
    assert (await home_.do("watch.have", title="Sea Dogs"))[1:] == [more] == (await home_.do("watch.have", title="Moon Harbour"))[1:]
    await hass.config_entries.async_unload(home_.entries[1].entry_id)
    assert "Moon Harbour" in _titles(await home_.do("watch.pick", age="8"))
    attic.close()
    for name, told in (("watch.pick", {"age": "8"}), ("watch.half", {}), ("watch.have", {"title": "Moon Harbour"})):
        assert await home_.do(name, **told) == "not_reached"


async def test_a_slow_one_does_not_hold_up_the_other(shelf, monkeypatch):
    monkeypatch.setattr(films, "FIND_WITHIN", 0.6)
    attic, shed = _full(), Library("Shed", owner="jo", owned=False)
    shed.items = [film(12, "Sea Dogs", "gb/U", 80)]
    home_ = await shelf(attic, shed)
    shed.slow = {"/library/sections": 1.5}
    began = time.monotonic()
    assert "Moon Harbour" in _titles(await home_.do("watch.pick", age="8"))
    assert time.monotonic() - began < 1.4
    shed.slow, shed.drips = {}, {"/library/sections": 20}  # never silent for long, and never done
    began = time.monotonic()
    assert "Moon Harbour" in _titles(await home_.do("watch.pick", age="8"))
    assert time.monotonic() - began < 1.4
    attic.slow = {"/library/sections/2/all": 1.5}  # one library of its own
    assert "Moon Harbour" in _titles(await home_.do("watch.pick", age="8"))


def test_it_is_all_over_before_the_phone_gives_up():
    from custom_components.inglenook.abilities import ANSWER_WITHIN

    assert films.FIND_WITHIN + 0.2 + films.DRAW_WITHIN + 0.2 < ANSWER_WITHIN and films.PEOPLE_WITHIN < 4


# --- posters ----------------------------------------------------------------------------

async def test_a_poster_that_cannot_be_had_loses_nothing_else(shelf, monkeypatch):
    attic = _full()
    attic.items = attic.items[:2]
    home_ = await shelf(attic)

    async def pictures():
        return ["picture" in each for each in (await home_.do("watch.pick", age="8"))[0]["items"]]

    attic.broken["/photo/:/transcode"] = (500, "")  # so it has the whole one
    assert await pictures() == [True, True]
    for wrong in (b"", b"<html>", _poster()[:200], b"x" * (films_rules.MOST_FETCHED + 1)):
        attic.poster = wrong
        assert await pictures() == [False, False]
    attic.poster, attic.slow = _poster(), {"/photo/:/transcode": 1.0}
    monkeypatch.setattr(films, "DRAW_WITHIN", 0.3)
    assert await pictures() == [False, False]


async def test_no_more_is_read_than_there_is_room_for(hass, shelf):
    home_ = await shelf(_full())
    asking = films._Asking(films._server(home_.entries[0]), 5)
    assert len(await hass.async_add_executor_job(asking.bytes, "/library/sections")) > 100
    with pytest.raises(ValueError):
        await hass.async_add_executor_job(asking.bytes, "/library/sections", 100)


async def test_the_sign_in_goes_nowhere_but_that_server(shelf):
    """An address in what a server sends, or one it sends us on to, would get the sign-in too."""
    attic, thief = _full(), Library("Thief")
    port = thief.url.rsplit(":", 1)[1]
    attic.items = [film(11, "Moon Harbour", thumb=f"@127.0.0.1:{port}/library/metadata/11/thumb/1700000000"), film(12, "The Tin Robot", thumb=f"{thief.url}/library/metadata/11/thumb/1700000000"), film(13, "Sea Dogs")]
    home_ = await shelf(attic, picked=None)
    try:
        attic.broken = dict.fromkeys(("/photo/:/transcode", "/library/metadata/13/thumb/1700000000"), (302, f"{thief.url}/library/metadata/13/thumb/1700000000"))
        assert not any("picture" in each for each in (await home_.do("watch.pick", age="8"))[0]["items"])
        attic.broken["/library/sections"] = (302, f"{thief.url}/library/sections")
        assert await home_.do("watch.pick", age="8") == "not_reached"
        assert thief.asked == []
    finally:
        thief.close()


def test_a_poster_is_drawn_again_small():
    for raw in (_poster(), _poster(kind="PNG"), _poster(kind="WEBP"), _poster((300, 100)), _poster((1000, 1500), noisy=True), _poster((240, 240), noisy=True)):
        drawn = films_rules.draw(raw)
        with Image.open(BytesIO(drawn)) as made:
            assert len(drawn) <= films_rules.MOST_DRAWN and made.format == "JPEG" and max(made.size) == 240
    said = Image.new("RGB", (300, 450), "red")
    out = BytesIO()
    said.save(out, "JPEG", comment=b"at home", exif=b"Exif\0\0MM\0*\0\0\0\x08\0\0at home")
    assert b"at home" in out.getvalue() and b"at home" not in films_rules.draw(out.getvalue())
    assert films_rules.draw(_poster(kind="GIF")) is None and films_rules.draw(_poster((8, 300))) is None and films_rules.draw(_poster((6001, 20))) is None


# --- what it never does -----------------------------------------------------------------

async def test_it_only_reads_and_only_from_the_server(shelf):
    attic = _full()
    attic.going = GOING
    home_ = await shelf(attic)
    await home_.phone.ask("abilities")
    for name, told in (("watch.pick", {"age": "18", "mood": "cartoon"}), ("watch.half", {}), ("watch.have", {"title": "Moon Harbour"})):
        await home_.do(name, **told)
    assert {headers["method"] for _, _, headers in attic.asked} == {"GET"} and home_.site.asked == []
    allowed = {"/accounts", "/library/sections", "/library/sections/1/genre", "/library/sections/2/genre", "/library/sections/1/all", "/library/sections/2/all", "/hubs/continueWatching/items", "/hubs/search", "/photo/:/transcode"}
    assert set(attic.paths()) == allowed  # nothing of the home videos, and nothing fetched twice
    assert all(TOKEN not in str(query) for _, query, _ in attic.asked)


async def test_nothing_private_is_logged_or_kept(shelf, caplog):
    attic = _full()
    attic.going = GOING
    home_ = await shelf(attic)
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    logging.getLogger("plexapi").setLevel(logging.DEBUG)
    try:
        for broken in ({}, {"/hubs/search": (500, "Moon Harbour")}, {"/hubs/search": (200, "<Moon Harbour")}, {"/library/sections": (200, "Moon Harbour")}):
            attic.broken = broken
            for name, told in (("watch.pick", {"age": "18"}), ("watch.half", {}), ("watch.have", {"title": "Moon Harbour"})):
                await home_.do(name, **told)
    finally:
        logging.getLogger("plexapi").setLevel(logging.INFO)
    ours = " ".join(f"{each.getMessage()} {each.exc_text or ''}" for each in caplog.records if each.name.startswith(("custom_components", "plexapi", "homeassistant.components.plex")) or each.levelno >= logging.WARNING)
    assert "ParseError" in ours  # what kind of thing went wrong is said
    for private in ("Moon Harbour", "Night Ferry", "Sam", "Ella", TOKEN, "127.0.0.1"):
        assert private not in ours, private
    assert TOKEN not in caplog.text
    kept = str({key: value for key, value in vars(home_.source).items() if key != "_hass"})
    assert TOKEN not in kept and "Harbour" not in kept
