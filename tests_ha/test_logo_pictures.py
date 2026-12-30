"""What home takes for a company's logo, from a website that could send anything."""
import zlib
from io import BytesIO
from struct import pack
from unittest.mock import patch

import pytest
from PIL import Image

from custom_components.inglenook import logo_rules as rules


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
