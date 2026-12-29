"""The picture of the week. The drawing is tested in tests_ha, where Pillow is."""
import re
from pathlib import Path

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"


def test_its_fonts_come_with_it():
    code = (FOLDER / "picture.py").read_text()
    for name in ("reenie-beanie", "covered-by-your-grace", "libre-franklin", "playfair-display", "playfair-display-italic"):
        assert name in code
        assert (FOLDER / f"screen/fonts/{name}.ttf").stat().st_size > 10_000
        assert (FOLDER / f"screen/fonts/{name}-LICENSE.txt").exists()


def test_it_sends_nothing_and_saves_nothing():
    for file in ("picture.py", "image.py"):
        code = (FOLDER / file).read_text()
        assert not re.search(r"https?://|aiohttp|anthropic|write_bytes|open\([^)]*['\"]w", code), file


def test_the_screen_has_every_picture_and_font_it_asks_for():
    code = (FOLDER / "screen/board.js").read_text() + (FOLDER / "picture.py").read_text()
    pins = re.search(r"const PINS = \[(.*?)\]", code)[1]
    things = {f"pin-{each}" for each in re.findall(r'"(\w+)"', pins)}
    things |= set(re.findall(r'_real\("\w+", "[\w -]+", "([\w-]+)"', code)) | {"page", "card", "photo", "sticky", "menu-open", "timer-1", "timer-2", "timer-3", "player", "player-off"}
    assert {"clock", "menu", "planner", "sticky-pink"} <= things
    assert {each.stem for each in (FOLDER / "screen/real").glob("*.webp")} == things
    for name in re.findall(r'"?[\w ]+"?: "([\w-]+)"', re.search(r"const FONTS = \{(.*?)\}", code)[1]):
        assert (FOLDER / f"screen/fonts/{name}.woff2").exists() and (FOLDER / f"screen/fonts/{name}-LICENSE.txt").exists()


def test_it_is_light_enough_for_an_old_tablet():
    pictures = [*(FOLDER / "screen/real").glob("*.webp"), FOLDER / "screen/cork.webp"]
    assert sum(each.stat().st_size for each in pictures) < 1_500_000
