"""A child's picture for a six-ink frame. Everything on it is invented."""
import re
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from custom_components.inglenook import frame_picture
from custom_components.inglenook.frame_picture import INKS, SEEN, THEMES, draw, pack, picture_for, stickers

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
ELLA = {"name": "Ella", "theme": "space", "path": ["rocket"], "goal": 5, "reward": "Swimming", "lamps": True,
        "chores": [{"text": "Teeth", "sticker": "crown"}, {"text": "Feed the cat", "sticker": None}]}


def _colours(raw):
    with Image.open(BytesIO(raw)) as picture:
        assert picture.format == "PNG" and picture.size == (800, 480)
        return {colour for _, colour in picture.convert("RGB").getcolors()}


@pytest.mark.parametrize("theme", THEMES)
def test_only_the_six_inks(theme):
    assert _colours(draw({**ELLA, "theme": theme})) <= set(INKS)
    assert _colours(draw({**ELLA, "theme": theme}, inks=SEEN)) <= set(SEEN)


@pytest.mark.parametrize("odd", [
    {"path": []}, {"path": ["crown"] * 30}, {"path": ["one that has gone"]}, {"theme": "gone"}, {"goal": 1}, {"goal": 99}, {"name": "\U0001f98a\u4e2d"},
    {"name": "Wilhelmina-Rosalind the Third of Somewhere"}, {"reward": ""}, {"reward": "A very long day out at the seaside with everybody"},
    {"chores": []}, {"chores": [{"text": "x" * 300, "sticker": "crown"}] * 9},
])
def test_nothing_odd_breaks_it(odd):
    assert _colours(draw({**ELLA, **odd})) <= set(INKS)


def test_the_marks_for_the_buttons_go_if_they_do_nothing():
    def top(lamps):
        return Image.open(BytesIO(draw({**ELLA, "lamps": lamps}))).convert("RGB").crop((596, 0, 792, 70)).getcolors()

    assert len(top(True)) > 1 and len(top(False)) == 1


@pytest.mark.parametrize("words, kind, name", [
    ("Brush teeth", "chores", "toothbrush"), ("Feed the cat", "chores", "cat-face"), ("Make your bed!", "chores", "bed"), ("Something else", "chores", "glowing-star"),
    ("Swimming with Grandad", "rewards", "ring-buoy"), ("Zoo trip", "rewards", "lion"), ("A surprise", "rewards", "wrapped-gift"), ("", "rewards", "wrapped-gift"),
])
def test_a_picture_goes_with_the_words(words, kind, name):
    assert picture_for(words, kind) == name


def test_the_pack_is_whole_and_fit_for_a_child():
    every = stickers()
    assert len(every) == len(set(every)) > 150
    for kind, names in (("large", every), ("small", every), ("chore", pack()["chores"]), ("reward", pack()["rewards"])):
        size, across = pack()["sizes"][kind], pack()["across"]
        with Image.open(FOLDER / f"frame/{kind}.png") as sheet:
            assert sheet.size == (size * across, -(-len(names) // across) * size)
        for number, name in enumerate(names):
            assert frame_picture._cut(kind, number).getextrema()[0] < len(INKS), name  # there's something there
    unfit = r"knife|gun|pistol|bomb|cigar|beer|wine|cocktail|bottle|sake|skull|coffin|syringe|pill|axe|dagger|sword|slot-|dice|spade-suit|flag"
    assert not [name for name in every if re.search(unfit, name)]
