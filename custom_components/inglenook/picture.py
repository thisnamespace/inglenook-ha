"""The family's week as one still picture, for a TV or a frame that shows pictures.

It's the corkboard: the same information by the same rules as the family's screen, and
drawn here by plain code. Whatever shows it can't be touched, so it holds nothing that
needs a touch, and no timers or recipes.
"""
from __future__ import annotations

import unicodedata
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
_SKY = _FILES / "weather"
_HAND, _MARKER, _PRINT = "reenie-beanie", "covered-by-your-grace", "libre-franklin"
_DISH, _MENU = "playfair-display-italic", "playfair-display"
_INK, _SOFT, _RULE, _BLACK, _GOLD = "#1C2A5E", "#55555A", "#C98A84", "#2B2D31", "#8A6430"
_PINS = ("red", "blue", "yellow", "green", "white")
# How much of each picture is the shadow round the thing itself: across, then down
_ROUND = {"page": (0.0556, 0.0556), "card": (0.0502, 0.075), "sticky": (0.08, 0.08), "photo": (0.08, 0.08), "menu-open": (0.0517, 0.107)}
_PEOPLE = ("#A3215B", "#2D6A2E", "#1D5C94", "#9A4A00", "#6A3FA0", "#0B5F66")
_LEANS = (-1.2, 0.8, -0.6, 1.1, -0.9, 0.7, -1.0)
_EDGE = 120


def draw(board: Mapping[str, Any], photos: Sequence[bytes] = ()) -> bytes:
    """A JPEG that fills a 4K screen. `photos` are pinned ones, the soonest first."""
    from PIL import Image

    if (board.get("look") or {}).get("framed"):
        from . import framed_picture

        return framed_picture.draw(board, photos)
    if board.get("look"):  # it rests under a picture for the season
        from . import season_picture

        return season_picture.draw(board, photos)
    wall = Image.open(_FILES / "cork.webp").convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    days = board["days"]
    who = {name: _PEOPLE[n % len(_PEOPLE)] for n, name in enumerate(_names(days))}
    _pin_up(wall, _heading(days), 130, 80, -0.6, 0)
    wide, gap = 484, 34
    for number, day in enumerate(days):
        left = (WIDTH - 7 * wide - 6 * gap) // 2 + number * (wide + gap)
        _pin_up(wall, _day(day, who, wide, 1010), left, 350 + (number % 2) * 22, _LEANS[number], number)
    # Whatever there is shares the space underneath
    below = [
        _list(each["name"] or "To do", [i["text"] for i in each["items"]], paper)
        for kind, paper in (("chores", "card"), ("shopping", "sticky"))
        for each in board[kind]
        if each["items"]
    ][:3]
    room = 3 if board["has_meals"] else 4
    below += [_photo(raw, pin["title"], pin["day"]) for raw, pin in zip(photos, board["pins"] or [])][: room - len(below)]
    if board["has_meals"]:
        below.append(_menu(days))
    spare = WIDTH - 2 * _EDGE - sum(card.width for card in below)
    left = _EDGE + spare // (len(below) + 1)
    for number, card in enumerate(below):
        _pin_up(wall, card, left, 1465, 0 if card.info["paper"] == "menu-open" else _LEANS[-1 - number], number + 2)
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
    big, small = _font(_MARKER, 128), _font(_HAND, 124)
    middle = 70 + big.getlength("The week ahead") + 60
    card, pen = _card(int(middle + small.getlength(dates)) + 80, 190, "card")
    pen.text((70, 134), "The week ahead", _BLACK, big, "ls")
    pen.text((middle, 132), dates, _INK, small, "ls", stroke_width=1, stroke_fill=_INK)
    return card


