"""A child's chores and stickers as one still picture, for a colour e-paper frame.

It has a first name, today's chores, and a path of the stickers they've picked on the way to
a reward. It never says that a chore was missed, and never compares one child with another.

Such a screen has six inks and nothing between them, so everything here is one of the six.
Drawn by plain code, with no Home Assistant and no network.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PIL import Image, ImageFont

WIDTH, HEIGHT = 800, 480
THEMES = ("space", "meadow", "sea")
MOST_CHORES, FEWEST_STICKERS, MOST_STICKERS = 4, 3, 10
_FILES = Path(__file__).parent / "frame"

BLACK, WHITE, RED, YELLOW, BLUE, GREEN = range(6)
INKS = ((0, 0, 0), (255, 255, 255), (255, 0, 0), (255, 255, 0), (0, 0, 255), (0, 255, 0))
# How they look on the real thing, for showing it on a phone
SEEN = ((33, 33, 36), (222, 222, 214), (170, 38, 30), (222, 182, 20), (38, 78, 150), (58, 116, 74))


@lru_cache(maxsize=1)
def pack() -> dict[str, Any]:
    """Which stickers there are, and which picture goes with which words."""
    return json.loads((_FILES / "stickers.json").read_text("utf-8"))


@lru_cache(maxsize=1)
def stickers() -> tuple[str, ...]:
    return tuple(name for names in pack()["groups"].values() for name in names)


def picture_for(words: str, kind: str) -> str:
    """The picture that goes with a chore or a reward, by the words in it."""
    said = set(re.findall(r"[^\W\d_]+", words.casefold()))
    choices: Mapping[str, str] = pack()[kind]
    return next((name for name, by in choices.items() if said & set(by.split())), list(choices)[-1])


@lru_cache(maxsize=8)
def _sheet(name: str) -> "Image.Image":
    from PIL import Image

    with Image.open(_FILES / f"{name}.png") as sheet:
        return sheet.copy()


def _cut(kind: str, number: int) -> "Image.Image":
    size, across = pack()["sizes"][kind], pack()["across"]
    left, top = number % across * size, number // across * size
    return _sheet(kind).crop((left, top, left + size, top + size))


@lru_cache(maxsize=32)
def _font(size: int) -> "ImageFont.FreeTypeFont":
    from PIL import ImageFont

    return ImageFont.truetype(str(_FILES / "fredoka.ttf"), size)


def draw(child: Mapping[str, Any], *, inks: Sequence[tuple[int, int, int]] = INKS) -> bytes:
    """A PNG of exactly six colours. `child` is what frames.py says about one."""
    from PIL import Image, ImageDraw

    theme = child["theme"] if child["theme"] in THEMES else THEMES[0]
    paper = Image.new("P", (WIDTH, HEIGHT))
    paper.paste(_sheet(theme))
    pen = ImageDraw.Draw(paper)
    pen.fontmode = "1"  # no half-shades, since there are no inks for them
    ink, behind = (BLACK, WHITE) if theme == "meadow" else (WHITE, BLUE)

    if not child.get("lamps"):  # its buttons do nothing, so there's nothing under them
        pen.rectangle((596, 0, 792, 70), fill=behind)
    _write(pen, child["name"], 36, 60, 46, ink, 400, middle=False)
    path, goal = child["path"], child["goal"]
    places = _places(goal)
    _dots(pen, [*places, (640, 186)], ink)
    for number, (x, y) in enumerate(places):
        if number < len(path):
            _stick(paper, "small", path[number], x, y)
        else:
            _ring(pen, x, y, 18, behind, ink, 4)

    _ring(pen, 686, 186, 86, YELLOW, BLACK, 5)
    there = len(path) >= goal
    pen.ellipse((636, 118, 736, 218), fill=WHITE)
    _put(paper, _cut("reward", list(pack()["rewards"]).index(picture_for(child["reward"], "rewards"))), 686, 168)
    _write(pen, "You did it!" if there else child["reward"], 686, 246, 21, BLACK, 122)

    chores = child["chores"][:MOST_CHORES]
    gap = WIDTH / max(len(chores), 1)
    for number, chore in enumerate(chores):
        x = round(gap * (number + 0.5))
        _ring(pen, x, 394, 57, WHITE, BLACK, 6)
        if chore["sticker"]:
            _stick(paper, "large", chore["sticker"], x, 388)
        else:
            _put(paper, _cut("chore", list(pack()["chores"]).index(picture_for(chore["text"], "chores"))), x, 394)
        _write(pen, chore["text"], x, 472, 23, BLACK, gap - 14)

    paper.putpalette([part for colour in inks for part in colour])
    out = BytesIO()
    paper.save(out, "PNG", optimize=True)
    return out.getvalue()


def _places(goal: int) -> list[tuple[int, int]]:
    """Where each sticker goes, on a path up towards the reward."""
    goal = max(FEWEST_STICKERS, min(MOST_STICKERS, goal))
    out = []
    for number in range(goal):
        along = number / (goal - 1)
        out.append((round(62 + along * 508), round(292 - 128 * math.sin(along * math.pi * 0.62) - 22 * math.sin(along * math.pi * 2))))
    return out


def _dots(pen: Any, places: Sequence[tuple[int, int]], ink: int) -> None:
    for (ax, ay), (bx, by) in zip(places, places[1:]):
        steps = max(1, round(math.dist((ax, ay), (bx, by)) / 14))
        for step in range(steps):
            x, y = ax + (bx - ax) * step / steps, ay + (by - ay) * step / steps
            pen.ellipse((x - 2, y - 2, x + 2, y + 2), fill=ink)


def _ring(pen: Any, x: int, y: int, size: int, inside: int, edge: int, wide: int) -> None:
    pen.ellipse((x - size, y - size, x + size, y + size), fill=edge)
    size -= wide
    pen.ellipse((x - size, y - size, x + size, y + size), fill=inside)


def _stick(paper: "Image.Image", kind: str, name: str, x: int, y: int) -> None:
    every = stickers()
    # One that has since left the pack still counts, as a star
    _put(paper, _cut(kind, every.index(name if name in every else "glowing-star")), x, y)


def _put(paper: "Image.Image", picture: "Image.Image", x: int, y: int) -> None:
    mask = picture.point(lambda ink: 255 if ink < len(INKS) else 0, "L")
    paper.paste(picture, (x - picture.width // 2, y - picture.height // 2), mask)


def _write(pen: Any, words: str, x: int, y: int, size: int, ink: int, room: float, *, middle: bool = True) -> None:
    """Smaller if it's long, and cut short if that isn't enough."""
    words = "".join(letter for letter in words if _can_write(letter)).strip()
    while size > 15 and _font(size).getlength(words) > room:
        size -= 1
    while len(words) > 1 and _font(size).getlength(words) > room:
        words = words.removesuffix("\u2026")[:-1].rstrip() + "\u2026"
    pen.text((x, y), words, font=_font(size), fill=ink, anchor="ms" if middle else "ls")


@lru_cache(maxsize=1024)
def _can_write(letter: str) -> bool:
    return letter == " " or bytes(_font(40).getmask(letter)) != bytes(_font(40).getmask("\uffff"))
