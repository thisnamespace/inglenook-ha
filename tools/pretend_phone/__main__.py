"""A phone that isn't one, from the command line. README.md beside this says how.

`phone.py` is how a message is written and read. This is what a phone would say, and what a
person would see on it."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

from phone import PATH, HomeSaidNo, NotFromHome, Phone, b64, read_code, when

KEPT = Path.home() / ".inglenook-pretend-phones"
PARTS = ["events", "meals", "chores", "shopping"]


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: Any) -> None:
        return None  # never followed


_WEB = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)  # straight to home, never by way of a proxy


def post(address: str, kind: str, raw: bytes) -> tuple[int, bytes]:
    try:
        with _WEB.open(urllib.request.Request(address + PATH + kind, data=raw, headers={"Content-Type": "application/json"}), timeout=15) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def ask(phone: Phone, kind: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    if not phone.kept:
        raise SystemExit("This pretend phone isn't linked yet. Use `link` first.")
    try:
        return phone.read(kind, *post(phone.kept["home"]["address"], kind, phone.write(kind, body or {})))
    except HomeSaidNo as no:
        if no.why != "counter" or not phone.kept["n"] < no.said["last"] <= phone.kept["n"] + 1000:
            raise
        phone.kept["n"] = no.said["last"]  # catch up, and try once more
        return phone.read(kind, *post(phone.kept["home"]["address"], kind, phone.write(kind, body or {})))


def link(phone: Phone, text: str, name: str, person: str) -> dict[str, Any]:
    code = read_code(text)
    phone.begin(code)
    phone.kept["person"] = person
    try:
        answer = ask(phone, "link", phone.link_body(name))
    except HomeSaidNo as no:
        if no.why == "code_ended":
            raise SystemExit("That code has ended. If you've only just made it, choose No in Home Assistant.") from no
        raise
    # It has opened, and home's signature is right. Only now may a phone say so
    phone.kept["linked"] = True
    phone.save()
    print(f"\n    {name} is linked to {answer['name']}.\n\nPress Submit in Home Assistant, and answer Yes there.", flush=True)
    return answer


# --- what it might say ------------------------------------------------------------------------


def _at(ahead: int, hour: int, long: int = 1) -> dict[str, Any]:
    start = datetime.combine(date.today() + timedelta(days=ahead), datetime.min.time()).astimezone() + timedelta(hours=hour)
    return {"start": when(start.timestamp()), "end": when((start + timedelta(hours=long)).timestamp()), "all_day": False}


def _day(ahead: int) -> str:
    return (date.today() + timedelta(days=ahead)).isoformat()


def _id(what: str, own: str) -> str:
    return sha256(f"inglenook-home-link/1\n{what}\n{own}".encode()).hexdigest()[:32]


def _event(own: str, title: str, *who: str, **at: Any) -> dict[str, Any]:
    return {"id": _id("event", own), "title": title, "who": list(who), **at}


def _line(text: str) -> dict[str, Any]:
    return {"id": text.split(",")[0].casefold(), "at": when(), "text": text, "done": False}


BINS = _id("chore", "bins")


def made_up(person: str, device: str = "") -> dict[str, Any]:
    """A whole fridge, all of it invented. Two people have the same sports day."""
    if person == "Jo":
        return {
            "parts": ["events", "shopping"],
            "events": [_event("jo-1", "Sports day", "Ella", **_at(1, 9, 3)), _event("jo-2", "Book club", "Jo", **_at(1, 19, 2))],
            "shopping": [_line("Milk"), _line("Stamps")],
        }
    return {
        "parts": PARTS,
        "events": [
            _event(device + "1", "Sports day", "Ella", **_at(1, 9, 3)), _event(device + "2", "Dentist", "Sam", **_at(2, 15)),
            _event(device + "3", "Inset day", "Ella", "Pip", all_day=True, start=_day(3), end=_day(4)),
            _event(device + "4", "Flight to Rome", **_at(4, 6)),  # home leaves this out, as the app should have
        ],
        "meals": [{"day": _day(0), "slot": "dinner", "title": "Roast chicken"}, {"day": _day(1), "slot": "dinner", "title": "Chicken pie", "uses": "yesterday's roast"}, {"day": _day(2), "slot": "dinner", "title": "Lentil soup"}],
        "chores": [{"id": BINS, "at": when(), "title": "Bins out", "who": "Ella", "due": _day(0)}, {"id": _id("chore", "plants"), "at": when(), "title": "Water the plants", "due": _day(1)}],
        "shopping": [_line("Milk"), _line("Carrots, 1 kg")],
    }


def news(phone: Phone) -> list[dict[str, Any]]:
    found, more = [], bool(phone.kept) or ask(phone, "changes")
    while more:
        answer = ask(phone, "changes", {"since": phone.kept["since"]})
        found, more, phone.kept["since"] = [*found, *answer["changes"]], answer["more"], answer["last"]
    phone.save()
    return found


def secure(phone: Phone, thing: str, act: str) -> dict[str, Any]:
    """A real phone asks for Face ID before the first of these. This one only says it did."""
    given = ask(phone, "ready", {"thing": thing, "act": act})
    return ask(phone, "secure", {"thing": thing, "act": act, "pass": given["pass"], "checked": "biometric", "checked_at": when()})["results"][0]


# --- the whole story ---------------------------------------------------------------------------


class Story:
    """Two devices for Sam and one for Jo, and what each sees. It carries on past anything that
    isn't switched on, and says so."""

    def __init__(self, keep: Path) -> None:
        self.keep, self.wrong = keep, 0

    def tell(self, words: str, fine: bool = True) -> None:
        self.wrong += not fine
        print(f"{'  ' if fine else '! '}{words}", flush=True)

    def refused(self, what: str, wanted: str, does: Any) -> None:
        """Something home has to say no to."""
        try:
            does()
        except HomeSaidNo as no:
            self.tell(f"{what}: refused ({no.why})", no.why == wanted)
        else:
            self.tell(f"{what}: home LET IT", False)

    def run(self, leave: bool) -> int:
        phones: dict[str, Phone] = {}
        for person, name in (("Sam", "Sam's phone"), ("Sam", "Sam's tablet"), ("Jo", "Jo's phone")):
            print(f"\nIn Home Assistant: Settings, Devices & services, Inglenook, Link a phone. Choose {person}, tick that they're an adult, and copy the text under the square code.")
            phone = Phone(self.keep / f"{name.lower().replace(' ', '-').replace(chr(39), '')}.json")
            link(phone, input(f"Paste it for {name}: "), name, person)
            input("Then press Enter here. ")
            phones[name] = phone
        phone, tablet, jo = phones.values()
        self.fridge(phones)
        self.ticks(phone, tablet, jo)
        self.steps(phone, jo)
        self.house(phone)
        if leave:
            print("\nLeaving")
            for name, each in phones.items():
                ask(each, "leave")
                self.refused(f"{name} has left. Asking for anything now", "not_linked", lambda each=each: ask(each, "changes"))
        else:
            print("\nAll three are still linked. Look at the family screen, tick something off there, then run `changes`.")
        print("\nIt all went as it should." if not self.wrong else f"\n{self.wrong} thing(s) went wrong. They're marked with !")
        return min(self.wrong, 1)

    def fridge(self, phones: dict[str, Phone]) -> None:
        print("\nThe fridge")
        for name, each in phones.items():
            sent = made_up(each.kept["person"], name)
            kept = ask(each, "fridge", sent)["accepted"]
            self.tell(f"{name} sent its fridge. Kept: {kept}", kept["events"] == (3 if each.kept["person"] == "Sam" else 2))
        phone = next(iter(phones.values()))
        raw = phone.write("changes", {"since": 0})
        phone.read("changes", *post(phone.kept["home"]["address"], "changes", raw))
        self.refused("The same message played back", "counter", lambda: phone.read("changes", *post(phone.kept["home"]["address"], "changes", raw)))
        raw = json.loads(phone.write("changes", {}))
        self.refused("One that's been altered on the way", "bad_message", lambda: phone.read("changes", *post(phone.kept["home"]["address"], "changes", json.dumps({**raw, "n": raw["n"] + 1}).encode())))
        self.refused("One written an hour ago", "clock", lambda: phone.read("changes", *post(phone.kept["home"]["address"], "changes", phone.write("changes", {}, t=when(time.time() - 3600)))))
        self.tell("Look at the family screen: Sports day is there once, and so is Milk. The flight isn't")

    def ticks(self, phone: Phone, tablet: Phone, jo: Phone) -> None:
        print("\nTicking things off")
        for each in (phone, tablet, jo):
            news(each)
        input("  On the family screen, tick off Milk and Bins out. Then press Enter here. ")
        for name, each in (("Sam's phone", phone), ("Sam's tablet", tablet), ("Jo's phone", jo)):
            heard = [(x["what"], x["id"]) for x in news(each)]
            self.tell(f"{name} heard: {heard}", ("shopping.tick", "milk") in heard and ("chore.tick", BINS) in heard)
        ask(tablet, "fridge", made_up("Sam", "Sam's tablet") | {"shopping": [{**_line("Milk"), "at": when(time.time() - 600)}], "chores": []})
        self.tell("The tablet sent its old list again. Milk is still ticked off on the screen")

    def steps(self, phone: Phone, jo: Phone) -> None:
        print("\nPassing on steps")
        its = {"v": 1, "mailbox": sha256(when().encode()).hexdigest()[:32], "n": 1, "until": when(time.time() + 3600), "key": b64(bytes(32)), "box": b64(b"home can't open this")}
        ask(phone, "steps", {"put": [its], "for": []})
        self.tell("Sam's phone left one, and Jo's collected it", ask(jo, "steps", {"put": [], "for": [its["mailbox"]]})["found"] == [its])

    def house(self, phone: Phone) -> None:
        print("\nThings at home")
        there = ask(phone, "things")
        if not there["on"]:
            self.tell("Sam's phone may control nothing yet. In Home Assistant, choose \"What it may control\" beside it, then run `things`")
            self.refused("Turning on a lamp all the same", "not_allowed", lambda: ask(phone, "control", {"do": [{"thing": "light.kitchen", "act": "on"}]}))
            return
        rooms = {each["id"]: each["name"] for each in there["rooms"]}
        for thing in there["things"]:
            self.tell(f"{rooms.get(thing.get('room'), 'No room')}: {thing['name']} ({thing['kind']}), {thing['state']}")
        light = next((each for each in there["things"] if each["kind"] == "light"), None)
        if light:
            act = "off" if light["state"].get("on") else "on"
            answer = ask(phone, "control", {"do": [{"thing": light["id"], "act": act}]})["results"][0]
            self.tell(f"Turned {light['name']} {act}: {answer}", answer["ok"])
        lock = next((each for each in there["things"] if each["kind"] == "lock"), None)
        if lock:
            answer = ask(phone, "control", {"do": [{"thing": lock["id"], "act": "unlock"}]})["results"][0]
            self.tell(f"Unlocking {lock['name']} without Face ID: {answer.get('why')}", not answer["ok"] and answer["why"] == "not_allowed")
            answer = secure(phone, lock["id"], "lock")
            self.tell(f"Locking {lock['name']} the proper way: {answer}", answer["ok"])
        for thing in ("camera.hall", "switch.oven", "script.open_everything"):
            self.refused(f"Asking for {thing}", "not_allowed", lambda thing=thing: ask(phone, "ready", {"thing": thing, "act": "open"}))


