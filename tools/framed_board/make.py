"""Blender's renders to the WebP files the framed board uses, with the bags and the
decorations, which are Microsoft's 3D Fluent Emoji. A bag is dyed for each of the colours a
person can have."""
import colorsys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
OUT = HERE / "../../custom_components/inglenook/screen/framed"
EMOJI = HERE / "../childs_frame/fluent/package/assets"
PEOPLE = ("#A3215B", "#8A4208", "#1F6B3A", "#1D5C94", "#5A3A8C")  # as WHO in board.js
DRESSING = {"flower": "1f33c", "hibiscus": "1f33a", "heart": "1f49c", "star": "2b50"}


def save(picture, name, quality=84):
    picture.save(OUT / f"{name}.webp", quality=quality, alpha_quality=88, method=6)


def render(name):
    return Image.open(HERE / f"renders/{name}.png").convert("RGBA")


def dyed(bag, colour):
    """The cloth changes colour. The straps and the zip don't."""
    r, g, b = (int(colour[n:n + 2], 16) / 255 for n in (1, 3, 5))
    hue, _, full = colorsys.rgb_to_hsv(r, g, b)
    rgba = np.asarray(bag).astype(float) / 255
    hsv = np.asarray(bag.convert("RGB").convert("HSV")).astype(float) / 255
    cloth = ((hsv[..., 0] > .80) | (hsv[..., 0] < .02))[..., None]
    out = np.empty_like(rgba)
    value, strong = np.clip(hsv[..., 2] * (full + .22), 0, 1), np.clip(hsv[..., 1] * .92, 0, 1)
    for at in np.ndindex(value.shape):
        out[at][:3] = colorsys.hsv_to_rgb(hue, strong[at], value[at])
    out[..., :3] = np.where(cloth, out[..., :3], rgba[..., :3])
    out[..., 3] = rgba[..., 3]
    return Image.fromarray((out * 255).round().astype("uint8"), "RGBA")


OUT.mkdir(exist_ok=True)
def warmer(name):
    wood = np.asarray(render(name).convert("RGB")).astype(float) * np.array([1.0, .93, .80])
    return Image.fromarray(wood.round().astype("uint8"))


rail, post = warmer("rail"), warmer("post")
save(rail.crop((0, 4, 2560, 84)).resize((2560, 40), Image.LANCZOS), "rail")
save(post.crop((4, 0, 84, 1440)).resize((40, 1440), Image.LANCZOS), "post")
paint = np.asarray(render("plank").convert("RGB").crop((0, 4, 2560, 336))).astype(float) / 255
paint = np.clip(paint * np.array([1.135, 1.09, 1.0]), 0, 1)  # the lamp's cooler than the paint
paint = np.maximum(paint, np.array([.60, .54, .45]))  # and the gaps blacker than a wall's would be
save(Image.fromarray((paint * 255).round().astype("uint8")), "plank", 80)
hook = np.asarray(render("hook")).astype(float)
high, wide = hook.shape[:2]
edge = np.minimum(np.minimum(np.arange(wide), np.arange(wide)[::-1])[None, :], np.minimum(np.arange(high), np.arange(high)[::-1])[:, None]) / 46
hook[..., 3] *= np.clip(edge, 0, 1) ** 1.5  # so its shadow never ends in a hard line
save(Image.fromarray(hook.round().astype("uint8"), "RGBA").resize((225, 300), Image.LANCZOS), "hook")
bag = Image.open(EMOJI / "1f392.webp").convert("RGBA").resize((256, 256), Image.LANCZOS)
for number, colour in enumerate(PEOPLE):
    save(dyed(bag, colour), f"bag-{number}")
for name, code in DRESSING.items():
    save(Image.open(EMOJI / f"{code}.webp").convert("RGBA").resize((128, 128), Image.LANCZOS), name)
