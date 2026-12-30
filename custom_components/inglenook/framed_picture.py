"""The framed board as a still picture, for a TV that shows pictures. Drawn by plain code.

Nobody's hook is on it. A picture stays up after somebody has gone out, and a TV can keep
the ones it's been sent."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import picture, season_picture

if TYPE_CHECKING:
    from PIL import Image

WIDTH, HEIGHT = picture.WIDTH, picture.HEIGHT
_FILES = Path(__file__).parent / "screen"
_SIGN, _PEN, _PRINT = "kaushan-script", picture._MARKER, picture._PRINT
_INK, _SOFT, _WORDS, _PALE = "#26272A", "#55565B", "#2C3A7A", "#F3F1EA"
_RAIL, _HEAD, _FIRST, _SECOND, _BOTTOM = 36, 250, 286, 1347, 2124  # where each row starts
_LABEL, _INSIDE = 92, 32
_MEALS = ("#F2799B", "#F39A4A", "#F4CC45", "#86C56B", "#4FB0A5", "#6FA3DE", "#A98AD6")  # Monday first
_NOTES = ("#F9A8C4", "#FBE36A", "#A9DCF0", "#C9E88E", "#FFC48A")
_LEANS = (-3, 2, -2, 3, -1, 2, -3, 1)

Box = tuple[int, int, int, int]


def draw(board: Mapping[str, Any], photos: Sequence[bytes] = ()) -> bytes:
    """A JPEG that fills a 4K screen."""
    from PIL import Image, ImageDraw

    look, days = board["look"], board["days"]
    wall = _file("cork").convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    pen = ImageDraw.Draw(wall)
    who = {name: picture._PEOPLE[number % len(picture._PEOPLE)] for number, name in enumerate(picture._names(days))}
    jobs, shopping = ([each["text"] for found in board[key] for each in found["items"] or []] for key in ("chores", "shopping"))
    first = [(3.3, lambda box: _week(wall, pen, days, look["days"], who, box))]
    if board["shopping"]:
        first.append((1.0, lambda box: _shopping(wall, pen, shopping, box)))
    if board["has_meals"]:
        first.append((1.15, lambda box: _menu(wall, pen, days, box)))
    second = []
    if board.get("soon"):
        second.append((1.2, lambda box: _soon(wall, pen, board["soon"], box)))
    if board["chores"]:
        second.append((1.75, lambda box: _jobs(wall, pen, jobs, box)))
    if photos and board["pins"]:
        second.append((1.25, lambda box: _photos(wall, pen, photos, board["pins"], box)))
    foot = _BOTTOM if not second else _SECOND - _RAIL
    _row(wall, first, _FIRST, foot)
    if second:
        _row(wall, second, _SECOND, _BOTTOM)
    for top in (0, _HEAD, *((_SECOND - _RAIL,) if second else ()), _BOTTOM):
        _wood(wall, "rail", (0, top, WIDTH, top + _RAIL))
    _head(wall, pen, look["title"], days)
    out = BytesIO()
    wall.save(out, "JPEG", quality=90, subsampling=0)
    return out.getvalue()


def _row(wall: "Image.Image", boxes: Sequence[tuple[float, Any]], top: int, bottom: int) -> None:
    """Boxes side by side, with a post between each."""
    share = (WIDTH - _RAIL * (len(boxes) + 1)) / sum(wide for wide, _ in boxes)
    left = _RAIL
    for wide, drawn in boxes:
        right = left + round(wide * share)
        drawn((left + _INSIDE, top + 26, right - _INSIDE, bottom - 30))
        _wood(wall, "post", (right, top, right + _RAIL, bottom))
        left = right + _RAIL
    _wood(wall, "post", (0, top, _RAIL, bottom))


def _head(wall: "Image.Image", pen: Any, title: str, days: Sequence[Mapping[str, Any]]) -> None:
    font = _font(_SIGN, 104)
    words = picture._lines(title, font, 1500, 1)[0]
    half = round(font.getlength(words)) // 2 + 70
    box = (WIDTH // 2 - half, _RAIL + 24, WIDTH // 2 + half, _HEAD - 22)
    _shadow(wall, box)
    pen.rectangle(box, fill="#7D5330")
    pen.rectangle((box[0] + 22, box[1] + 22, box[2] - 22, box[3] - 22), fill="#FBF8F1")
    pen.text((WIDTH // 2, (box[1] + box[3]) // 2 + 2), words, "#1D1D1F", font, "mm")
    start, end = date.fromisoformat(days[0]["date"]), date.fromisoformat(days[-1]["date"])
    month = "" if start.month == end.month else f" {start:%B}"
    covers = f"{start.day}{month} to {end.day} {end:%B}"
    plain = _font(_PRINT, 56)
    plate = (64, 96, 64 + round(plain.getlength(covers)) + 88, 200)
    _shadow(wall, plate)
    pen.rectangle(plate, fill="#1F1F21")
    pen.text((108, 149), covers, "#FFFFFF", plain, "lm")


def _bay(wall: "Image.Image", pen: Any, name: str, box: Box, dressing: str | None) -> Box:
    """Its label, and the paper under it. Says where the paper is."""
    left, top, right, bottom = box
    _shadow(wall, (left, top, right, top + _LABEL))
    pen.rectangle((left, top, right, top + _LABEL), fill="#1F1F21")
    font, letters = _font(_PRINT, 50), "\u2009".join(name.upper())
    pen.text(((left + right) // 2, top + _LABEL // 2 + 2), letters, "#FFFFFF", font, "mm")
    paper = (left, top + _LABEL + 11, right, bottom)
    if dressing:
        _shadow(wall, paper)
        pen.rectangle(paper, fill="#FBFAF7")
    return paper


def _finish(wall: "Image.Image", paper: Box, pins: Sequence[str], dressing: str) -> None:
    """The pins, and something pretty on the corner. Last, so they're on top."""
    left, top, right, bottom = paper
    for number, colour in enumerate(pins):
        pin = _file(f"real/pin-{colour}").resize((134, 134))
        wall.paste(pin, ((left if number == 0 and len(pins) > 1 else right) - (66 if number == 0 and len(pins) > 1 else 50), top - 72), pin)
    piece = _file(f"framed/{dressing}").resize((112, 112))
    wall.paste(piece, (right - 86, bottom - 96), piece)


