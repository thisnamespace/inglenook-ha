"""A child's chores and stickers as one still picture, for a frame on their wall.

It's a chart of the week. Each chore has a space for each day, with its picture faded in it,
until a sticker covers it. Beside it is the present they're saving for, in a ring of beads that
fills up. When they get there, the present fills the middle. A day that's gone without a
sticker is left plain and says nothing of it, and one child is never compared with another.

It's drawn once, in full colour. A colour e-paper frame has six inks and nothing between them,
so for one of those it's then made out of dots of the six. Plain code, with no Home Assistant
and no network.
"""
from __future__ import annotations

import json
import math
import random
import re
from collections.abc import Mapping, Sequence
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PIL import Image, ImageFont

WIDE, HIGH = 1600, 1000
PAPER = (800, 480)
THEMES = ("space", "meadow", "sea")
MOST_CHORES, FEWEST_STICKERS, MOST_STICKERS = 6, 3, 30
_FILES = Path(__file__).parent / "frame"

INKS = ((0, 0, 0), (255, 255, 255), (255, 0, 0), (255, 255, 0), (0, 0, 255), (0, 255, 0))
# Roughly how those really look, which is what the colours have to be matched to
_SEEN = ((33, 33, 36), (222, 222, 214), (170, 38, 30), (222, 182, 20), (38, 78, 150), (58, 116, 74))

_DARK, _CREAM = (38, 34, 60), (255, 253, 247)
_TILTS = (-9, 7, -4, 10, -7, 5)
_CONFETTI = ((236, 72, 72), (250, 190, 40), (70, 150, 240), (80, 190, 110), (240, 120, 180), (255, 255, 255))
_PRESENT = (1388, 356)
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@lru_cache(maxsize=1)
def pack() -> dict[str, Any]:
    """Which stickers there are, and which picture goes with which words."""
    return json.loads((_FILES / "stickers.json").read_text("utf-8"))


@lru_cache(maxsize=1)
def stickers() -> tuple[str, ...]:
    return tuple(name for names in pack()["groups"].values() for name in names)


_OWN: dict[str, Path] = {}  # the family's own stickers, and where each is (own_stickers.py)


def know_own(found: Mapping[str, Path]) -> None:
    _OWN.clear()
    _OWN.update(found)


def is_sticker(name: str) -> bool:
    return name in stickers() or name in _OWN


def picture_for(words: str, kind: str) -> str:
    """The picture that goes with a chore or a present, by the words in it."""
    if kind == "chores":
        for ideas in pack()["ideas"].values():
            if picture := {text.casefold(): name for text, name in ideas.items()}.get(words.casefold()):
                return picture
    said = set(re.findall(r"[^\W\d_]+", words.casefold()))
    choices: Mapping[str, str] = pack()[kind]
    return next((name for name, by in choices.items() if said & set(by.split())), list(choices)[-1])


def draw(child: Mapping[str, Any], *, inks: bool = False, wide: int = WIDE) -> bytes:
    """What frames.py says about one child, as a JPEG in full colour. Or as a PNG of exactly
    six colours, for e-paper."""
    whole = _whole(child, marks=inks)
    out = BytesIO()
    if inks:
        _in_dots(whole).save(out, "PNG", optimize=True)
    else:
        if wide != WIDE:
            whole.thumbnail((wide, wide))
        whole.save(out, "JPEG", quality=88)
    return out.getvalue()


def _whole(child: Mapping[str, Any], *, marks: bool) -> "Image.Image":
    from PIL import ImageDraw

    paper = _file(child["theme"] if child["theme"] in THEMES else THEMES[0]).convert("RGBA")
    path, goal, present = child["path"], child["goal"], child.get("present") or ""
    if len(path) >= goal:
        _party(paper, child, path[:goal])
        _today(paper, child["chores"][:MOST_CHORES], child["today"])
    else:
        _named(paper, child["name"])
        _week(paper, [*child["chores"], *child.get("before", [])][:MOST_CHORES], child["today"])
        _beads(paper, len(path), goal)
        _put(paper, _resized(_file("medal"), 390), *_PRESENT)
        _put(paper, _inside(child, 270), *_PRESENT)
        if present:
            _label(paper, present, _PRESENT[0], _PRESENT[1] + 226, 40, 400)
    if marks and child.get("lamps"):
        _marks(ImageDraw.Draw(paper))
    return paper.convert("RGB")


