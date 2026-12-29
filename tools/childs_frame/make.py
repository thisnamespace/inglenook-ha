"""The pictures for the child's frame: three themes and the stickers, in six inks."""
import io, json, math, random, re, shutil
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageEnhance
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
OUT = HERE / "../../custom_components/inglenook/frame"
SCREEN = HERE / "../../custom_components/inglenook/screen"
K, W, R, Y, B, G = "#000000", "#ffffff", "#ff0000", "#ffff00", "#0000ff", "#00ff00"
PURE = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (255, 255, 0), (0, 0, 255), (0, 255, 0)]
# Roughly how those inks really look, which is what a photo has to be matched to
REAL = [(33, 33, 36), (222, 222, 214), (170, 38, 30), (222, 182, 20), (38, 78, 150), (58, 116, 74)]
CLEAR = 6

STICKERS = {
    "Animals": "unicorn t-rex sauropod dragon-face fox hedgehog rabbit-face panda koala lion tiger-face cat-face dog-face monkey-face bear hamster mouse-face frog owl penguin baby-chick hatching-chick duck flamingo parrot peacock swan turtle crocodile lizard elephant giraffe zebra hippopotamus kangaroo sloth otter raccoon horse-face cow-face pig-face front-facing-baby-chick polar-bear chipmunk badger beaver llama camel deer poodle paw-prints",
    "Sea": "octopus dolphin spouting-whale tropical-fish blowfish crab lobster squid shrimp seal shark spiral-shell coral jellyfish fish ring-buoy sailboat speedboat anchor water-wave",
    "Garden": "butterfly lady-beetle honeybee snail bug sunflower tulip cherry-blossom hibiscus rose mushroom four-leaf-clover cactus palm-tree maple-leaf seedling bouquet rainbow sun-with-face",
    "Space": "rocket ringed-planet robot alien alien-monster flying-saucer comet glowing-star shooting-star full-moon-face crescent-moon milky-way telescope satellite sparkles star",
    "Food": "cupcake ice-cream soft-ice-cream birthday-cake doughnut cookie lollipop candy chocolate-bar popcorn pizza strawberry watermelon pineapple banana cherries red-apple grapes pancakes waffle bubble-tea",
    "Things": "crown gem-stone magic-wand balloon party-popper wrapped-gift teddy-bear trophy sports-medal guitar drum trumpet maracas musical-notes artist-palette crayon kite yo-yo puzzle-piece soccer-ball basketball tennis skateboard roller-skate bicycle racing-car fire-engine tractor steam-locomotive airplane helicopter hot-air-balloon castle ferris-wheel carousel-horse circus-tent tent snowman snowflake umbrella-with-rain-drops red-heart sparkling-heart ballet-shoes top-hat sunglasses",
}
# What a chore or a reward shows, by a word in it. The first that fits wins
CHORES = {
    "toothbrush": "teeth tooth", "bed": "bed", "cat-face": "cat kitten", "dog-face": "dog puppy", "rabbit-face": "rabbit bunny", "fish": "fish", "open-book": "read reading book",
    "pencil": "homework spellings maths write writing", "teddy-bear": "tidy toys room", "t-shirt": "dressed clothes pyjamas uniform", "bathtub": "bath wash", "shower": "shower", "hair-pick": "hair", "soap": "hands",
    "running-shoe": "shoes trainers", "backpack": "bag school", "coat": "coat", "fork-and-knife-with-plate": "table dinner tea eat supper", "bowl-with-spoon": "breakfast", "sandwich": "lunch packed", "potted-plant": "plant plants water",
    "musical-keyboard": "piano keyboard practice", "guitar": "guitar", "violin": "violin", "wastebasket": "bin rubbish recycling", "sponge": "dishes dishwasher washing", "crescent-moon": "sleep bedtime", "red-heart": "kind sharing share nice", "glowing-star": "",
}
REWARDS = {
    "ring-buoy": "swim swimming pool", "clapper-board": "cinema film movie", "playground-slide": "park playground", "ice-cream": "ice", "beach-with-umbrella": "beach seaside", "lion": "zoo safari", "pizza": "pizza", "birthday-cake": "cake baking bake",
    "bicycle": "bike", "books": "book books", "teddy-bear": "toy toys", "tent": "camping sleepover", "soccer-ball": "football", "artist-palette": "painting craft art", "puzzle-piece": "game lego puzzle", "popcorn": "popcorn", "horse-face": "riding pony horse", "train": "train",
    "ballet-shoes": "dance dancing ballet", "wrapped-gift": "",
}
SIZES = {"large": 118, "small": 74, "chore": 92, "reward": 98}
ACROSS = 16