def _week(wall: "Image.Image", pen: Any, days: Sequence[Mapping[str, Any]], marks: Mapping[str, Any], who: Mapping[str, str], box: Box) -> None:
    left, top, right, bottom = paper = _bay(wall, pen, "This week", box, "flower")
    wide = (right - left) / 7
    for number, day in enumerate(days):
        at, mark = round(left + number * wide), marks.get(day["date"])
        edge = round(left + (number + 1) * wide)
        if mark or number == 0:
            pen.rectangle((at, top, edge, bottom), fill=season_picture._MARKS[mark["kind"]][0] if mark else "#FFF4CF")
        if number:
            pen.line((at, top, at, bottom), "#D4D0C7", 3)
        _day(wall, pen, day, mark, who, (at + 28, top, edge - 18, bottom - 20))
    _finish(wall, paper, ("red", "yellow"), "flower")


def _day(wall: "Image.Image", pen: Any, day: Mapping[str, Any], mark: Mapping[str, str] | None, who: Mapping[str, str], box: Box) -> None:
    left, top, right, bottom = box
    on, wide = date.fromisoformat(day["date"]), right - left
    pen.text((left, top + 66), f"{on:%a}".upper(), _INK, _font(_PRINT, 46), "ls")
    pen.text((left, top + 136), str(on.day), _INK, _font(_PRINT, 74), "ls", stroke_width=1, stroke_fill=_INK)
    if sky := day.get("sky"):
        sticker = picture._weather(sky["picture"]).resize((84, 84))
        wall.paste(sticker, (right - 84, top + 18), sticker)
        pen.text((right - 40, top + 136), f"{sky['high']}\u00b0", _SOFT, _font(_PRINT, 42), "ms")
    at = top + 164
    if mark:
        for line in picture._lines(mark["name"], _font(_PRINT, 46), wide, 2):
            pen.text((left, at + 40), line, season_picture._MARKS[mark["kind"]][1], _font(_PRINT, 46), "ls", stroke_width=1, stroke_fill=season_picture._MARKS[mark["kind"]][1])
            at += 52
        at += 6
    events = season_picture.besides(day["events"], mark)
    small, words = _font(_PRINT, 39), _font(_PEN, 62)
    for number, event in enumerate(events):
        title = picture._lines(event["title"], words, wide, 2)
        need, more = 50 + 54 * len(title) + 16, len(events) - number
        if at + need + (54 if more > 1 else 0) > bottom:
            pen.text((left, at + 40), f"and {more} more" if number else f"{more} things on", _SOFT, small, "ls")
            return
        time = event["time"] or "All day"
        pen.text((left, at + 38), time, _SOFT, small, "ls")
        if event["who"]:
            across = left + small.getlength(f"{time} ")
            ink = who[event["who"][0]]
            pen.text((across, at + 38), picture._lines(" and ".join(event["who"]), small, right - across, 1)[0], ink, small, "ls", stroke_width=1, stroke_fill=ink)
        for row, line in enumerate(title):
            pen.text((left, at + 92 + 54 * row), line, _INK, words, "ls")
        at += need