def _party(paper: "Image.Image", child: Mapping[str, Any], path: Sequence[str]) -> None:
    """They've got there."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    by = random.Random(4)  # the same every time, or the frame would never settle
    bits = Image.new("RGBA", paper.size)
    pen = ImageDraw.Draw(bits)
    for _ in range(90):
        x, y, turn = by.randint(20, WIDE - 20), by.randint(20, 640), by.random() * math.pi
        half, tall = by.choice(((9, 22), (13, 13), (7, 28)))
        cos, sin = math.cos(turn), math.sin(turn)
        pen.polygon([(x + a * cos - b * sin, y + a * sin + b * cos) for a, b in ((-half, -tall), (half, -tall), (half, tall), (-half, tall))], fill=by.choice(_CONFETTI))
    shade = Image.new("RGBA", paper.size, (10, 20, 40, 255))
    shade.putalpha(ImageChops.offset(bits.getchannel("A"), 4, 8).filter(ImageFilter.GaussianBlur(5)).point(lambda v: v * 80 // 255))
    paper.alpha_composite(shade)
    paper.alpha_composite(bits)

    many = len(path) > 10
    size, across, down = (150, 5, 130) if many else (200, 3, 175)
    half = (len(path) + 1) // 2
    for left, some in ((True, path[:half]), (False, path[half:])):
        for number, name in enumerate(some):
            x = 95 + number % across * 450 / (across - 1)
            _put(paper, _sticker(name, size, number), x if left else WIDE - x, 250 + number // across * down + number % 2 * 18)
    middle = WIDE // 2
    _put(paper, _resized(_file("medal"), 560), middle, 395)
    _put(paper, _inside(child, 392), middle, 395)
    _label(paper, f"You did it, {child['name']}!", middle, 108, 84, 820)
    if child.get("present"):
        _label(paper, child["present"], middle, 608, 50, 560)


def _inside(child: Mapping[str, Any], size: int) -> "Image.Image":
    """The present: a photo of the real one, or a picture that goes with its name."""
    from PIL import Image, ImageDraw

    try:
        if child.get("photo"):
            with Image.open(child["photo"]) as photo:
                shot = _resized(photo.convert("RGBA"), size)
            round_ = Image.new("L", (size * 2, size * 2))
            ImageDraw.Draw(round_).ellipse((4, 4, size * 2 - 4, size * 2 - 4), fill=255)
            shot.putalpha(_resized(round_, size))
            return shot
    except OSError:
        pass  # it's gone, and a wrapped present will do
    return _resized(_file(f"things/{picture_for(child.get('present') or '', 'presents')}"), round(size * 0.68))


def _week(paper: "Image.Image", chores: Sequence[Mapping[str, Any]], today: int) -> None:
    """Chores down the side and days across, on a painted board."""
    from PIL import Image, ImageDraw, ImageFilter

    if not chores:
        return
    left, right, top, bottom, side, head = 30, 1168, 158, 962, 226, 62
    row = min(150, (bottom - top - head - 14) / len(chores))
    bottom = round(top + head + 14 + row * len(chores))
    across = (right - left - side - 14) / 7
    size = min(row, across) - 8

    shade = Image.new("RGBA", paper.size)
    ImageDraw.Draw(shade).rounded_rectangle((left + 7, top + 12, right + 7, bottom + 12), 38, fill=(10, 20, 40, 120))
    paper.alpha_composite(shade.filter(ImageFilter.GaussianBlur(12)))
    board = Image.new("RGBA", paper.size)
    pen = ImageDraw.Draw(board)
    pen.rounded_rectangle((left, top, right, bottom), 38, fill=(*_CREAM, 244))
    at = left + side + across * today
    pen.rounded_rectangle((at, top + 8, at + across, bottom - 8), 26, fill=(255, 218, 110, 255))
    for number in range(1, len(chores)):
        y = top + head + row * number
        pen.line((left + 24, y, right - 24, y), fill=(226, 218, 200, 255), width=3)
    for number, day in enumerate(_DAYS):
        pen.text((left + side + across * (number + 0.5), top + 40), day, font=_font(38), fill=_DARK if number == today else (120, 114, 124), anchor="mm")
    paper.alpha_composite(board)

    for down, chore in enumerate(chores):
        middle = top + head + row * (down + 0.5)
        lines, font = _lines(chore["text"], 32, side - 24)
        pitch = font.size * 1.02
        tall = min(row - 14 - pitch * len(lines), 92)
        start = middle - (tall + pitch * len(lines)) / 2
        picture = picture_for(chore["text"], "chores")
        _put(paper, _resized(_file(f"things/{picture}"), round(tall)), left + 14 + side / 2, start + tall / 2)
        pen = ImageDraw.Draw(paper)
        for number, line in enumerate(lines):
            pen.text((left + 14 + side / 2, start + tall + pitch * (number + 0.55)), line, font=font, fill=_DARK, anchor="mm")
        for day, sticker in enumerate(chore["week"]):
            x = left + side + across * (day + 0.5)
            if sticker:
                _put(paper, _sticker(sticker, round(size * 1.12), down + day), x, middle)
                _times(paper, chore, day, x + size * 0.36, middle + size * 0.34)
            elif day >= today and not chore.get("gone"):
                space = _resized(_file(f"spaces/{picture}"), round(size * 0.66))
                _put(paper, space if day == today else _paler(space), x, middle)


def _today(paper: "Image.Image", chores: Sequence[Mapping[str, Any]], today: int) -> None:
    """Only today's, along the bottom, under a present that's been earned."""
    gap = WIDE / max(len(chores), 1)
    few = len(chores) < 5
    size = 1 if few else 0.92
    for number, chore in enumerate(chores):
        x = gap * (number + 0.5)
        _put(paper, _resized(_file("pad"), round(300 * size)), x, 792)
        if sticker := chore["week"][today]:
            _put(paper, _sticker(sticker, round(236 * size), number), x, 784)
            _times(paper, chore, today, x + 78, 850, 40)
        else:
            _put(paper, _resized(_file(f"spaces/{picture_for(chore['text'], 'chores')}"), round(142 * size)), x, 792)
        _label(paper, chore["text"], x, 934, 42 if few else 36, gap - (60 if few else 16))


def _times(paper: "Image.Image", chore: Mapping[str, Any], day: int, x: float, y: float, size: int = 28) -> None:
    """How many times, when it's more than one."""
    from PIL import ImageDraw

    if (many := (chore.get("many") or [0] * 7)[day]) > 1:
        pen, half = ImageDraw.Draw(paper), size * 0.74
        pen.ellipse((x - half, y - half, x + half, y + half), fill=(236, 72, 92), outline=_CREAM, width=4)
        pen.text((x, y), str(many), font=_font(size), fill=_CREAM, anchor="mm")


