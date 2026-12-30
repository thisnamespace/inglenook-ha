"""Where home may go for a company's logo, and what it takes for one. Plain rules, with nothing of
Home Assistant's in them.

A phone says which site. Without these, a phone could use home to reach the router, the cameras
or anything else on its network, so the address is looked at as well as the name. And whatever a
website sends is a stranger's, so a picture is drawn again from its pixels or not used.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from html.parser import HTMLParser
from io import BytesIO
from ipaddress import ip_address, ip_network
from struct import unpack_from
from typing import Any
from urllib.parse import urljoin, urlsplit

MOST_LISTED = 400
MOST_FETCHED = 1024 * 1024  # for one site, the page and all
MOST_DRAWN, _SIDE = 20_000, 128
_LEAST_SIDE, _MOST_SIDE = 16, 1024  # of what's fetched. A few bytes can claim to be enormous
_MOST_NAMED, _LONGEST = 4, 2000

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SITE = re.compile(rf"(?:{_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{1,58}}[a-z0-9])", re.ASCII)
# Names that are only ever somebody's own network, and one that isn't the web
_NOT_THE_WEB = ("local", "localhost", "lan", "home", "corp", "internal", "intranet", "private", "arpa", "invalid", "onion")
# Python counts a few of these as anybody's. Each of the first four has another address inside it
_NOT_PUBLIC = [ip_network(each) for each in ("::/96", "64:ff9b::/96", "2002::/16", "2001::/32", "64:ff9b:1::/48", "fec0::/10", "3fff::/20", "5f00::/16")]


def a_site(said: Any) -> str | None:
    """"www.acorn.example" as "acorn.example". None if it isn't a website's name, and nothing else:
    no address, port, path or name to sign in with."""
    if not isinstance(said, str) or len(said) > 253 or not said.isascii():
        return None
    site = said.lower().removeprefix("www.")
    return site if _SITE.fullmatch(site) and site.rsplit(".", 1)[-1] not in _NOT_THE_WEB else None


def a_list(said: Any) -> list[list[str]]:
    """Each one's id and site, in the phone's order."""
    if not isinstance(said, list) or len(said) > MOST_LISTED:
        raise ValueError
    found: dict[str, str] = {}
    for each in said:
        if isinstance(each, dict) and isinstance(each.get("id"), str) and _ID.fullmatch(each["id"]) and (site := a_site(each.get("site"))):
            found.setdefault(each["id"], site)
    return [[its, site] for its, site in found.items()]


def is_public(address: str) -> bool:
    try:
        found = ip_address(address)
    except ValueError:
        return False
    if not found.is_global or found.is_multicast or getattr(found, "ipv4_mapped", None):
        return False
    return not any(found in each for each in _NOT_PUBLIC if each.version == found.version)


def is_on(url: str, site: str) -> bool:
    """Encrypted, at the usual door, and on that site or a name under it."""
    try:
        at = urlsplit(url)
        host, port = at.hostname or "", at.port
    except ValueError:
        return False
    return at.scheme == "https" and port in (None, 443) and "@" not in at.netloc and a_site(host) is not None and (host == site or host.endswith(f".{site}"))


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link" or len(self.found) > 50:
            return
        said = {name: value or "" for name, value in attrs}
        rel, href = said.get("rel", "").lower().split(), said.get("href", "").strip()
        if not href or len(href) > _LONGEST or "svg" in said.get("type", "") or urlsplit(href).path.endswith(".svg"):
            return
        size = max((int(each) for each in re.findall(r"\d{1,4}", said.get("sizes", ""))), default=0)
        if any(each.startswith("apple-touch-icon") for each in rel):
            self.found.append((min(size or 180, 180) + 1000, href))  # made to be looked at by itself
        elif "icon" in rel:
            self.found.append((min(size or 32, 512), href))


def icons(page: bytes, at: str, site: str) -> list[str]:
    """Where its logo might be, best first. The two usual places are last, for a page that
    doesn't say."""
    links = _Links()
    try:
        links.feed(page.decode("utf-8", "replace"))
    except (ValueError, AssertionError):  # what was found before it went wrong will do
        pass
    out: dict[str, None] = {}
    for _, href in sorted(links.found, key=lambda each: -each[0]):
        try:
            url = urljoin(at, href)
        except ValueError:
            continue
        if is_on(url, site) and len(out) < _MOST_NAMED:
            out[url] = None
    for usual in ("/apple-touch-icon.png", "/favicon.ico"):
        out[urljoin(at, usual)] = None
    return list(out)


def _inside_an_ico(raw: bytes) -> Iterator[tuple[int, int]]:
    """The real size of each picture in an .ico. The file's own list of them can say anything."""
    many = unpack_from("<H", raw, 4)[0]
    for n in range(many):
        size, start = unpack_from("<II", raw, 6 + 16 * n + 8)
        if raw[start : start + 8] == b"\x89PNG\r\n\x1a\n":
            yield unpack_from(">II", raw, start + 16)
        else:
            width, both = unpack_from("<ii", raw, start + 4)  # with its mask under it, so twice as tall
            yield abs(width), abs(both) // 2


def draw(raw: bytes) -> bytes | None:
    """A small PNG made from its pixels, and None if it isn't a picture. Whatever else was in the
    file is lost. Run where it can take its time."""
    from PIL import Image

    if len(raw) > MOST_FETCHED:
        return None
    try:
        if raw[:4] == b"\0\0\1\0" and max(max(each) for each in _inside_an_ico(raw)) > _MOST_SIDE:
            return None
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP", "GIF", "ICO")) as sent:
            if max(sent.size) > _MOST_SIDE or min(sent.size) < _LEAST_SIDE:
                return None
            face = Image.new("RGBA", sent.size)
            face.paste(sent.convert("RGBA"))
        if all(low == high for low, high in face.getextrema()) or face.getchannel("A").getextrema()[1] == 0:
            return None  # one flat colour is somebody's empty picture
        for side in (_SIDE, 96, 64, 48):
            small = face.copy()
            small.thumbnail((side, side), Image.Resampling.LANCZOS)
            for each in (small, small.quantize(128, Image.Quantize.FASTOCTREE).convert("RGBA")):
                out = BytesIO()
                each.save(out, "PNG", optimize=True)
                if out.tell() <= MOST_DRAWN:
                    return out.getvalue()
    except Exception:  # noqa: BLE001  a broken file can fail in any way
        return None
    return None