def _shopping(wall: "Image.Image", pen: Any, found: Sequence[str], box: Box) -> None:
    left, top, right, bottom = paper = _bay(wall, pen, "Shopping", box, "heart")
    _rows(pen, found, _font(_PEN, 66), _WORDS, (left + 46, top + 24, right - 30, bottom - 20), 76, "All done")
    _finish(wall, paper, ("blue", "green"), "heart")


def _rows(pen: Any, found: Sequence[str], font: Any, ink: str, box: Box, tall: int, none: str) -> None:
    left, top, right, bottom = box
    room = (bottom - top) // tall
    kept = found if len(found) <= room else found[: room - 1]
    for number, words in enumerate(kept or [none]):
        pen.text((left, top + tall * number + round(tall * .72)), picture._lines(words, font, right - left, 1)[0], ink if kept else _SOFT, font, "ls")
    if len(kept) < len(found):
        pen.text((left, top + tall * len(kept) + round(tall * .72)), f"and {len(found) - len(kept)} more", _SOFT, _font(_PRINT, 44), "ls")


def _menu(wall: "Image.Image", pen: Any, days: Sequence[Mapping[str, Any]], box: Box) -> None:
    left, top, right, bottom = paper = _bay(wall, pen, "Meals", box, "hibiscus")
    tall, dish = (bottom - top) / 7, _font(_PEN, 66)
    for number, day in enumerate(days):
        on, at, foot = date.fromisoformat(day["date"]), round(top + number * tall), round(top + (number + 1) * tall)
        if number == 0:
            pen.rectangle((left, at, right, foot), fill="#FFF4CF")
        pen.rectangle((left, at, left + 152, foot), fill=_MEALS[on.weekday()])
        if number:
            pen.line((left + 152, at, right, at), "#DCD8CF", 3)
        pen.text((left + 76, (at + foot) // 2), f"{on:%a}".upper(), _INK, _font(_PRINT, 42), "mm")
        uses = picture.uses_up(day)
        lines = picture._lines(", ".join(day["meals"]) or "Not planned", dish, right - left - 200, 2 if tall > 116 and not uses else 1)
        up = 16 if uses else 0
        for row, line in enumerate(lines):
            pen.text((left + 182, (at + foot) // 2 + 20 - up + 56 * row - 28 * (len(lines) - 1)), line, _INK if day["meals"] else _SOFT, dish, "ls")
        if uses:
            pen.text((left + 182, (at + foot) // 2 + 44), picture._lines(uses, _font(_PRINT, 34), right - left - 200, 1)[0], _SOFT, _font(_PRINT, 34), "ls")
    _finish(wall, paper, ("red",), "hibiscus")


def _soon(wall: "Image.Image", pen: Any, found: Sequence[Mapping[str, Any]], box: Box) -> None:
    left, top, right, bottom = paper = _bay(wall, pen, "Coming up", box, "flower")
    words = _font(_PEN, 64)
    for number, each in enumerate(found[: (bottom - top - 20) // 98]):
        on, base = date.fromisoformat(each["date"]), top + 78 + 98 * number
        pen.text((left + 40, base - 4), f"{on.day} {on:%b}", _SOFT, _font(_PRINT, 40), "ls")
        pen.text((left + 210, base), picture._lines(each["title"], words, right - left - 300, 1)[0], _INK, words, "ls")
        pen.line((left, base + 24, right, base + 24), "#C9D6E6", 3)
    _finish(wall, paper, ("green", "red"), "flower")


def _jobs(wall: "Image.Image", pen: Any, found: Sequence[str], box: Box) -> None:
    from PIL import Image, ImageDraw

    left, top, right, bottom = box
    _shadow(wall, box)
    pen.rectangle(box, fill="#2B2D2E")
    middle = (left + right) // 2
    pen.text((middle, top + 78), "don\u2019t forget", _PALE, _font(_SIGN, 86), "mm")
    wide, high, gap = (460, 238, 48) if len(found) < 4 else (340, 176, 36)  # a few can be bigger
    across = max(1, (right - left - 40) // (wide + gap))
    down = max(1, (bottom - top - 170) // (high + gap))
    room = across * down
    kept = found if len(found) <= room else found[: room - 1]
    if not kept:
        pen.text((middle, (top + bottom) // 2 + 40), "All done", _PALE, _font(_PRINT, 56), "mm")
    cells = [*kept, None] if len(kept) < len(found) else [*kept]  # the last is how many more
    rows = [cells[n:n + across] for n in range(0, len(cells), across)]
    spare = (bottom - top - 150 - len(rows) * high) // (len(rows) + 1)
    line_high = 76 if len(found) < 4 else 56
    words = _font(_PEN, line_high + 2)
    for number, row in enumerate(rows):
        y = top + 140 + spare + number * (high + spare)
        x = middle - (len(row) * wide + (len(row) - 1) * gap) // 2
        for place, text in enumerate(row):
            if text is None:
                pen.text((x + wide // 2, y + high // 2), f"and {len(found) - len(kept)} more", _PALE, _font(_PRINT, 46), "mm")
                continue
            note = Image.new("RGBA", (wide, high), _NOTES[(number * across + place) % len(_NOTES)])
            on_it, lines = ImageDraw.Draw(note), picture._lines(text, words, wide - 40, 2)
            for line_number, line in enumerate(lines):
                on_it.text((wide // 2, high // 2 + 4 + line_high * line_number - line_high // 2 * (len(lines) - 1)), line, _INK, words, "mm")
            note = note.rotate(_LEANS[(number * across + place) % len(_LEANS)], Image.Resampling.BICUBIC, expand=True)
            _shadow(wall, (x + 6, y + 6, x + wide - 6, y + high - 6))
            wall.paste(note, (x - (note.width - wide) // 2, y - (note.height - high) // 2), note)
            x += wide + gap
    star = _file("framed/star").resize((112, 112))
    wall.paste(star, (right - 70, bottom - 86), star)


def _photos(wall: "Image.Image", pen: Any, photos: Sequence[bytes], pins: Sequence[Mapping[str, Any]], box: Box) -> None:
    from PIL import Image

    left, top, right, bottom = _bay(wall, pen, "Photos", box, None)
    cards = [picture._photo(raw, pin["title"], pin["day"]) for raw, pin in zip(photos, pins)][:2]
    room = (right - left - 40 * (len(cards) + 1)) / len(cards)
    x = left
    for number, card in enumerate(cards):
        scale = min(room / card.width, (bottom - top - 60) / card.height)
        print_ = Image.new("RGBA", card.size, "#FFFFFF")
        print_.alpha_composite(card)
        print_ = print_.resize((round(card.width * scale), round(card.height * scale)), Image.Resampling.LANCZOS)
        at, y = round(x + 40 + (room - print_.width) / 2), top + (bottom - top - print_.height) // 2 + 14
        _shadow(wall, (at + 6, y + 6, at + print_.width - 6, y + print_.height - 6))
        leaning = print_.rotate((2, -2)[number], Image.Resampling.BICUBIC, expand=True)
        wall.paste(leaning, (at - (leaning.width - print_.width) // 2, y - (leaning.height - print_.height) // 2), leaning)
        pin = _file(f"real/pin-{('blue', 'yellow')[number]}").resize((134, 134))
        wall.paste(pin, (at + print_.width // 2 - 58, y - 62), pin)
        x += room + 40


def _wood(wall: "Image.Image", kind: str, box: Box) -> None:
    left, top, right, bottom = box
    _shadow(wall, box)
    piece = _file(f"framed/{kind}").convert("RGB")
    piece = piece.resize((piece.width * 3 // 2, _RAIL)) if kind == "rail" else piece.resize((_RAIL, piece.height * 3 // 2))
    wall.paste(piece.crop((0, 0, right - left, bottom - top)), (left, top))


def _shadow(wall: "Image.Image", box: Box) -> None:
    """What something flat drops on what's behind it, down and to the right."""
    from PIL import Image, ImageDraw, ImageFilter

    left, top, right, bottom = box
    around = (max(0, left - 30), max(0, top - 24), min(WIDTH, right + 48), min(HEIGHT, bottom + 56))
    shade = Image.new("L", (around[2] - around[0], around[3] - around[1]))
    ImageDraw.Draw(shade).rectangle((left + 8 - around[0], top + 14 - around[1], right + 8 - around[0], bottom + 14 - around[1]), fill=130)
    wall.paste(Image.new("RGB", shade.size, "#1E1005"), around, shade.filter(ImageFilter.GaussianBlur(12)))


def _file(name: str) -> "Image.Image":
    from PIL import Image

    with Image.open(_FILES / f"{name}.webp") as found:
        return found.convert("RGBA")


def _font(name: str, size: int) -> Any:
    return picture._font(name, size)
