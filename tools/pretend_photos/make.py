"""Fills a new, empty Immich with invented photos: people who don't exist, and pictures drawn here
with a day and a place put in each. For the one in compose.yaml, and never a family's own.

    python3 make.py http://pretend-photos:2283 /config

It leaves /config/pretend_photos.json with the address and a key, for tools/pretend_services. It
only ever works on one that nobody has set up, so it can't touch anybody's photos. Run again, it
does nothing.
"""
import io
import json
import random
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

PLACES = {"Whitby": (54.4858, -0.6206), "Keswick": (54.6013, -3.1347), "Norwich": (52.6309, 1.2974)}
SKY, SEA, SAND, GRASS = "#9fd0ee", "#2f7fa8", "#ecd9a4", "#6fa04d"


def beach(draw, _):
    draw.rectangle((0, 0, 1600, 520), SKY), draw.rectangle((0, 520, 1600, 800), SEA), draw.rectangle((0, 800, 1600, 1200), SAND)
    draw.ellipse((1250, 90, 1430, 270), "#ffe27a")


def boat(draw, chance):
    beach(draw, chance)
    x = chance.randint(300, 900)
    draw.polygon((x, 600, x + 460, 600, x + 380, 710, x + 80, 710), "#c62828"), draw.rectangle((x + 220, 300, x + 232, 600), "#5b4330"), draw.polygon((x + 240, 310, x + 240, 580, x + 430, 580), "white")


def hill(draw, chance):
    draw.rectangle((0, 0, 1600, 1200), SKY)
    for colour, top in (("#8aa7b8", 300), ("#5f8a70", 520), (GRASS, 800)):
        draw.polygon([(0, 1200), *((x, top + chance.randint(0, 220)) for x in range(0, 1601, 200)), (1600, 1200)], colour)


def cake(draw, _):
    draw.rectangle((0, 0, 1600, 1200), "#f3e3d3"), draw.ellipse((350, 760, 1250, 960), "white"), draw.rectangle((470, 520, 1130, 850), "#f6d55c"), draw.rectangle((470, 500, 1130, 580), "#fffaf0")
    for x in range(560, 1100, 120):
        draw.rectangle((x, 380, x + 22, 505), "#e4572e"), draw.ellipse((x - 6, 330, x + 28, 384), "#ffb300")


def garden(draw, chance):
    draw.rectangle((0, 0, 1600, 600), SKY), draw.rectangle((0, 600, 1600, 1200), GRASS)
    for _ in range(40):
        x, y = chance.randint(0, 1560), chance.randint(660, 1160)
        draw.ellipse((x, y, x + 36, y + 36), chance.choice(("#e8486a", "#ffd23f", "white", "#9b5de5")))


def picture(paint, taken, place, chance):
    made = Image.new("RGB", (1600, 1200))
    paint(ImageDraw.Draw(made), chance)
    about = Image.Exif()
    about[0x010F], about[0x0110], about[0x0132] = "Pretend", "Camera", f"{taken:%Y:%m:%d %H:%M:%S}"
    about.get_ifd(0x8769)[0x9003] = f"{taken:%Y:%m:%d %H:%M:%S}"
    if place:
        lat, long = PLACES[place]
        parts = lambda each: (IFDRational(int(each)), IFDRational(int(each * 60 % 60)), IFDRational(round(each * 3600 % 60 * 100), 100))  # noqa: E731
        about.get_ifd(0x8825).update({1: "N" if lat > 0 else "S", 2: parts(abs(lat)), 3: "E" if long > 0 else "W", 4: parts(abs(long))})
    out = io.BytesIO()
    made.save(out, "JPEG", quality=88, exif=about)
    return out.getvalue()


