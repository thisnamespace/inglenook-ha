"""Where home may go for a company's logo, and what it takes for one. Every company is invented."""
import zlib
from io import BytesIO
from struct import pack
from unittest.mock import patch

import pytest
from PIL import Image

from custom_components.inglenook import logo_rules as rules


@pytest.mark.parametrize("said, site", [
    ("acorn.example", "acorn.example"), ("www.acorn.example", "acorn.example"), ("Acorn.Example", "acorn.example"),
    ("harbour-cafe.co.example", "harbour-cafe.co.example"), ("xn--caf-dma.example", "xn--caf-dma.example"),
])
def test_a_site(said, site):
    assert rules.a_site(said) == site


@pytest.mark.parametrize("said", [
    None, 7, "", "acorn", "localhost", "127.0.0.1", "192.168.1.1", "2130706433", "127.1", "0x7f.1", "[::1]", "::1", "acorn.example:8123", "acorn.example/admin",
    "https://acorn.example", "sam@acorn.example", "acorn.example?x", "acorn.example#x", "acorn .example", "acorn.example\n", ".acorn.example", "acorn..example", "acorn.example.",
    "-acorn.example", "acorn-.example", "homeassistant.local", "router.lan", "nas.home", "a.home.arpa", "db.internal", "x.localhost", "a.onion", "x.invalid", "caf\u00e9.example", "\uff41corn.example",
    "a" * 64 + ".example", ".".join(["a" * 60] * 5) + ".example", "www.example.7",
])
def test_not_a_site(said):
    assert rules.a_site(said) is None


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.4.4", "192.168.1.1", "169.254.169.254", "100.64.0.10", "0.0.0.0", "224.0.0.1", "239.255.255.250", "255.255.255.255", "240.0.0.1", "192.0.2.1", "198.18.0.1",
    "::1", "::", "fe80::1", "fe80::1%eth0", "fc00::1", "fd7a:115c:a1e0::1", "ff02::1", "::ffff:192.168.1.1", "::ffff:8.8.8.8", "::192.168.1.1", "64:ff9b::c0a8:101", "64:ff9b::808:808", "64:ff9b:1::1",
    "2002:c0a8:101::1", "2001:0:c0a8:101::1", "2001:db8::1", "3fff::1", "5f00::1", "fec0::1", "not an address", "",
])
def test_home_never_connects_there(address):
    assert not rules.is_public(address)


@pytest.mark.parametrize("address", ["8.8.8.8", "93.184.215.14", "2606:4700::6810:84e5", "2a00:1450:4009:80b::200e"])
def test_a_public_address(address):
    assert rules.is_public(address)


@pytest.mark.parametrize("url", ["https://acorn.example/", "https://www.acorn.example/icon.png", "https://img.cdn.acorn.example/a?b=c", "https://acorn.example:443/", "https://ACORN.example/"])
def test_on_the_site(url):
    assert rules.is_on(url, "acorn.example")


@pytest.mark.parametrize("url", [
    "http://acorn.example/", "https://acorn.example:8443/", "https://notacorn.example/", "https://acorn.example.evil.example/", "https://evil.example/acorn.example", "https://acorn.example@evil.example/",
    "https://sam:x@acorn.example/", "ftp://acorn.example/", "file:///etc/passwd", "https://127.0.0.1/", "https://[::1]/", "//acorn.example/", "/icon.png", "", "https://", "https://acorn.example.local/", "https://a:b:c/",
])
def test_off_the_site(url):
    assert not rules.is_on(url, "acorn.example")


def test_the_icons_a_page_names_best_first():
    page = """<!doctype html><html><head><base href="https://evil.example/">
      <link rel="icon" href="/favicon-16.png" sizes="16x16"><LINK REL='shortcut icon' HREF='/f.ico'>
      <link rel="icon" type="image/svg+xml" href="/a.svg"><link rel="mask-icon" href="/mask.png">
      <link rel="icon" href="/big.png" sizes="192x192"><link href="//img.acorn.example/touch.png?a=1&amp;b=2" rel="apple-touch-icon" sizes="180x180">
      <link rel="apple-touch-icon" href="https://cdn.example/elsewhere.png"><link rel="stylesheet" href="/x.css">
      <link rel="icon" href="data:image/png;base64,AAAA"><link rel="icon"><link rel="icon" href="http://acorn.example/plain.png">"""
    assert rules.icons(page.encode(), "https://www.acorn.example/uk/", "acorn.example") == [
        "https://img.acorn.example/touch.png?a=1&b=2", "https://www.acorn.example/big.png", "https://www.acorn.example/f.ico", "https://www.acorn.example/favicon-16.png",
        "https://www.acorn.example/apple-touch-icon.png", "https://www.acorn.example/favicon.ico",
    ]


