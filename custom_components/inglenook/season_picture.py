"""The week as a still picture, under a scene that goes with it. The same board as the
family's screen when it rests that way, for a TV that shows pictures. Drawn by plain code."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import picture

if TYPE_CHECKING:
    from PIL import Image

WIDTH, HEIGHT = picture.WIDTH, picture.HEIGHT
_SCENES = Path(__file__).parent / "screen/seasons"
_INK, _SOFT, _LINE = "#1C3144", "#41566A", "#C9D3DA"
_TALL, _FOOT, _SIDE = 860, 1608, 168  # the scene, where the lists start, and the margin
_BANDS = {"winter": "#DDE8EE", "spring": "#DDEBD6", "easter": "#DDEBD6", "summer": "#F3EBC8", "autumn": "#F1DFC9", "christmas": "#DCE6F1"}
_MARKS = {
    "birthday": ("#FFE0C9", "#9A2610"), "christmas": ("#FBD9D3", "#9A2610"), "easter": ("#FFEFB5", "#7A3500"),
    "new_year": ("#E3DCF5", "#4C2F7A"), "halloween": ("#FFDDBD", "#7A3500"), "bonfire": ("#D9DFF2", "#22377A"), "festival": ("#CFEDE6", "#0B5A52"),
}


def draw(board: Mapping[str, Any], photos: Sequence[bytes] = ()) -> bytes:
    """A JPEG that fills a 4K screen."""
    from PIL import Image, ImageDraw

    look, days = board["look"], board["days"]
    wall = Image.new("RGB", (WIDTH, HEIGHT), "#F8FAFB")
    wall.paste(_scene(look), (0, 0))
    pen = ImageDraw.Draw(wall)
    light = look["scene"] == "christmas"
    _title(wall, look["title"], days, light)
    who = {name: picture._PEOPLE[number % len(picture._PEOPLE)] for number, name in enumerate(picture._names(days))}
    wide = (WIDTH - 2 * _SIDE - 6 * 48) // 7
    for number, day in enumerate(days):
        _day(wall, pen, day, look["days"].get(day["date"]), who, _SIDE + number * (wide + 48), wide, board["has_meals"])
    pen.rectangle((0, _FOOT, WIDTH, HEIGHT), fill="#F6DDD0" if look["party"] else _BANDS[look["scene"]])
    left = _SIDE
    for kind, boxes in (("chores", True), ("shopping", False)):
        for each in board[kind]:
            if each["items"] and left < 2300:
                _list(pen, each["name"] or "To do", [item["text"] for item in each["items"]], left, boxes)
                left += 880
    _photos(wall, pen, photos, board["pins"] or [], left)
    out = BytesIO()
    wall.save(out, "JPEG", quality=90, subsampling=0)
    return out.getvalue()


def _scene(look: Mapping[str, Any]) -> "Image.Image":
    from PIL import Image

    with Image.open(_SCENES / f"{look['scene']}.webp") as scene:
        scene = scene.convert("RGB")
    if look["party"]:
        with Image.open(_SCENES / "birthday.webp") as party:
            party = party.convert("RGBA")
        scene.paste(party, (0, 0), party)
    high = WIDTH * scene.height // scene.width
    spare = round((high - _TALL) * 0.38)  # as the page does
    return scene.resize((WIDTH, high), Image.Resampling.LANCZOS).crop((0, spare, WIDTH, spare + _TALL))


def _title(wall: "Image.Image", title: str, days: Sequence[Mapping[str, Any]], light: bool) -> None:
    from PIL import Image, ImageDraw, ImageFilter

    first, last = date.fromisoformat(days[0]["date"]), date.fromisoformat(days[-1]["date"])
    month = "" if first.month == last.month else f" {first:%B}"
    lines = ((title, 172, 250), (f"{first.day}{month} to {last.day} {last:%B}", 76, 360))
    ink, glow = ("#FFFFFF", (12, 24, 58)) if light else (_INK, (255, 255, 255))
    halo = Image.new("L", wall.size)
    for words, size, base in lines:
        ImageDraw.Draw(halo).text((_SIDE, base), _fit(words, size, 1700), 190, _font(size), "ls", stroke_width=14, stroke_fill=190)
    box = (0, 0, 2100, 480)
    wall.paste(Image.new("RGB", (2100, 480), glow), box, halo.crop(box).filter(ImageFilter.GaussianBlur(26)))
    pen = ImageDraw.Draw(wall)
    for words, size, base in lines:
        pen.text((_SIDE, base), _fit(words, size, 1700), ink, _font(size), "ls")


def _day(wall: "Image.Image", pen: Any, day: Mapping[str, Any], mark: Mapping[str, str] | None, who: Mapping[str, str], left: int, wide: int, meals: bool) -> None:
    on, top, bottom = date.fromisoformat(day["date"]), _TALL + 44, _FOOT - 26
    if mark:
        pen.rounded_rectangle((left - 26, top - 26, left + wide + 26, bottom), 32, fill=_MARKS[mark["kind"]][0])
    pen.rectangle((left, top, left + wide, top + 9), fill=_INK)
    pen.text((left, top + 84), f"{on:%a} {on.day}", _INK, _font(68), "ls")
    picture.sky_on(wall, pen, day, left + wide, top + 84, 52, _INK)
    at, events = top + 112, day["events"]
    if mark:
        for line in picture._lines(mark["name"], _font(54), wide, 2):
            pen.text((left, at + 44), line, _MARKS[mark["kind"]][1], _font(54), "ls")
            at += 60
        at += 8
        events = besides(events, mark)
    foot = bottom - 20
    if meals:
        dish = picture._lines(", ".join(day["meals"]) or "Not planned", _font(50), wide, 2)
        uses = picture.uses_up(day)
        foot -= 58 * len(dish) + 56 + (46 if uses else 0)
        pen.text((left, foot + 48), "Dinner", _SOFT, _font(42), "ls")
        for number, line in enumerate(dish):
            pen.text((left, foot + 104 + 58 * number), line, _INK, _font(50), "ls")
        if uses:
            pen.text((left, foot + 94 + 58 * len(dish)), picture._lines(uses, _font(36), wide, 1)[0], _SOFT, _font(36), "ls")
    words, small = _font(48), _font(44)
    for number, event in enumerate(events):
        title = picture._lines(event["title"], words, wide, 2)
        need, more = 54 * (len(title) + 1) + 18, len(events) - number
        if at + need + (54 if more > 1 else 0) > foot:
            pen.text((left, at + 42), f"and {more} more" if number else f"{more} things on", _SOFT, words, "ls")
            break
        time = event["time"] or "All day"
        pen.text((left, at + 42), time, _SOFT, small, "ls")
        across = left + small.getlength(f"{time}  ")
        if event["who"]:
            names = " and ".join(event["who"])
            pen.text((across, at + 42), picture._lines(names, small, left + wide - across, 1)[0], who[event["who"][0]], small, "ls")
        for row, line in enumerate(title):
            pen.text((left, at + 96 + 54 * row), line, _INK, words, "ls")
        at += need


def besides(events: Sequence[Mapping[str, Any]], mark: Mapping[str, str] | None) -> Sequence[Mapping[str, Any]]:
    """What's on, besides what the day is already named after."""
    if mark and mark["kind"] == "birthday" and mark["name"] != "Birthdays":
        return [each for each in events if each["time"] or "birthday" not in each["title"].casefold()]
    if mark and mark["kind"] == "festival":
        return [each for each in events if each["time"] or each["title"] != mark["name"]]
    return events


