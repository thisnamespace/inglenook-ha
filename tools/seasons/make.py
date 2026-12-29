"""Turns the renders into the files the screen uses."""
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).parent
OUT = HERE / "../../custom_components/inglenook/screen/seasons"


def main():
    OUT.mkdir(exist_ok=True)
    for name in ("winter", "spring", "summer", "autumn", "easter", "christmas"):
        with Image.open(HERE / f"renders/{name}.png") as scene:
            scene.convert("RGB").save(OUT / f"{name}.webp", quality=86, method=6)
    with Image.open(HERE / "renders/birthday.png") as scene:
        scene = scene.convert("RGBA")
        # Its shadows fall on nothing yet, and come out too heavy on snow
        red, green, blue, there = scene.split()
        lit = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        shadow = ImageChops.multiply(lit.point(lambda v: 255 if v < 14 else 0), there.point(lambda v: 255 if v < 236 else 0))
        scene.putalpha(Image.composite(there.point(lambda v: v * 38 // 100), there, shadow))
        scene.save(OUT / "birthday.webp", quality=86, method=6)
    print({each.name: each.stat().st_size // 1024 for each in sorted(OUT.iterdir())})


main()