def main() -> int:
    ways = argparse.ArgumentParser(prog="pretend_phone", description="A phone that isn't one, for trying Inglenook's home link.")
    ways.add_argument("--as", dest="who", default="sams-phone", help="which pretend phone this is. Each has a key file of its own")
    ways.add_argument("--keep", type=Path, default=KEPT, help="where the key files go")
    do = ways.add_subparsers(dest="do", required=True)
    each = do.add_parser("link", help="link with the text of the square code")
    each.add_argument("text")
    each.add_argument("--name", default="A pretend phone")
    each.add_argument("--person", default="Sam", help="Sam or Jo. It decides which made-up week it sends")
    do.add_parser("fridge", help="send a made-up week")
    do.add_parser("changes", help="what's changed at home since last time")
    do.add_parser("things", help="what this phone may control")
    each = do.add_parser("control", help="work a lamp, music, heating, a blind or a scene")
    each.add_argument("thing")
    each.add_argument("act")
    each.add_argument("to", nargs="?")
    each = do.add_parser("secure", help="work a lock, a garage door or the alarm")
    each.add_argument("thing")
    each.add_argument("act")
    each = do.add_parser("sunset", help="turn a lamp on at sunset every day, or with no lamp list what there is")
    each.add_argument("thing", nargs="?")
    do.add_parser("charts", help="the children's sticker charts")
    each = do.add_parser("give", help="give a sticker for a chore, going by the names on the chart")
    each.add_argument("child")
    each.add_argument("chore")
    each.add_argument("sticker", nargs="?", default="rocket")
    do.add_parser("spoken", help="what's been asked aloud since last time")
    each = do.add_parser("visitor", help="keep a room warm, or with no room list which there are")
    each.add_argument("room", nargs="?")
    each.add_argument("temperature", nargs="?", type=float, help="leave it out to say the visit's over")
    each.add_argument("--nights", type=int, default=2)
    each = do.add_parser("logos", help="collect the companies' logos, or get one site's")
    each.add_argument("site", nargs="*")
    do.add_parser("leave", help="unlink this phone")
    each = do.add_parser("family", help="two devices for Sam and one for Jo, and the whole story")
    each.add_argument("--leave", action="store_true", help="unlink all three at the end")
    typed = ways.parse_args()
    if typed.do == "family":
        return Story(typed.keep).run(typed.leave)
    phone = Phone(typed.keep / f"{typed.who}.json")
    show = lambda found: print(json.dumps(found, indent=2, ensure_ascii=False))  # noqa: E731
    if typed.do == "link":
        show(link(phone, typed.text, typed.name, typed.person))
    elif typed.do == "fridge":
        show(ask(phone, "fridge", made_up(phone.kept.get("person", "Sam"), typed.who)))
    elif typed.do == "changes":
        show(news(phone))
    elif typed.do == "things":
        show(ask(phone, "things"))
    elif typed.do == "control":
        show(ask(phone, "control", {"do": [{"thing": typed.thing, "act": typed.act, **({"to": typed.to} if typed.to else {})}]}))
    elif typed.do == "secure":
        show(secure(phone, typed.thing, typed.act))
    elif typed.do == "sunset":
        its = {"id": _id("automation", typed.thing or ""), "when": {"type": "sun", "event": "sunset", "offset": 0, "days": []}, "do": [{"thing": typed.thing, "act": "on"}], "paused": False}
        show(ask(phone, "automations", {"act": "add", "automation": its} if typed.thing else {"act": "list"}))
    elif typed.do == "charts":
        show(ask(phone, "charts")["children"])
    elif typed.do == "give":
        child = next((each["id"] for each in ask(phone, "charts")["children"] if each["name"].casefold() == typed.child.casefold()), typed.child)
        show(ask(phone, "charts", {"once": str(uuid.uuid4()), "do": "give", "child": child, "chore": typed.chore, "sticker": typed.sticker})["result"])
    elif typed.do == "spoken":
        said = ask(phone, "spoken", phone.kept.get("owed", {}))
        show([phone.open_said(each) for each in said["spoken"]])
        phone.kept["owed"] = {"got": [each["id"] for each in said["spoken"]], "forgot": said["forget"]}
        phone.save()
    elif typed.do == "visitor":
        body: dict[str, Any] = {}
        if typed.room:
            stay = {"room": typed.room, "from": _day(0), "until": _day(typed.nights), "temperature": typed.temperature}
            body = {"once": str(uuid.uuid4()), **({"end": typed.room} if typed.temperature is None else {"add": stay})}
        show(ask(phone, "visitors", body))
    elif typed.do == "logos":
        if not typed.site:  # a real app sends a list of its own
            ask(phone, "logos", {"list": [{"id": "example", "site": "example.com"}, {"id": "example-org", "site": "example.org"}]})
        said = ask(phone, "logos", {"find": typed.site} if typed.site else {"from": 0})
        show({**said, "logos": {each["id"]: f"a picture, {len(each['png']) * 3 // 4:,} bytes" for each in said["logos"]}})
    elif typed.do == "leave":
        ask(phone, "leave")
        phone.file.unlink()
        print("Unlinked, and its keys are deleted.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except HomeSaidNo as no:
        sys.exit(f"Home said no: {no.why}")
    except NotFromHome:
        sys.exit("Something answered, but it isn't home. It may be Home Assistant with linked phones switched off.")
    except (OSError, ValueError) as err:
        sys.exit(f"That didn't work: {err}")