def _day(day: Mapping[str, Any], who: Mapping[str, str], wide: int, high: int) -> "Image.Image":
    card, pen = _card(wide, high)
    on, inside = date.fromisoformat(day["date"]), wide - 72
    pen.text((36, 106), f"{on:%a} {on.day}".upper(), _BLACK, _font(_PRINT, 58), "ls")
    sky_on(card, pen, day, wide - 72, 106, 42, _BLACK)  # beside the pin
    pen.line((36, 134, wide - 36, 134), _RULE, 6)
    foot = high - 24
    small, words = _font(_HAND, 68), _font(_HAND, 80)
    top, events = 152, day["events"]
    for number, event in enumerate(events):
        title = _lines(event["title"], words, inside, 2)
        need = 66 * (len(title) + 1) + 24
        more = len(events) - number
        if top + need + (66 if more > 1 else 0) > foot:
            pen.text((36, top + 54), f"and {more} more" if number else f"{more} things on", _SOFT, words, "ls")
            break
        if event["time"]:
            pen.text((36, top + 52), event["time"], _SOFT, small, "ls")
        across = 180 if event["time"] else 36
        for name in event["who"]:  # each in their own colour
            words_fit = _lines(name, small, wide - 32 - across, 1)[0]
            pen.text((across, top + 52), words_fit, who[name], small, "ls", stroke_width=1, stroke_fill=who[name])
            across += small.getlength(f"{words_fit}  ")
            if across > wide - 90:
                break
        for line_number, line in enumerate(title):
            pen.text((36, top + 116 + 66 * line_number), line, _INK, words, "ls", stroke_width=1, stroke_fill=_INK)
        top += need
    return card


def sky_on(paper: "Image.Image", pen: Any, day: Mapping[str, Any], right: int, base: int, size: int, ink: str) -> None:
    """That day's weather, ending at `right`: a small picture, and the warmest it'll be."""
    if not (sky := day.get("sky")):
        return
    from PIL import Image

    words, font = f"{sky['high']}\u00b0", _font(_PRINT, size)
    pen.text((right, base), words, ink, font, "rs")
    side = round(size * 1.65)
    sticker = _weather(sky["picture"]).resize((side, side), Image.Resampling.LANCZOS)
    paper.paste(sticker, (round(right - font.getlength(words) - side - 4), base - round(side * 0.8)), sticker)


def uses_up(day: Mapping[str, Any]) -> str:
    """"Uses Sunday's roast", to go small under a meal."""
    return f"Uses {' and '.join(day['uses'])}" if day.get("uses") else ""


def _menu(days: Sequence[Mapping[str, Any]]) -> "Image.Image":
    """Opened out: tonight on one page, and the days after it on the other."""
    wide, high = 1222, 590
    card, pen = _card(wide, high, "menu-open")
    dark, page = "#2A211B", wide // 2
    left = page // 2
    pen.text((left, 208), "M E N U", dark, _font(_MENU, 74), "ms")
    pen.line((left - 80, 246, left - 22, 246), _GOLD, 3)
    pen.line((left + 22, 246, left + 80, 246), _GOLD, 3)
    pen.ellipse((left - 6, 240, left + 6, 252), _GOLD)
    pen.text((left, 304), "TONIGHT", _GOLD, _font(_PRINT, 28), "ms")
    dish, uses = _font(_DISH, 58), uses_up(days[0])
    tonight = _lines(", ".join(days[0]["meals"]) or "Not planned", dish, page - 170, 2 if uses else 3)
    for number, line in enumerate(tonight):
        pen.text((left, 372 + 62 * number), line, dark, dish, "ms")
    if uses:
        pen.text((left, 372 + 62 * len(tonight) - 12), _lines(uses, _font(_PRINT, 28), page - 170, 1)[0], "#6B5B4C", _font(_PRINT, 28), "ms")
    dish, when = _font(_DISH, 42), _font(_PRINT, 28)
    start, end = page + 88, wide - 88
    for number, day in enumerate(days[1:]):
        base = 128 + 66 * number
        (meal,) = _lines(", ".join(day["meals"]) or "Not planned", dish, 340, 1)
        name = f"{date.fromisoformat(day['date']):%a}"
        pen.text((start, base), meal, dark, dish, "ls")
        pen.text((end, base), name, _GOLD, when, "rs")
        for dot in range(int(start + dish.getlength(meal) + 14), int(end - when.getlength(name) - 14), 9):
            pen.ellipse((dot, base - 4, dot + 2, base - 2), "#8C8072")
    return card


def _list(name: str, found: Sequence[str], paper: str) -> "Image.Image":
    wide, high, room = 700, 570, 5
    card, pen = _card(wide, high, paper)
    hand, size, ink = (_MARKER, 70, _BLACK) if paper == "sticky" else (_HAND, 72, _INK)
    title, words = _font(hand, size + 18), _font(hand, size)
    pen.text((56, 108), _lines(name, title, wide - 112, 1)[0], ink, title, "ls")
    kept = found if len(found) <= room else found[: room - 1]
    lines = [_lines(each, words, wide - 160, 1)[0] for each in kept]
    for number, line in enumerate(lines):
        base = 200 + 82 * number
        if paper == "sticky":
            pen.line((58, base - 24, 88, base - 26), ink, 6)
        else:
            pen.rectangle((56, base - 44, 98, base - 3), outline=ink, width=4)
        pen.text((122, base), line, ink, words, "ls")
    if len(kept) < len(found):
        pen.text((122, 200 + 82 * len(kept)), f"and {len(found) - len(kept)} more", _SOFT, words, "ls")
    return card


