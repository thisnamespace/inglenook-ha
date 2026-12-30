"""The stickers for a child's frame, and the pictures for chores and presents.

Each is one of Microsoft's 3D Fluent Emoji. The stickers get a white edge cut round them and
a little shadow, as if they were vinyl. scenes.py makes what they're stuck to.
"""
import io, json, math, shutil
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageFilter
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
OUT = HERE / "../../custom_components/inglenook/frame"
SCREEN = HERE / "../../custom_components/inglenook/screen"

STICKERS = {
    "Animals": "unicorn t-rex sauropod dragon-face fox hedgehog rabbit-face panda koala lion tiger-face cat-face dog-face monkey-face bear hamster mouse-face frog owl penguin baby-chick hatching-chick duck flamingo parrot peacock swan turtle crocodile lizard elephant giraffe zebra hippopotamus kangaroo sloth otter raccoon horse-face cow-face pig-face front-facing-baby-chick polar-bear chipmunk badger beaver llama camel deer poodle paw-prints",
    "Sea": "octopus dolphin spouting-whale tropical-fish blowfish crab lobster squid shrimp seal shark spiral-shell coral jellyfish fish ring-buoy sailboat speedboat anchor water-wave",
    "Garden": "butterfly lady-beetle honeybee snail bug sunflower tulip cherry-blossom hibiscus rose mushroom four-leaf-clover cactus palm-tree maple-leaf seedling bouquet rainbow sun-with-face",
    "Space": "rocket ringed-planet robot alien alien-monster flying-saucer comet glowing-star shooting-star full-moon-face crescent-moon milky-way telescope satellite sparkles star",
    "Food": "cupcake ice-cream soft-ice-cream birthday-cake doughnut cookie lollipop candy chocolate-bar popcorn pizza strawberry watermelon pineapple banana cherries red-apple grapes pancakes waffle bubble-tea",
    "Things": "crown gem-stone magic-wand balloon party-popper wrapped-gift teddy-bear trophy sports-medal guitar drum trumpet maracas musical-notes artist-palette crayon kite yo-yo puzzle-piece soccer-ball basketball tennis skateboard roller-skate bicycle racing-car fire-engine tractor steam-locomotive airplane helicopter hot-air-balloon castle ferris-wheel carousel-horse circus-tent tent snowman snowflake umbrella-with-rain-drops red-heart sparkling-heart ballet-shoes top-hat sunglasses",
}
# Chores to pick from by rough age, and the picture for each. The first six of each are what a
# new chart can start with, so none of those needs a pet or an instrument. Many of the youngest
# can't read yet, so no two chores in a group share a picture
IDEAS = {
    "About 2 to 4": {
        "Brush teeth": "toothbrush", "Bath time": "bathtub", "Big toilet": "toilet", "Get dressed": "t-shirt", "Eat breakfast": "bowl-with-spoon", "Tidy toys": "teddy-bear",
        "Wash hands": "soap", "Brush hair": "hair-pick", "Pyjamas on": "last-quarter-moon-face", "Socks on": "socks", "Shoes on": "running-shoe", "Coat on": "coat",
        "Story time": "open-book", "Into bed": "bed", "Stay in bed": "sleeping-face", "Sit at the table": "chair", "Drink water": "cup-with-straw", "Blow nose": "nose",
        "Good listening": "ear", "Share toys": "handshake", "Gentle hands": "waving-hand", "Be kind": "red-heart", "Say please": "speech-balloon", "Hold hands outside": "children-crossing",
        "Into the car seat": "automobile", "Clothes in the basket": "basket", "Help with shopping": "shopping-bags", "Water plants": "potted-plant",
    },
    "About 5 to 7": {
        "Make bed": "bed", "Reading": "open-book", "Pack school bag": "backpack", "Hang up coat": "coat", "Lay the table": "fork-and-knife-with-plate", "Bed on time": "crescent-moon",
        "Feed the cat": "cat-face", "Feed the dog": "dog-face", "Feed the rabbit": "rabbit-face", "Feed the fish": "fish",
    },
    "About 8 to 11": {
        "Homework": "pencil", "Shower": "shower", "Wash up": "sponge", "Empty the bin": "wastebasket", "Sweep up": "broom", "Lunch box": "sandwich",
        "Piano": "musical-keyboard", "Guitar": "guitar", "Violin": "violin",
    },
}
# The words that bring a picture up when somebody types a chore of their own. The first that
# fits wins
CHORES = {
    "toothbrush": "teeth tooth", "toilet": "toilet potty wee poo loo", "bathtub": "bath wash", "shower": "shower", "soap": "hands", "hair-pick": "hair", "last-quarter-moon-face": "pyjamas pjs",
    "socks": "socks", "running-shoe": "shoes trainers wellies", "coat": "coat", "scarf": "scarf hat", "gloves": "gloves mittens", "t-shirt": "dressed clothes uniform", "sleeping-face": "sleep nap", "crescent-moon": "bedtime night", "bed": "bed",
    "cat-face": "cat kitten", "dog-face": "dog puppy", "rabbit-face": "rabbit bunny", "fish": "fish", "open-book": "read reading book story", "pencil": "homework spellings maths write writing", "teddy-bear": "tidy toys room",
    "backpack": "bag school nursery", "fork-and-knife-with-plate": "dinner tea eat supper", "chair": "table sit", "bowl-with-spoon": "breakfast", "sandwich": "lunch packed", "cup-with-straw": "drink", "potted-plant": "plant plants water garden",
    "musical-keyboard": "piano keyboard practice", "guitar": "guitar", "violin": "violin", "wastebasket": "bin rubbish recycling", "sponge": "dishes dishwasher washing", "broom": "sweep clean", "basket": "basket laundry",
    "nose": "nose tissue", "ear": "listen listening", "speech-balloon": "please thank thanks sorry", "handshake": "share sharing turns", "waving-hand": "gentle hello", "children-crossing": "road outside walk", "automobile": "car", "shopping-bags": "shopping",
    "red-heart": "kind nice", "glowing-star": "",
}
# What a present shows when it has no photo of its own
REWARDS = {
    "ring-buoy": "swim swimming pool", "clapper-board": "cinema film movie", "playground-slide": "park playground", "ice-cream": "ice", "beach-with-umbrella": "beach seaside", "lion": "zoo safari", "pizza": "pizza", "birthday-cake": "cake baking bake",
    "bicycle": "bike", "books": "book books", "teddy-bear": "toy toys", "tent": "camping sleepover", "soccer-ball": "football", "artist-palette": "painting craft art", "puzzle-piece": "game lego puzzle", "popcorn": "popcorn", "horse-face": "riding pony horse", "train": "train",
    "ballet-shoes": "dance dancing ballet", "wrapped-gift": "",
}
# The sky, for the family's screen
WEATHER = {"sunny": "2600-fe0f", "part": "26c5", "cloudy": "2601-fe0f", "fog": "1f32b-fe0f", "rain": "1f327-fe0f", "snow": "1f328-fe0f", "storm": "26c8-fe0f", "windy": "1f343"}
ACROSS = 16
ON_FRAME, ON_PHONE = 236, 128  # dots each way