@pytest.mark.parametrize("page", [b"", b"\xff\xfe\x00", b"<link rel=icon href='https://[bad'>", b"<" * 100_000, b"<link " * 20_000, b"<link rel=icon href=/a" + b"a" * 5000 + b".png>"])
def test_an_odd_page_still_has_the_usual_two(page):
    assert rules.icons(page, "https://acorn.example/", "acorn.example")[-2:] == ["https://acorn.example/apple-touch-icon.png", "https://acorn.example/favicon.ico"]


def _picture(size=(180, 180), kind="PNG", mode="RGB", **more):
    made = Image.new(mode, size, "white")
    made.paste("#c03020", (size[0] // 4, size[1] // 4, size[0] // 2, size[1] // 2))
    out = BytesIO()
    made.save(out, kind, **more)
    return out.getvalue()


@pytest.mark.parametrize("raw", [_picture(), _picture((64, 64)), _picture((300, 100)), _picture(kind="JPEG"), _picture(kind="WEBP"), _picture(kind="GIF"), _picture((48, 48), "ICO"), _picture((32, 32), "ICO", bitmap_format="bmp")])
def test_a_picture_is_drawn_again_small(raw):
    drawn = rules.draw(raw)
    assert drawn is not None and len(drawn) <= rules.MOST_DRAWN and drawn != raw
    with Image.open(BytesIO(drawn)) as made:
        assert made.format == "PNG" and max(made.size) <= 128 and made.mode == "RGBA" and not made.info


def test_what_was_hidden_in_one_is_lost():
    from PIL.PngImagePlugin import PngInfo

    said = PngInfo()
    said.add_text("where", "home")
    assert b"home" in _picture(pnginfo=said) and b"home" not in rules.draw(_picture(pnginfo=said))
    assert b"<script>" not in rules.draw(_picture() + b"<script>")


def test_a_busy_one_still_fits():
    import random

    noisy = Image.frombytes("RGB", (400, 400), random.Random(1).randbytes(480_000))
    out = BytesIO()
    noisy.save(out, "PNG")
    assert len(rules.draw(out.getvalue())) <= rules.MOST_DRAWN


def _claims_to_be(width, height):
    """A few bytes that would unpack to fill the machine's memory."""
    chunk = lambda name, data: pack(">I", len(data)) + name + data + pack(">I", zlib.crc32(name + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\0" * 1000)) + chunk(b"IEND", b"")


def _icon_file(inside, says=(32, 32)):
    return pack("<HHH", 0, 1, 1) + pack("<BBBBHHII", *says, 0, 0, 1, 32, len(inside), 22) + inside


_BMP = lambda width, height: pack("<IiiHHIIiiII", 40, width, height * 2, 1, 32, 0, 0, 0, 0, 0, 0)  # noqa: E731


@pytest.mark.parametrize("raw", [
    b"", b"not a picture", b"<svg xmlns='http://www.w3.org/2000/svg'><script>x</script></svg>", b"<html>", _picture()[:60], _picture((8, 8)), _claims_to_be(30_000, 30_000), _claims_to_be(4000, 20),
    _picture((3000, 3000)), _icon_file(_picture((3000, 3000))),  # good ones, and far too big
    _icon_file(_claims_to_be(30_000, 30_000)), _icon_file(_BMP(20_000, 20_000)), _icon_file(b""), pack("<HHH", 0, 1, 60_000), _picture(kind="BMP"), _picture(kind="TIFF"), _picture(kind="ICO")[:30],
    (lambda out: (Image.new("RGB", (64, 64), "white").save(out, "PNG"), out.getvalue())[1])(BytesIO()),  # nothing on it
    (lambda out: (Image.new("RGBA", (64, 64)).save(out, "PNG"), out.getvalue())[1])(BytesIO()),
    b"\0" * (rules.MOST_FETCHED + 1),
])
def test_not_a_logo(raw):
    assert rules.draw(raw) is None


def test_one_that_lies_about_its_size_is_never_unpacked():
    with patch("PIL.Image.open") as opened:
        assert rules.draw(_icon_file(_picture((3000, 3000)))) is None
        assert rules.draw(_icon_file(_BMP(9000, 9000))) is None
    opened.assert_not_called()


def test_the_list_a_phone_sends():
    good = [{"id": "acorn", "site": "acorn.example"}, {"id": "harbour", "site": "www.harbour.example"}]
    assert rules.a_list(good) == [["acorn", "acorn.example"], ["harbour", "harbour.example"]]
    # One that can't be used is passed over. Two by one name are one
    assert rules.a_list([*good, {"id": "nas", "site": "nas.local"}, {"id": "", "site": "a.example"}, {"id": "a/../b", "site": "a.example"}, {"id": 7, "site": "a.example"}, "x", {"id": "acorn", "site": "other.example"}]) == rules.a_list(good)
    assert rules.a_list([]) == []
    for wrong in (None, {}, "acorn", [{}] * (rules.MOST_LISTED + 1)):
        with pytest.raises(ValueError):
            rules.a_list(wrong)
