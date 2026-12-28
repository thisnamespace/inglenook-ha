"""The family's week as one still picture, for a TV or a frame that shows pictures.

It's the corkboard: the same information by the same rules as the family's screen, and
drawn here by plain code. Whatever shows it can't be touched, so it holds nothing that
needs a touch, and no timers or recipes.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PIL import Image, ImageFont

WIDTH, HEIGHT = 3840, 2160
_FILES = Path(__file__).parent / "screen"
_HAND, _MARKER = "patrick-hand", "permanent-marker"
_INK, _SOFT, _RULE, _YELLOW = "#26282B", "#55555A", "#D77A74", "#FBE58A"
_PINS = ("#C8322B", "#2A6FB0", "#E0A400", "#3E8E41", "#7A3FA0")
_PEOPLE = ("#A3215B", "#2D6A2E", "#1D5C94", "#9A4A00", "#6A3FA0", "#0B5F66")
_LEANS = (-1.2, 0.8, -0.6, 1.1, -0.9, 0.7, -1.0)
_EDGE = 120


def draw(board: Mapping[str, Any], photos: Sequence[bytes] = ()) -> bytes:
    """A JPEG that fills a 4K screen. `photos` are pinned ones, the soonest first."""
    from PIL import Image

    wall = Image.open(_FILES / "cork.webp").convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    days = board["days"]
    who = {name: _PEOPLE[n % len(_PEOPLE)] for n, name in enumerate(_names(days))}
    _pin_up(wall, _heading(days), 130, 80, -0.6, 0)
    wide, gap = 484, 34
    for number, day in enumerate(days):
        left = (WIDTH - 7 * wide - 6 * gap) // 2 + number * (wide + gap)
        _pin_up(wall, _day(day, who, wide, 1010, board["has_meals"]), left, 350 + (number % 2) * 22, _LEANS[number], number)
    # Whatever there is shares the space underneath
    below = [
        _list(each["name"] or "To do", [i["text"] for i in each["items"]], paper)
        for kind, paper in (("chores", "#FFFFFF"), ("shopping", _YELLOW))
        for each in board[kind]
        if each["items"]
    ][:3]
    below += [_photo(raw, pin["title"], pin["day"]) for raw, pin in zip(photos, board["pins"] or [])][: 4 - len(below)]
    spare = WIDTH - 2 * _EDGE - sum(card.width for card in below)
    left = _EDGE + spare // (len(below) + 1)
    for number, card in enumerate(below):
        _pin_up(wall, card, left, 1465, _LEANS[-1 - number], number + 2)
        left += card.width + spare // (len(below) + 1)
    out = BytesIO()
    wall.save(out, "JPEG", quality=90, subsampling=0)
    return out.getvalue()


def _names(days: Sequence[Mapping[str, Any]]) -> list[str]:
    """In a fixed order, so nobody changes colour from one day to the next."""
    return sorted({name for day in days for event in day["events"] for name in event["who"]})


def _heading(days: Sequence[Mapping[str, Any]]) -> "Image.Image":
    first, last = date.fromisoformat(days[0]["date"]), date.fromisoformat(days[-1]["date"])
    month = "" if first.month == last.month else f" {first:%B}"
    dates = f"{first.day}{month} to {last.day} {last:%B}"
    big, small = _font(_MARKER, 112), _font(_HAND, 88)
    middle = 70 + big.getlength("The week ahead") + 50
    card, pen = _card(int(middle + small.getlength(dates)) + 70, 180)
    pen.text((70, 128), "The week ahead", _INK, big, "ls")
    pen.text((middle, 128), dates, _SOFT, small, "ls")
    return card


def _day(
    day: Mapping[str, Any], who: Mapping[str, str], wide: int, high: int, has_meals: bool
) -> "Image.Image":
    card, pen = _card(wide, high)
    on, inside = date.fromisoformat(day["date"]), wide - 60
    pen.text((32, 112), f"{on:%a} {on.day}", _INK, _font(_HAND, 84), "ls")
    pen.line((0, 140, wide, 140), _RULE, 4)
    foot = high
    if has_meals:
        meal = _lines(", ".join(day["meals"]) or "Not planned", _font(_HAND, 58), inside, 2)
        foot -= 88 + 62 * len(meal)
        pen.rectangle((0, foot, wide, high), _YELLOW)
        pen.text((32, foot + 58), "Dinner", "#5B4B10", _font(_HAND, 48), "ls")
        for number, line in enumerate(meal):
            pen.text((32, foot + 116 + 62 * number), line, _INK, _font(_HAND, 58), "ls")
    small, words = _font(_HAND, 52), _font(_HAND, 60)
    top, events = 164, day["events"]
    for number, event in enumerate(events):
        title = _lines(event["title"], words, inside, 2)
        need = 62 * (len(title) + 1) + 26
        more = len(events) - number
        if top + need + (62 if more > 1 else 0) > foot:
            pen.text((32, top + 52), f"and {more} more" if number else f"{more} things on", _SOFT, words, "ls")
            break
        if event["time"]:
            pen.text((32, top + 50), event["time"], _SOFT, small, "ls")
        across = 182 if event["time"] else 32
        for name in event["who"]:  # each in their own colour
            words_fit = _lines(name, small, wide - 28 - across, 1)[0]
            pen.text((across, top + 50), words_fit, who[name], small, "ls")
            across += small.getlength(f"{words_fit}  ")
            if across > wide - 90:
                break
        for line_number, line in enumerate(title):
            pen.text((32, top + 112 + 62 * line_number), line, _INK, words, "ls")
        top += need
    return card


def _list(name: str, found: Sequence[str], paper: str) -> "Image.Image":
    wide, high, room = 820, 590, 5
    card, pen = _card(wide, high, paper)
    pen.text((44, 104), _lines(name, _font(_MARKER, 72), wide - 88, 1)[0], _INK, _font(_MARKER, 72), "ls")
    words = _font(_HAND, 66)
    kept = found if len(found) <= room else found[: room - 1]
    lines = [_lines(each, words, wide - 160, 1)[0] for each in kept]
    for number, line in enumerate(lines):
        base = 206 + 84 * number
        pen.ellipse((46, base - 44, 86, base - 4), outline=_SOFT, width=4)
        pen.text((114, base), line, _INK, words, "ls")
    if len(kept) < len(found):
        pen.text((114, 206 + 84 * len(kept)), f"and {len(found) - len(kept)} more", _SOFT, words, "ls")
    return card


def _photo(raw: bytes, title: str, day: str | None) -> "Image.Image":
    from PIL import Image

    with Image.open(BytesIO(raw), formats=("JPEG",)) as photo:
        photo = photo.convert("RGB")
        scale = min(860 / photo.width, 470 / photo.height)
        photo = photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.Resampling.LANCZOS)
    on = date.fromisoformat(day) if day else None
    label = f"{on:%a} {on.day} {on:%b}: {title}" if on else title
    wide = max(photo.width, 640) + 48
    card, pen = _card(wide, photo.height + 120)
    card.paste(photo, ((wide - photo.width) // 2, 24))
    words = _font(_HAND, 58)
    pen.text((wide // 2, photo.height + 92), _lines(label, words, wide - 48, 1)[0], _INK, words, "ms")
    return card


def _card(wide: int, high: int, paper: str = "#FFFFFF") -> tuple["Image.Image", Any]:
    from PIL import Image, ImageDraw

    card = Image.new("RGBA", (wide, high), paper)
    return card, ImageDraw.Draw(card)


def _pin_up(wall: "Image.Image", card: "Image.Image", left: int, top: int, lean: float, colour: int) -> None:
    """Lean it a little, give it a shadow, and put a pin in it."""
    from PIL import Image, ImageDraw, ImageFilter

    middle = left + card.width // 2
    leaning = card.rotate(lean, Image.Resampling.BICUBIC, expand=True)
    edge, small = 48, 4  # the shadow is soft, so it's made small and stretched
    size = (leaning.width + 2 * edge, leaning.height + 2 * edge)
    mask = Image.new("L", size)
    mask.paste(leaning.getchannel("A"), (edge, edge))
    mask = mask.resize((size[0] // small, size[1] // small)).filter(ImageFilter.GaussianBlur(4)).resize(size)
    at = (middle - leaning.width // 2, top)
    wall.paste("#3C1E05", (at[0] - edge, at[1] - edge + 16), mask.point(lambda v: v * 45 // 100))
    wall.paste(leaning, at, leaning)
    pin, big = Image.new("RGBA", (288, 288)), 4
    pen = ImageDraw.Draw(pin)
    pen.ellipse((92, 176, 260, 260), (50, 25, 5, 96))
    pen.ellipse((40, 28, 248, 236), _PINS[colour % len(_PINS)])
    pen.ellipse((88, 60, 144, 116), (255, 255, 255, 170))
    pin = pin.resize((288 // big, 288 // big), Image.Resampling.LANCZOS)
    wall.paste(pin, (middle - 36, top - 30), pin)


@lru_cache(maxsize=32)
def _font(name: str, size: int) -> "ImageFont.FreeTypeFont":
    from PIL import ImageFont

    return ImageFont.truetype(str(_FILES / "fonts" / f"{name}.ttf"), size)


@lru_cache(maxsize=2048)
def _can_write(letter: str) -> bool:
    """These fonts have no emoji, and few letters beyond Latin ones. A missing one would
    be drawn as an empty box, so it's left out."""
    font = _font(_HAND, 40)
    return letter == " " or bytes(font.getmask(letter)) != bytes(font.getmask("\uffff"))


def _lines(text: str, font: "ImageFont.FreeTypeFont", wide: float, most: int) -> list[str]:
    """Wrapped to fit, ending in dots if there's too much of it."""
    words = "".join(c for c in text if _can_write(c)).split() or (["Something on"] if text.strip() else [])
    lines: list[str] = []
    while words:
        line = words.pop(0)
        while words and font.getlength(f"{line} {words[0]}") <= wide:
            line = f"{line} {words.pop(0)}"
        last = len(lines) + 1 == most
        if font.getlength(line) > wide or (last and words):
            while line and font.getlength(f"{line}\u2026") > wide:
                line = line[:-1]
            line = f"{line.rstrip()}\u2026"
        lines.append(line)
        if last:
            break
    return lines or [""]  # whoever asked wants at least one