CODES: dict[str, list[str]] = {}
for code, name in json.loads((HERE / "names/package/chars.json").read_text()).items():
    CODES.setdefault(name, []).append(code)


def emoji(name):
    for code in [WEATHER[name]] if name in WEATHER else CODES[name]:
        for each in (code, f"{code}-fe0f", code.replace("-", "-fe0f-", 1)):
            if (path := HERE / f"fluent/package/assets/{each}.webp").exists():
                with Image.open(path) as picture:
                    return picture.convert("RGBA").crop((0, 0, 256, 256))
    raise KeyError(name)


def between(low, high):
    return lambda value: max(0, min(255, round((value - low) * 255 / (high - low))))


def vinyl(name, size, tilt):
    big, face = 512, emoji(name)
    face = face.crop(face.getbbox())
    grow = min(384 / face.width, 384 / face.height)
    face = face.resize((round(face.width * grow), round(face.height * grow)), Image.Resampling.LANCZOS)
    print_ = Image.new("RGBA", (big, big))
    print_.paste(face, ((big - face.width) // 2, (big - face.height) // 2))
    print_ = print_.rotate(tilt, Image.Resampling.BICUBIC)
    cut = print_.getchannel("A").point(lambda v: 255 if v > 60 else 0).filter(ImageFilter.GaussianBlur(15)).point(lambda v: 255 if v > 14 else 0)
    cut = cut.filter(ImageFilter.GaussianBlur(5)).point(between(108, 145))
    edge = ImageChops.subtract(cut, cut.filter(ImageFilter.GaussianBlur(5)).point(between(215, 252)))
    out = Image.new("RGBA", (big, big), (20, 24, 40, 255))
    out.putalpha(ImageChops.offset(cut, 5, 9).filter(ImageFilter.GaussianBlur(8)).point(lambda v: v * 95 // 255))
    body = Image.new("RGBA", (big, big), (253, 253, 251, 255))
    body.paste((214, 216, 220, 255), mask=edge.point(lambda v: v * 130 // 255))
    body.alpha_composite(print_)
    body.putalpha(cut)
    out.alpha_composite(body)
    return out.resize((size, size), Image.Resampling.LANCZOS)


def spaces(names):
    """Where a sticker will go: the chore's picture faded, inside a soft outline. On e-paper a
    faded picture vanishes without one."""
    icons = json.loads((HERE / "lines/package/icons.json").read_text())["icons"]
    with sync_playwright() as p:
        page = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]).new_page(viewport={"width": 256, "height": 256})
        for name in names:
            page.set_content(f'<style>body{{margin:0}}</style><svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 32 32" color="#000">{icons[name]["body"]}</svg>')
            line = Image.open(io.BytesIO(page.screenshot(omit_background=True))).getchannel("A")
            if sum(line.histogram()[128:]) > 14000:  # it's filled in, so only its edge is wanted
                line = ImageChops.subtract(line, line.filter(ImageFilter.MinFilter(13))).filter(ImageFilter.GaussianBlur(1))
            space = emoji(name)
            space.putalpha(space.getchannel("A").point(lambda v: v * 32 // 100))
            outline = Image.new("RGBA", space.size, (118, 126, 150, 255))
            outline.putalpha(line.point(lambda v: v * 56 // 100))
            space.alpha_composite(outline)
            yield name, space


def sheet(pictures, path):
    """All of them in one file, for a page."""
    whole = Image.new("RGBA", (ACROSS * ON_PHONE, math.ceil(len(pictures) / ACROSS) * ON_PHONE))
    for number, picture in enumerate(pictures):
        whole.paste(picture.resize((ON_PHONE, ON_PHONE), Image.Resampling.LANCZOS), (number % ACROSS * ON_PHONE, number // ACROSS * ON_PHONE))
    whole.save(path, quality=84, method=6)


def main():
    groups = {group: [name for name in names.split() if name in CODES] for group, names in STICKERS.items()}
    every = [name for names in groups.values() for name in names]
    assert len(set(every)) == len(every)
    things = list(dict.fromkeys([*CHORES, *REWARDS]))
    assert all(picture in CHORES for ideas in IDEAS.values() for picture in ideas.values())
    assert all(len(set(ideas.values())) == len(ideas) for ideas in IDEAS.values())
    for kind, names in (("stickers", every), ("things", things)):
        shutil.rmtree(OUT / kind, ignore_errors=True)
        (OUT / kind).mkdir(parents=True)
        tilts = (-9, 7, -4, 10, -7, 5)
        made = [vinyl(name, ON_FRAME, tilts[number % 6]) if kind == "stickers" else emoji(name) for number, name in enumerate(names)]
        for name, picture in zip(names, made):
            picture.save(OUT / kind / f"{name}.webp", quality=88, method=6)
        sheet(made, SCREEN / f"{kind}.webp")
    shutil.rmtree(OUT / "spaces", ignore_errors=True)
    (OUT / "spaces").mkdir()
    for name, space in spaces(CHORES):
        space.save(OUT / "spaces" / f"{name}.webp", quality=88, method=6)
    pack = {
        "across": ACROSS, "groups": groups, "things": things,
        "ideas": IDEAS, "often": ["Big toilet"], "chores": CHORES, "presents": REWARDS,
    }
    (OUT / "stickers.json").write_text(json.dumps(pack, indent=1) + "\n")
    for name in ("meadow", "space", "sea", "medal", "pad"):  # from scenes.py
        with Image.open(HERE / f"scenes/{name}.png") as picture:
            picture.convert("RGBA" if name in ("medal", "pad", "stop") else "RGB").save(OUT / f"{name}.webp", quality=90, method=6)
    (SCREEN / "weather").mkdir(exist_ok=True)
    for name in WEATHER:
        vinyl(name, 160, 0).save(SCREEN / f"weather/{name}.webp", quality=88, method=6)
    font = TTFont(HERE / "fredoka/package/files/fredoka-latin-600-normal.woff2")
    font.flavor = None
    font.save(OUT / "fredoka.ttf")
    shutil.copy(HERE / "fredoka/package/LICENSE", OUT / "fredoka-LICENSE.txt")
    size = lambda folder: sum(each.stat().st_size for each in folder.rglob("*") if each.is_file()) // 1024  # noqa: E731
    print(len(every), len(things), "KB:", size(OUT), {each: (SCREEN / f"{each}.webp").stat().st_size // 1024 for each in ("stickers", "things")})


main()