def _beads(paper: "Image.Image", got: int, goal: int) -> None:
    """One for each sticker it takes, round the present. The first is at the top."""
    from PIL import Image, ImageDraw, ImageFilter

    goal = max(FEWEST_STICKERS, min(MOST_STICKERS, goal))
    far = 186
    size = min(19, math.pi * far / goal - 3)
    shade, beads = Image.new("RGBA", paper.size), Image.new("RGBA", paper.size)
    dark, pen = ImageDraw.Draw(shade), ImageDraw.Draw(beads)
    for number in range(goal):
        turn = math.tau * number / goal - math.pi / 2
        x, y = _PRESENT[0] + far * math.cos(turn), _PRESENT[1] + far * math.sin(turn)
        dark.ellipse((x - size + 2, y - size + 5, x + size + 2, y + size + 5), fill=(10, 20, 40, 130))
        there = number < got
        pen.ellipse((x - size, y - size, x + size, y + size), fill=(250, 184, 28) if there else _CREAM, outline=(196, 124, 8) if there else (190, 182, 168), width=3)
        if there:
            shine = size * 0.3
            pen.ellipse((x - size * 0.5, y - size * 0.55, x - size * 0.5 + shine, y - size * 0.55 + shine), fill=(255, 240, 180))
    paper.alpha_composite(shade.filter(ImageFilter.GaussianBlur(3)))
    paper.alpha_composite(beads)


