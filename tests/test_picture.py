"""The picture of the week. The drawing is tested in tests_ha, where Pillow is."""
import re
from pathlib import Path

FOLDER = Path(__file__).parents[1] / "custom_components/inglenook"


def test_its_fonts_come_with_it():
    code = (FOLDER / "picture.py").read_text()
    for name in ("patrick-hand", "permanent-marker"):
        assert name in code
        assert (FOLDER / f"screen/fonts/{name}.ttf").stat().st_size > 10_000
        assert (FOLDER / f"screen/fonts/{name}-LICENSE.txt").exists()


def test_it_sends_nothing_and_saves_nothing():
    for file in ("picture.py", "image.py"):
        code = (FOLDER / file).read_text()
        assert not re.search(r"https?://|aiohttp|anthropic|write_bytes|open\([^)]*['\"]w", code), file
