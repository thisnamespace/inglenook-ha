"""A child's frame, as far as its files can say. Drawing it is tested in tests_ha."""
import json
import re
from pathlib import Path

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"


def test_it_says_where_the_pictures_came_from():
    for name in ("stickers-LICENSE.txt", "fredoka-LICENSE.txt"):
        assert len((FOLDER / "frame" / name).read_text()) > 500
    assert "Microsoft" in (FOLDER / "frame/stickers-LICENSE.txt").read_text()


def test_it_never_speaks_of_a_missed_chore_and_sends_nothing():
    said = [(FOLDER / name).read_text() for name in ("frame_picture.py", "frames.py", "screen/stickers.js", "frame/page.html")]
    shown = re.findall(r'"([^"\n]*)"', said[0]) + re.findall(r'"([^"\n]*)"', said[2]) + re.findall(r">([^<]+)<", said[3].split("<script")[0])
    assert not [words for words in shown if re.search(r"\b(?:miss(?:ed)?|late|forgot(?:ten)?|behind|naughty|didn.t do)\b", words, re.I)]
    for code in said:
        assert not re.search(r"https?://|anthropic", code)


def test_the_page_is_plain_enough_for_an_old_browser():
    """Photo frames often have one from years ago, and never get a newer one."""
    script = (FOLDER / "frame/page.html").read_text().split("<script", 1)[1].split(">", 1)[1]
    code = re.sub(r"//.*|\"[^\"\n]*\"", "", script)
    assert not re.search(r"=>|\b(?:let|const|async|await|class|import|fetch|Promise)\b|`|\?\.|\?\?|\.\.\.", code)
    assert not re.search(r"innerHTML|eval|localStorage|cookie", script)


def test_the_frames_own_settings_ask_for_nothing_but_the_picture_and_lamps():
    settings = (FOLDER.parents[1] / "docs/childs-frame/childs-frame.yaml").read_text()
    asked = set(re.findall(r"\$\{address\}(/[\w./]*)", settings))
    assert asked == {"/mark", "/picture.png", "/lamps/"}
    assert not re.search(r"^api:", settings, re.M) and "!secret frame_address" in settings
    assert set(re.findall(r"what: (\w+)\}", settings)) == {"toggle", "brighter", "dimmer"}
    assert json.loads((FOLDER / "frame/stickers.json").read_text())


def test_there_are_chores_for_each_age_and_six_to_start_with():
    ideas = json.loads((FOLDER / "frame/stickers.json").read_text())["ideas"]
    assert list(ideas) == ["About 2 to 4", "About 5 to 7", "About 8 to 11"]
    every = [text.casefold() for some in ideas.values() for text in some]
    assert len(every) == len(set(every)) == 47
    for some in ideas.values():
        first = list(some)[:6]
        assert len(first) == 6
        # Not every home has a pet or a piano
        assert not re.search(r"\bfeed\b|piano|guitar|violin", " ".join(first), re.I)