def _photo(raw: bytes, title: str, day: str | None) -> "Image.Image":
    from PIL import Image

    with Image.open(BytesIO(raw), formats=("JPEG",)) as photo:
        photo = photo.convert("RGB")
        scale = min(660 / photo.width, 470 / photo.height)
        photo = photo.resize((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))), Image.Resampling.LANCZOS)
    on = date.fromisoformat(day) if day else None
    label = f"{on:%a} {on.day} {on:%b}: {title}" if on else title
    wide = max(photo.width, 600) + 48
    card, pen = _card(wide, photo.height + 120, "photo")
    card.paste(photo, ((wide - photo.width) // 2, 24))
    words = _font(_MARKER, 58)
    pen.text((wide // 2, photo.height + 92), _lines(label, words, wide - 48, 1)[0], _BLACK, words, "ms")
    return card


def _card(wide: int, high: int, paper: str = "page") -> tuple["Image.Image", Any]:
    """What's written, on nothing. The paper goes behind it when it's pinned up."""
    from PIL import Image, ImageDraw

    card = Image.new("RGBA", (wide, high))
    card.info["paper"] = paper
    return card, ImageDraw.Draw(card)


@lru_cache(maxsize=16)
def _real(name: str) -> "Image.Image":
    from PIL import Image

    with Image.open(_FILES / "real" / f"{name}.webp") as picture:
        return picture.convert("RGBA")


@lru_cache(maxsize=8)
def _weather(name: str) -> "Image.Image":
    from PIL import Image

    with Image.open(_SKY / f"{name}.webp") as sticker:
        return sticker.convert("RGBA")


def _pin_up(wall: "Image.Image", card: "Image.Image", left: int, top: int, lean: float, colour: int) -> None:
    """On its own paper, leaning a little, with its own shadow, and a pin in it."""
    from PIL import Image

    paper = card.info["paper"]
    round_x, round_y = (round(part * size) for part, size in zip(_ROUND[paper], card.size))
    sheet = _real(paper).resize((card.width + 2 * round_x, card.height + 2 * round_y), Image.Resampling.LANCZOS)
    sheet.alpha_composite(card, (round_x, round_y))
    leaning = sheet.rotate(lean, Image.Resampling.BICUBIC, expand=True)
    middle = left + card.width // 2
    at = (middle - leaning.width // 2, top + card.height // 2 - leaning.height // 2)
    wall.paste(leaning, at, leaning)
    if paper not in ("sticky", "menu-open"):  # one sticks, and nobody would pin the other
        # Where nothing's written. A leaning card's top edge is a little higher or lower there
        pin = _real(f"pin-{_PINS[colour % len(_PINS)]}")
        across = card.width // 2 if paper == "photo" else card.width - 70
        rise = round((across - card.width / 2) * lean * 0.01745)
        wall.paste(pin, (left + across - pin.width // 2 + 12, top - rise - pin.height // 2 + 6), pin)


@lru_cache(maxsize=32)
def _font(name: str, size: int) -> "ImageFont.FreeTypeFont":
    from PIL import ImageFont

    return ImageFont.truetype(str(_FILES / "fonts" / f"{name}.ttf"), size)


@lru_cache(maxsize=2048)
def _can_write(letter: str) -> bool:
    """These fonts have no emoji, and few letters beyond Latin ones. A missing one would
    be drawn as an empty box, so it's left out."""
    return letter == " " or all(
        bytes(_font(name, 40).getmask(letter)) != bytes(_font(name, 40).getmask("\uffff")) for name in (_HAND, _MARKER, _DISH)
    )


def _plainer(letter: str) -> str:
    """A letter these fonts lack, without its accent if that helps."""
    if _can_write(letter):
        return letter
    bare = {"\u0142": "l", "\u0141": "L", "\u0111": "d", "\u0110": "D"}.get(letter, unicodedata.normalize("NFKD", letter)[:1])
    return bare if bare and _can_write(bare) else ""


def _lines(text: str, font: "ImageFont.FreeTypeFont", wide: float, most: int) -> list[str]:
    """Wrapped to fit, ending in dots if there's too much of it."""
    words = "".join(map(_plainer, text)).split() or (["Something on"] if text.strip() else [])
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