def _paler(space: "Image.Image") -> "Image.Image":
    """A day still to come."""
    out = space.copy()
    out.putalpha(space.getchannel("A").point(lambda v: v * 55 // 100))
    return out


def _marks(pen: Any) -> None:
    """Under the three buttons on an e-paper frame's top edge: dimmer, brighter, on or off."""
    for x, dab in ((1256, _CREAM), (1380, _CREAM), (1504, (0, 170, 60))):
        pen.rounded_rectangle((x - 30, 28, x + 30, 44), 8, fill=dab, outline=_DARK, width=4)
        pen.ellipse((x - 40, 54, x + 40, 134), fill=_CREAM, outline=_DARK, width=6)
    gold = (250, 190, 20)
    pen.ellipse((1244, 82, 1268, 106), fill=gold, outline=_DARK, width=5)
    for turn in range(8):
        cos, sin = math.cos(turn * math.pi / 4), math.sin(turn * math.pi / 4)
        pen.line((1380 + 21 * cos, 94 + 21 * sin, 1380 + 30 * cos, 94 + 30 * sin), fill=_DARK, width=6)
    pen.ellipse((1365, 79, 1395, 109), fill=gold, outline=_DARK, width=5)
    pen.polygon(((1484, 98), (1494, 72), (1514, 72), (1524, 98)), fill=gold, outline=_DARK, width=5)
    pen.line((1504, 98, 1504, 118), fill=_DARK, width=6)
    pen.line((1490, 118, 1518, 118), fill=_DARK, width=6)


def _named(paper: "Image.Image", name: str) -> None:
    from PIL import Image, ImageDraw, ImageFilter

    words, font = _fitted(name, 92, 900)
    shade = Image.new("RGBA", paper.size)
    ImageDraw.Draw(shade).text((67, 131), words, font=font, fill=(8, 20, 40, 150), anchor="ls", stroke_width=7, stroke_fill=(8, 20, 40, 150))
    paper.alpha_composite(shade.filter(ImageFilter.GaussianBlur(6)))
    ImageDraw.Draw(paper).text((64, 124), words, font=font, fill=_DARK, anchor="ls", stroke_width=8, stroke_fill=_CREAM)


def _label(paper: "Image.Image", words: str, x: float, y: float, size: int, room: float) -> None:
    from PIL import Image, ImageDraw, ImageFilter

    lines, font = _lines(words, size, room - size * 1.1)
    if not lines:
        return
    pitch = font.size * 1.02
    half = (max(map(font.getlength, lines)) + font.size * 1.1) / 2
    tall = font.size * 0.75 + pitch * (len(lines) - 1) / 2
    curve = min(tall, font.size * 0.95)
    left, top = round(x - half) - 16, round(y - tall) - 16
    shade = Image.new("RGBA", (round(half * 2) + 32, round(tall * 2) + 37))
    ImageDraw.Draw(shade).rounded_rectangle((18, 21, half * 2 + 18, tall * 2 + 21), curve, fill=(10, 20, 30, 110))
    paper.alpha_composite(shade.filter(ImageFilter.GaussianBlur(5)), (max(0, left), max(0, top)))
    pen = ImageDraw.Draw(paper)
    pen.rounded_rectangle((x - half, y - tall, x + half, y + tall), curve, fill=_CREAM)
    for number, line in enumerate(lines):
        pen.text((x, y + pitch * (number - (len(lines) - 1) / 2)), line, font=font, fill=_DARK, anchor="mm")


def _lines(words: str, size: int, room: float) -> tuple[list[str], "ImageFont.FreeTypeFont"]:
    """On one line if it goes at close to full size, or on two."""
    words = _writable(words)
    if not words:
        return [], _font(size)
    each = words.split()
    if len(each) > 1 and _font(max(28, size - 4)).getlength(words) > room:
        ways = [(" ".join(each[:cut]), " ".join(each[cut:])) for cut in range(1, len(each))]
        for smaller in range(size - 4, 27, -2):
            wide = lambda way: max(map(_font(smaller).getlength, way))  # noqa: B023, E731
            if wide(best := min(ways, key=wide)) <= room:
                return list(best), _font(smaller)
    line, font = _fitted(words, size, room)
    return [line], font


def _writable(words: str) -> str:
    return "".join(letter for letter in words if _can_write(letter)).strip()


def _fitted(words: str, size: int, room: float) -> tuple[str, "ImageFont.FreeTypeFont"]:
    """Smaller if it's long, and cut short if that isn't enough."""
    words = _writable(words)
    smallest = 28
    while size > smallest and _font(size).getlength(words) > room:
        size -= 2
    while len(words) > 1 and _font(size).getlength(words) > room:
        words = words.removesuffix("\u2026")[:-1].rstrip() + "\u2026"
    return words, _font(size)


def _in_dots(whole: "Image.Image") -> "Image.Image":
    from PIL import Image, ImageEnhance, ImageFilter

    spare = (HIGH - WIDE * PAPER[1] // PAPER[0]) // 2  # it's a little less tall
    small = whole.crop((0, spare, WIDE, HIGH - spare)).resize(PAPER, Image.Resampling.LANCZOS)
    for change, much in ((ImageEnhance.Color, 1.4), (ImageEnhance.Contrast, 1.06), (ImageEnhance.Brightness, 0.93)):
        small = change(small).enhance(much)
    guide = Image.new("P", (1, 1))
    guide.putpalette(_palette(_SEEN))
    dots = small.filter(ImageFilter.UnsharpMask(1.2, 70, 2)).quantize(palette=guide, dither=Image.Dither.FLOYDSTEINBERG)
    dots.putpalette(_palette(INKS))
    return dots


def _palette(colours: Sequence[tuple[int, int, int]]) -> list[int]:
    # Every place is filled, or the spare ones would count as more black
    return [part for number in range(256) for part in colours[number % len(colours)]]


def _sticker(name: str, size: int, number: int) -> "Image.Image":
    if name in _OWN:
        from PIL import Image

        try:
            with Image.open(_OWN[name]) as own:
                return _resized(own.convert("RGBA"), size)
        except OSError:
            pass  # it's gone
    # One that has since left the pack still counts, as a star
    return _resized(_file(f"stickers/{name if name in stickers() else 'glowing-star'}"), size)


def _put(paper: "Image.Image", picture: "Image.Image", x: float, y: float) -> None:
    left, top = round(x - picture.width / 2), round(y - picture.height / 2)
    paper.alpha_composite(picture, (max(0, left), max(0, top)), (max(0, -left), max(0, -top)))


def _resized(picture: "Image.Image", size: int) -> "Image.Image":
    from PIL import Image

    return picture if picture.size == (size, size) else picture.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=24)
def _file(name: str) -> "Image.Image":
    from PIL import Image

    with Image.open(_FILES / f"{name}.webp") as picture:
        return picture.convert("RGBA")


@lru_cache(maxsize=48)
def _font(size: int) -> "ImageFont.FreeTypeFont":
    from PIL import ImageFont

    return ImageFont.truetype(str(_FILES / "fredoka.ttf"), size)


@lru_cache(maxsize=1024)
def _can_write(letter: str) -> bool:
    return letter == " " or bytes(_font(40).getmask(letter)) != bytes(_font(40).getmask("\uffff"))
