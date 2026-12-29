"""A child's picture, for a six-ink frame and for an ordinary screen. Everything on it is
invented."""
import re
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from custom_components.inglenook.frame_picture import INKS, MOST_STICKERS, THEMES, _lines, draw, pack, picture_for, stickers

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"
ELLA = {"name": "Ella", "theme": "space", "path": ["rocket"], "goal": 5, "present": "Space stickers", "photo": None, "lamps": True,
        "today": 1, "chores": [{"text": "Teeth", "week": ["fox", "crown", *[None] * 5]}, {"text": "Feed the cat", "week": [None] * 7}]}


def _opened(raw):
    return Image.open(BytesIO(raw)).convert("RGB")


def _colours(raw):
    picture = _opened(raw)
    assert picture.size == (800, 480)
    return {colour for _, colour in picture.getcolors()}


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("path", [["crown"], ["crown"] * 5])
def test_only_the_six_inks_on_paper_and_all_of_them_on_a_screen(theme, path):
    assert _colours(draw({**ELLA, "theme": theme, "path": path}, inks=True)) <= set(INKS)
    screen = _opened(draw({**ELLA, "theme": theme, "path": path}))
    assert screen.size == (1600, 1000) and screen.getcolors(5000) is None


@pytest.mark.parametrize("odd", [
    {"path": []}, {"path": ["crown"] * 40}, {"path": ["one that has gone"]}, {"theme": "gone"}, {"goal": 1}, {"goal": 99}, {"name": "\U0001f98a\u4e2d"},
    {"name": "Wilhelmina-Rosalind the Third of Somewhere"}, {"present": None}, {"present": "A very long day out at the seaside with everybody"},
    {"chores": []}, {"chores": [{"text": "x" * 300, "week": ["crown"] * 7}] * 9}, {"photo": Path("/nowhere/x.jpg")}, {"today": 0}, {"today": 6}, {"before": [{"text": "Bath time", "week": ["crown", *[None] * 6], "gone": True}] * 9}, {"path": ["crown"] * 30, "goal": 30, "present": None},
])
def test_nothing_odd_breaks_it(odd):
    assert _colours(draw({**ELLA, **odd}, inks=True)) <= set(INKS)


def test_a_file_that_isnt_a_photo_shows_a_wrapped_present(tmp_path):
    (tmp_path / "x.jpg").write_bytes(b"nonsense")
    assert draw({**ELLA, "photo": tmp_path / "x.jpg"}) == draw(ELLA)


def test_the_same_child_is_drawn_the_same_every_time():
    for path in (["crown"], ["crown"] * 5):
        assert draw({**ELLA, "path": path}) == draw({**ELLA, "path": path})


def test_the_marks_for_the_buttons_are_for_paper_and_go_if_they_do_nothing():
    plain, marked = (_opened(draw({**ELLA, "lamps": lamps}, inks=True)).crop((610, 0, 800, 60)) for lamps in (False, True))
    assert plain.tobytes() != marked.tobytes()
    assert draw(ELLA) == draw({**ELLA, "lamps": False})  # a screen has real buttons there


def _board(**more):
    return _opened(draw({**ELLA, **more})).crop((30, 158, 1168, 520))


def _cell(picture, day, row=0):
    """The middle of one space on the board, with two chores on it."""
    x, y = 226 + 128 * day, 62 + 142 * row
    return picture.crop((x + 24, y + 24, x + 104, y + 118))


def test_a_day_gone_by_without_a_sticker_is_plain():
    """No cross and no gap marked out, so it never points at what wasn't done."""
    board = _board(chores=[{"text": "Teeth", "week": [None] * 7}] * 2, today=3)
    many = [len(_cell(board, day).getcolors(8000) or range(8000)) for day in range(7)]
    assert max(many[:3]) < 40 < min(many[3:])


def test_what_was_swapped_out_keeps_its_stickers_and_asks_for_nothing():
    gone = {"text": "Bath time", "week": ["fox", *[None] * 6], "gone": True}
    chores = [{"text": "Teeth", "week": [None] * 7}]
    board = _board(chores=chores, before=[gone], today=1)
    assert len(_cell(board, 0, 1).getcolors(8000) or range(8000)) > 200 and len(_cell(board, 5, 1).getcolors(8000)) < 40


@pytest.mark.parametrize("goal", (3, 10, 30))
def test_the_beads_fill_up(goal):
    gold = [sum(r > 230 and 160 < g < 210 and b < 60 for r, g, b in _opened(draw({**ELLA, "goal": goal, "path": ["crown"] * got})).crop((1180, 150, 1600, 560)).get_flattened_data()) for got in range(goal)]
    assert gold == sorted(gold) and len(set(gold)) == goal


@pytest.mark.parametrize("words, kind, name", [
    ("Brush teeth", "chores", "toothbrush"), ("Feed the cat", "chores", "cat-face"), ("Make your bed!", "chores", "bed"), ("Something else", "chores", "glowing-star"),
    ("Bed on time", "chores", "crescent-moon"), ("Use the big toilet", "chores", "toilet"), ("Gentle hands", "chores", "waving-hand"), ("Have a bath", "chores", "bathtub"), ("PJs", "chores", "last-quarter-moon-face"), ("Swimming with Grandad", "presents", "ring-buoy"), ("Zoo trip", "presents", "lion"), ("A surprise", "presents", "wrapped-gift"), ("", "presents", "wrapped-gift"),
])
def test_a_picture_goes_with_the_words(words, kind, name):
    assert picture_for(words, kind) == name


def test_the_pack_is_whole_and_fit_for_a_child():
    every, things = stickers(), pack()["things"]
    assert len(every) == len(set(every)) > 150 and {*pack()["chores"], *pack()["presents"]} == set(things)
    for kind, names in (("stickers", every), ("things", things)):
        assert {each.stem for each in (FOLDER / "frame" / kind).iterdir()} == set(names)
        with Image.open(FOLDER / f"screen/{kind}.webp") as sheet:
            assert sheet.size == (128 * pack()["across"], -(-len(names) // pack()["across"]) * 128)
    unfit = r"knife|gun|pistol|bomb|cigar|beer|wine|cocktail|bottle|sake|skull|coffin|syringe|pill|axe|dagger|sword|slot-|dice|spade-suit|flag"
    assert not [name for name in every if re.search(unfit, name)]


def test_a_child_who_cant_read_can_tell_them_apart():
    little = pack()["ideas"]["For little ones"]
    assert len(little) >= 25 and len(set(little.values())) == len(little)
    for ideas in pack()["ideas"].values():
        for text, picture in ideas.items():
            assert picture_for(text, "chores") == picture and len(text) <= 24


def test_a_long_chore_goes_on_two_lines_before_its_cut_short():
    assert _lines("Teeth", 36, 210)[0] == ["Teeth"]
    assert _lines("Kiss teddy goodnight", 36, 210)[0] == ["Kiss teddy", "goodnight"]
    assert _lines("Supercalifragilistically", 36, 210)[0][0].endswith("\u2026")
    for ideas in pack()["ideas"].values():
        for text in ideas:
            assert " ".join(_lines(text, 36, 1600 / 6 - 16 - 40)[0]) == text