fluent = json.loads((HERE / "fluent/package/icons.json").read_text())["icons"]
WORDS = {name: words for name, words in fluent.items()}
CUT = (
    '<defs><filter id="cut" x="-20%" y="-20%" width="140%" height="140%"><feMorphology in="SourceAlpha" operator="dilate" radius="{white}" result="a"/><feFlood flood-color="#fff"/>'
    '<feComposite in2="a" operator="in" result="w"/><feMorphology in="SourceAlpha" operator="dilate" radius="{black}" result="b"/><feFlood flood-color="#000"/>'
    '<feComposite in2="b" operator="in" result="k"/><feMerge><feMergeNode in="k"/><feMergeNode in="w"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
)


def one(name, number, size, cut, tilt):
    body = re.sub(r'(id="|url\(#|href="#)', lambda m: f"{m[1]}i{number}_", fluent[name]["body"])
    x, y = (number % ACROSS + .5) * size, (number // ACROSS + .5) * size
    view = "-5 -5 42 42" if cut else "-1.5 -1.5 35 35"
    inner = size if cut else size * .86
    look = ' filter="url(#cut)"'
    return f'<g transform="translate({x},{y}) rotate({tilt})"><svg x="{-inner / 2}" y="{-inner / 2}" width="{inner}" height="{inner}" viewBox="{view}" overflow="visible"><g{look}>{body}</g></svg></g>'


def atlas(names, size, cut=False):
    tilts = (-9, 7, -4, 10, -7, 5) if cut else (0,)
    high = math.ceil(len(names) / ACROSS) * size
    return size * ACROSS, high, CUT.format(white=1.9 if cut else 0.01, black=3.3 if cut else 1.1) + "".join(one(n, i, size, cut, tilts[i % len(tilts)]) for i, n in enumerate(names))


def flat(theme):
    random.seed(5)
    out = f'<rect width="800" height="480" fill="{W if theme == "meadow" else B}"/>'
    if theme == "space":
        out += "".join(f'<circle cx="{random.randint(10, 790)}" cy="{random.randint(74, 330)}" r="{random.choice((1.6, 2.2, 2.8))}" fill="{W}"/>' for _ in range(46))
        out += f'<path d="M-9 380q190 -66 409 -30t409 -14v154H-9z" fill="{W}" stroke="{K}" stroke-width="5"/>'
        out += "".join(f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{r * .42}" fill="none" stroke="{K}" stroke-width="4"/>' for x, y, r in ((210, 372, 16), (402, 372, 12), (592, 366, 18), (26, 418, 14), (782, 404, 10)))
    if theme == "sea":
        out += "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{W}" stroke-width="3"/>' for x, y, r in ((150, 334, 7), (166, 312, 5), (560, 110, 6), (574, 90, 4), (470, 334, 6), (480, 314, 4), (330, 92, 5), (60, 118, 6), (72, 98, 4)))
        for x, high in ((18, 150), (44, 110), (214, 84), (406, 92), (586, 84), (764, 120), (788, 170)):
            weed = f'd="M{x} 400c-16 {-high * .25} 16 {-high * .5} 0 {-high * .75}s8 {-high * .2} 2 {-high * .3}" fill="none" stroke-linecap="round"'
            out += f'<path {weed} stroke="{K}" stroke-width="15"/><path {weed} stroke="{G}" stroke-width="8"/>'
        out += f'<path d="M-9 384q129 -40 269 -18t270 -8 279 6v126H-9z" fill="{Y}" stroke="{K}" stroke-width="5"/>'
    if theme == "meadow":
        out += "".join(f'<circle cx="686" cy="330" r="{232 - i * 22}" fill="{c}" stroke="{K}" stroke-width="4"/>' for i, c in enumerate((R, Y, G, B)))
        out += f'<circle cx="686" cy="330" r="144" fill="{W}" stroke="{K}" stroke-width="4"/><path d="M-9 376q179 -72 389 -30t429 -20v164H-9z" fill="{G}" stroke="{K}" stroke-width="5"/>'
        for x, y in ((26, 430), (212, 384), (402, 378), (588, 374), (776, 372), (210, 452), (590, 450)):
            out += "".join(f'<circle cx="{x + 7 * math.cos(a * 1.257):.0f}" cy="{y + 7 * math.sin(a * 1.257):.0f}" r="5" fill="{W}" stroke="{K}" stroke-width="2.5"/>' for a in range(5)) + f'<circle cx="{x}" cy="{y}" r="4" fill="{Y}"/>'
    ink = K if theme == "meadow" else W
    # Under the three buttons on the frame's top edge, with a dab of each one's own colour:
    # dimmer, brighter, and the lamps on or off
    ray = "".join(f'<path d="M{690 + 16 * math.cos(k * math.pi / 4):.1f} {42 + 16 * math.sin(k * math.pi / 4):.1f}L{690 + 21 * math.cos(k * math.pi / 4):.1f} {42 + 21 * math.sin(k * math.pi / 4):.1f}" stroke="{ink}" stroke-width="4" stroke-linecap="round"/>' for k in range(8))
    out += "".join(f'<rect x="{x - 15}" y="5" width="30" height="9" rx="4" fill="{dab}" stroke="{ink}" stroke-width="3"/>' for x, dab in ((628, W), (690, W), (752, G)))
    out += f'<circle cx="628" cy="42" r="6" fill="{Y}" stroke="{ink}" stroke-width="4"/><circle cx="690" cy="42" r="10" fill="{Y}" stroke="{ink}" stroke-width="4"/>{ray}'
    return out + f'<g transform="translate(752,44)"><path d="M-14 4l7 -20h14l7 20z" fill="{Y}" stroke="{ink}" stroke-width="4" stroke-linejoin="round"/><path d="M0 4v14M-10 19h20" stroke="{ink}" stroke-width="4" stroke-linecap="round"/></g>'


def palette(colours):
    return [part for colour in colours for part in colour] + [0] * (768 - 3 * len(colours))


def nearest(raw):
    """Flat drawings: every dot becomes the ink it's nearest to."""
    guide = Image.new("P", (1, 1))
    guide.putpalette(palette(PURE))
    return Image.open(io.BytesIO(raw)).convert("RGB").quantize(palette=guide, dither=Image.Dither.NONE)


def in_dots(raw):
    """Stickers have colours the screen hasn't, so they're mixed from dots of the six."""
    picture = Image.open(io.BytesIO(raw)).convert("RGBA")
    edge = picture.getchannel("A").point(lambda v: 255 if v > 127 else 0)
    guide = Image.new("P", (1, 1))
    guide.putpalette(palette(REAL))
    paper = Image.new("RGB", picture.size, REAL[1])
    paper.paste(ImageEnhance.Contrast(ImageEnhance.Color(picture.convert("RGB")).enhance(1.35)).enhance(1.15), mask=edge)
    dots = paper.quantize(palette=guide, dither=Image.Dither.FLOYDSTEINBERG)
    # The outline is one ink, never a mixture, or it breaks up
    seen, dot = picture.load(), dots.load()
    for y in range(picture.height):
        for x in range(picture.width):
            red, green, blue, there = seen[x, y]
            if there > 127 and max(red, green, blue) < 40:
                dot[x, y] = 0
            elif there > 127 and min(red, green, blue) > 247:
                dot[x, y] = 1
    out = Image.new("P", picture.size, CLEAR)
    out.paste(dots, mask=edge)
    out.putpalette(palette([*PURE, (255, 0, 255)]))
    return out


def main():
    every = [name for names in STICKERS.values() for name in names.split() if name in fluent]
    print("not in the set:", [n for names in STICKERS.values() for n in names.split() if n not in fluent], [n for n in (*CHORES, *REWARDS) if n not in fluent])
    assert len(set(every)) == len(every)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

        def shoot(wide, high, svg, scale=1):
            page = browser.new_context(viewport={"width": wide, "height": high}, device_scale_factor=scale).new_page()
            page.set_content(f'<style>body{{margin:0}}</style><svg xmlns="http://www.w3.org/2000/svg" width="{wide}" height="{high}">{svg}</svg>')
            page.wait_for_timeout(600)
            return page.screenshot(omit_background=True)

        for theme in ("space", "meadow", "sea"):
            nearest(shoot(800, 480, flat(theme))).save(OUT / f"{theme}.png", optimize=True)
        for kind, names in (("large", every), ("small", every), ("chore", list(CHORES)), ("reward", list(REWARDS))):
            in_dots(shoot(*atlas(names, SIZES[kind], kind in ("large", "small")))).save(OUT / f"{kind}.png", optimize=True, transparency=CLEAR)
        # In full colour, for the sheet on a phone
        wide, high, svg = atlas(every, 104, True)
        Image.open(io.BytesIO(shoot(wide, high, svg))).save(SCREEN / "stickers.webp", quality=82, method=6)
        browser.close()
    groups = {group: [n for n in names.split() if n in fluent] for group, names in STICKERS.items()}
    (OUT / "stickers.json").write_text(json.dumps({"across": ACROSS, "sizes": SIZES, "groups": groups, "chores": CHORES, "rewards": REWARDS}, indent=1) + "\n")
    font = TTFont(HERE / "fredoka/package/files/fredoka-latin-600-normal.woff2")
    font.flavor = None
    font.save(OUT / "fredoka.ttf")
    shutil.copy(HERE / "fredoka/package/LICENSE", OUT / "fredoka-LICENSE.txt")
    print(len(every), {f.name: f.stat().st_size // 1024 for f in sorted(OUT.iterdir())}, (SCREEN / "stickers.webp").stat().st_size // 1024)


main()