def _list(pen: Any, name: str, found: Sequence[str], left: int, boxes: bool) -> None:
    pen.text((left, _FOOT + 108), picture._lines(name, _font(68), 780, 1)[0], _INK, _font(68), "ls")
    kept = found if len(found) <= 5 else found[:4]
    for number, words in enumerate(kept):
        base = _FOOT + 200 + 76 * number
        if boxes:
            pen.rounded_rectangle((left, base - 38, left + 42, base + 4), 6, outline=_INK, width=5)
        pen.text((left + (68 if boxes else 0), base), picture._lines(words, _font(54), 700, 1)[0], _INK, _font(54), "ls")
    if len(kept) < len(found):
        pen.text((left, _FOOT + 200 + 76 * len(kept)), f"and {len(found) - len(kept)} more", _SOFT, _font(54), "ls")


def _photos(wall: "Image.Image", pen: Any, photos: Sequence[bytes], pins: Sequence[Mapping[str, Any]], left: int) -> None:
    from PIL import Image

    for raw, pin in zip(photos, pins):
        with Image.open(BytesIO(raw), formats=("JPEG",)) as photo:
            photo = photo.convert("RGB")
        photo.thumbnail((700, 400), Image.Resampling.LANCZOS)
        if left + photo.width + 24 > WIDTH - _SIDE:
            return
        pen.rectangle((left, _FOOT + 44, left + photo.width + 24, _FOOT + 68 + photo.height), fill="#FFFFFF", outline=_LINE, width=2)
        wall.paste(photo, (left + 12, _FOOT + 56))
        on = date.fromisoformat(pin["day"]) if pin["day"] else None
        label = f"{on:%a} {on.day} {on:%b}: {pin['title']}" if on else pin["title"]
        pen.text((left, _FOOT + 122 + photo.height), picture._lines(label, _font(44), max(photo.width, 420), 1)[0], _INK, _font(44), "ls")
        left += max(photo.width, 420) + 90


def _fit(words: str, size: int, room: int) -> str:
    return picture._lines(words, _font(size), room, 1)[0]


def _font(size: int) -> Any:
    return picture._font(picture._PRINT, size)