def every_photo(today):
    """name, when, where, what it's of, and which album. Home is Norwich, and there are two weeks away."""
    for n in range(24):
        yield f"IMG_1{n:03}.jpg", today - timedelta(days=20 + 13 * n, hours=n % 5), "Norwich", garden if n % 4 else cake, "Family"
    for n in range(14):
        yield f"IMG_2{n:03}.jpg", today - timedelta(days=130 - n // 4, hours=n % 4), "Whitby", boat if n % 3 else beach, "Family"
    for n in range(12):
        yield f"IMG_3{n:03}.jpg", today - timedelta(days=260 - n // 4, hours=n % 4), "Keswick", hill, "Family"
    yield "IMG_4000.jpg", today - timedelta(days=365), "Whitby", boat, "Family"  # this day last year, near enough
    yield "IMG_4001.jpg", today - timedelta(days=40), None, hill, "Family"
    yield "Screenshot_1.jpg", today - timedelta(days=3), None, garden, "Family"
    yield "IMG_5000.jpg", today - timedelta(days=9), "Keswick", cake, "A surprise"
    yield "IMG_5001.jpg", today - timedelta(days=8), "Norwich", beach, "Only Sam's"


class Library:
    def __init__(self, url):
        self.url, self.token = url.rstrip("/") + "/api/", None

    def ask(self, path, sent=None, how=None, kind="application/json"):
        raw = sent if isinstance(sent, bytes | None) else json.dumps(sent).encode()
        head = {"Accept": "application/json", **({"Content-Type": kind} if raw else {}), **({"Authorization": f"Bearer {self.token}"} if self.token else {})}
        with urllib.request.urlopen(urllib.request.Request(self.url + path, raw, head, method=how), timeout=60) as reply:
            said = reply.read()
        return json.loads(said) if said else None

    def add(self, name, taken, raw):
        edge, when = secrets.token_hex(16), taken.astimezone().isoformat()
        fields = {"deviceAssetId": name, "deviceId": "pretend", "fileCreatedAt": when, "fileModifiedAt": when, "filename": name}
        body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode() for key, value in fields.items())
        body += f'--{edge}\r\nContent-Disposition: form-data; name="assetData"; filename="{name}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + raw + f"\r\n--{edge}--\r\n".encode()
        return self.ask("assets", body, kind=f"multipart/form-data; boundary={edge}")["id"]


def wait_for(what, ready, seconds, every=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if ready():
                return True
        except (OSError, ValueError):  # not up yet
            pass
        time.sleep(every)
    print(f"Gave up waiting for {what}.")
    return False


def make(url, config, every=3):
    left = Path(config) / "pretend_photos.json"
    if left.exists():
        print("The pretend photos are there already.")
        return True
    library = Library(url)
    if not wait_for("the photo library to start", lambda: library.ask("server/ping")["res"] == "pong", 600, every):
        return False
    if library.ask("server/config")["isInitialized"]:
        print("Somebody has set this library up, so it's been left alone.")
        return False
    sam = {"email": "sam@pretend.example", "password": secrets.token_urlsafe(18)}
    library.ask("auth/admin-sign-up", {**sam, "name": "Sam"})
    library.token = library.ask("auth/login", sam)["accessToken"]
    others = {name: library.ask("admin/users", {"email": f"{name.lower()}@pretend.example", "password": secrets.token_urlsafe(18), "name": name, "shouldChangePassword": False})["id"] for name in ("Jo", "Gran")}
    chance, now, albums, ids = random.Random(7), datetime.now().replace(minute=20, second=0, microsecond=0), {}, []
    for name, taken, place, paint, album in every_photo(now):
        its = library.add(name, taken, picture(paint, taken, place, chance))
        albums.setdefault(album, []).append(its)
        ids += [its] if place else []
    print(f"Added {sum(map(len, albums.values()))} invented photos.")
    for name, shared in (("Family", ["Jo"]), ("A surprise", ["Gran"]), ("Only Sam's", [])):
        library.ask("albums", {"albumName": name, "assetIds": albums[name], "albumUsers": [{"userId": others[each], "role": "editor"} for each in shared]})
    wait_for("it to work out where they were taken", lambda: all((library.ask(f"assets/{each}").get("exifInfo") or {}).get("city") for each in ids), 300, every)
    key = library.ask("api-keys", {"name": "The trial's Home Assistant", "permissions": ["all"]})["secret"]
    left.write_text(json.dumps({"url": url, "key": key, "sign_in": sam}))
    print("The pretend photos are ready.")
    return True


if __name__ == "__main__":
    try:
        sys.exit(0 if make(*sys.argv[1:3]) else 1)
    except urllib.error.HTTPError as err:
        sys.exit(f"The photo library said no ({err.code}) to {err.url}: {err.read()[:300]!r}")
