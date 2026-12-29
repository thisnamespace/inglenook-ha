"""The scenes along the top of the seasonal board, in the same painted wood as the child's
frame. Run it with Blender's Python (bpy): python scenes.py winter,birthday 48"""
import importlib.util
import math
import random
import sys
from pathlib import Path

from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point, Polygon, box as rect
from shapely.ops import unary_union

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("toys", HERE / "../childs_frame/scenes.py")
toys = importlib.util.module_from_spec(spec)
spec.loader.exec_module(toys)
W, H = 2560, 640
toys.at = lambda x, y: (x / 1000 - W / 2000, H / 2000 - y / 1000)
painted, ball, cloud, star, leaf, wall, mat = toys.painted, toys.ball, toys.cloud, toys.star, toys.leaf, toys.wall, toys.mat
SNOW, CREAM, RED, GOLD, BLUE, GREEN, PINK = (.86, .89, .93), (.90, .88, .82), (.72, .08, .06), (.95, .62, .08), (.06, .27, .60), (.13, .42, .12), (.88, .34, .48)


_made = 0


def slab(shape, z, *more):
    """Never two at quite the same height, or they flicker where they overlap."""
    global _made
    _made += 1
    toys.slab(shape, z + _made % 40 * 5e-5, *more)


def oval(x, y, a, b, turn=0): return rotate(scale(Point(x, y).buffer(1, 40), a, b), turn)
def hill(points): return toys.hill(points, H + 60)


def land(colours, waves=(330, 420, 520)):
    """Three hills, the nearest last. The left of the picture stays quiet, for the words."""
    far, mid, near = waves
    slab(hill([(-60, far + 40), (420, far - 60), (1080, far + 40), (1720, far - 70), (2300, far + 20), (2640, far - 40)]), .03, .03, painted("h1", colours[0], .5, .6), .008)
    slab(hill([(-60, mid + 30), (520, mid + 40), (1150, mid - 30), (1800, mid + 30), (2640, mid - 30)]), .075, .03, painted("h2", colours[1], .5, .6), .008)
    slab(hill([(-60, near + 20), (600, near - 20), (1300, near + 26), (2000, near - 26), (2640, near + 16)]), .125, .03, painted("h3", colours[2], .5, .6), .008)


def fir(x, y, s, z, green, snow=None):
    tiers = [Polygon([(x - w * s, y - b * s), (x + w * s, y - b * s), (x, y - t * s)]).buffer(-5 * s).buffer(9 * s) for w, b, t in ((74, 20, 130), (60, 82, 190), (44, 146, 244))]
    slab(rect(x - 9 * s, y - 30 * s, x + 9 * s, y + 8 * s), z, .014, painted("trunk", (.26, .13, .06), .5, 1), .004)
    slab(unary_union(tiers), z + .004, .02, painted(f"fir{x}", green, .5, .6), .006)
    if snow:
        for tier in tiers:
            left, top, right, bottom = tier.bounds
            slab(tier.intersection(rect(left, top, right, top + (bottom - top) * .42)), z + .018, .010, snow, .004)


def cottage(x, y, s, z, walls, roof, lit=False):
    slab(rect(x + 40 * s, y - 178 * s, x + 66 * s, y - 100 * s), z, .02, painted("chimney", (.42, .13, .08), .5, .6), .004)
    slab(rect(x - 88 * s, y - 96 * s, x + 88 * s, y), z + .004, .03, painted("walls", walls, .5, .6), .006)
    slab(Polygon([(x - 112 * s, y - 88 * s), (x + 112 * s, y - 88 * s), (x, y - 178 * s)]).buffer(5 * s), z + .022, .026, painted("roof", roof, .5, .6), .007)
    pane = mat("pane", (1, .78, .32), .4, 0, Emission_Color=(1, .62, .18, 1), Emission_Strength=1.6) if lit else painted("glass", (.62, .80, .88), .25, .1)
    for left in (-62, 18): slab(rect(x + left * s, y - 66 * s, x + (left + 40) * s, y - 28 * s), z + .034, .006, pane, .002)
    for left in (-62, 18):
        slab(unary_union([LineString([(x + (left + 20) * s, y - 66 * s), (x + (left + 20) * s, y - 28 * s)]), LineString([(x + left * s, y - 47 * s), (x + (left + 40) * s, y - 47 * s)])]).buffer(2.4 * s), z + .038, .005, painted("frame", CREAM, .5, .2), .001)
    slab(rect(x - 15 * s, y - 52 * s, x + 12 * s, y), z + .034, .008, painted("door", (.16, .30, .34), .45, .5), .003)


def bare(x, y, s, z, brown=(.24, .13, .08)):
    twigs = [[(0, 0), (0, -150)], [(0, -60), (-44, -112)], [(0, -78), (42, -130)], [(0, -112), (-26, -160)], [(0, -122), (24, -170)], [(-27, -92), (-62, -96)], [(24, -108), (60, -108)]]
    slab(unary_union([LineString([(x + a * s, y + b * s) for a, b in twig]).buffer((8 if n == 0 else 5) * s) for n, twig in enumerate(twigs)]), z, .016, painted("bare", brown, .5, 1), .004)


def leafy(x, y, s, z, colours, seed=1):
    """A round tree, from a few overlapping discs."""
    slab(rect(x - 11 * s, y - 120 * s, x + 11 * s, y + 6 * s), z, .016, painted("trunk2", (.30, .16, .08), .5, 1), .004)
    for n, (a, b, r) in enumerate(((-46, -140, 48), (48, -146, 50), (0, -188, 58), (4, -126, 44))):
        slab(Point(x + a * s, y + b * s).buffer(r * s, 40), z + .006 + .006 * n, .018, painted(f"leaf{x}{n}", colours[n % len(colours)], .5, .5), .006)


def dots(n, seed, z, material, sizes, top=20, bottom=300, left=1000):
    by = random.Random(seed)
    for _ in range(n): slab(Point(by.randint(left, W - 20), by.randint(top, bottom)).buffer(by.choice(sizes), 14), z, .006, material, .0015)


def daffodil(x, y, s, z):
    slab(unary_union([LineString([(x, y), (x, y - 74 * s)]).buffer(4 * s), leaf(x - 2, y, 66 * s, 9 * s, -.32), leaf(x + 2, y, 60 * s, 9 * s, .36)]), z, .010, painted("stem", (.10, .36, .10), .5, .4), .003)
    slab(unary_union([rotate(oval(x, y - 98 * s, 10 * s, 20 * s), k * 60, origin=(x, y - 80 * s)) for k in range(6)]), z + .008, .010, painted("daff", (.98, .76, .10), .42, .2), .003)
    ball(x, y - 80 * s, 11 * s, z + .02, painted("trumpet", (.93, .42, .03), .4, .2), .9)


def lamb(x, y, s, z, facing=1):
    f = facing
    slab(unary_union([LineString([(x + a * s * f, y - 24 * s), (x + a * s * f, y)]).buffer(4.5 * s) for a in (-28, -12, 14, 30)]), z, .012, painted("legs", (.05, .05, .06), .5, .2), .003)
    slab(unary_union([Point(x + a * s * f, y + b * s).buffer(r * s) for a, b, r in ((-28, -42, 23), (0, -52, 28), (28, -42, 23), (0, -32, 24), (-14, -60, 18), (14, -62, 18))]), z + .006, .024, painted("wool", (.92, .90, .86), .8, .1), .008)
    slab(unary_union([oval(x + 58 * s * f, y - 60 * s, 19 * s, 15 * s), oval(x + 42 * s * f, y - 70 * s, 11 * s, 6 * s, 24 * f)]), z + .024, .014, painted("face", (.06, .05, .06), .5, .2), .005)
    slab(Point(x + 62 * s * f, y - 64 * s).buffer(2.8 * s), z + .037, .003, painted("eye", CREAM, .4, 0), .0008)


def egg(x, y, s, z, colour, second, kind, turn):
    whole = unary_union([Polygon([(math.sin(t) * 52 * (1 - .20 * math.cos(t)), -math.cos(t) * 70) for t in [k * math.tau / 80 for k in range(80)]])])
    place = lambda shape: translate(rotate(scale(shape, s, s, origin=(0, 0)), turn, origin=(0, 0)), x, y)
    slab(place(whole), z, .034, painted(f"egg{x}", colour, .3, .4), .014)
    marks = {
        "dots": [Point(a, b).buffer(8) for a, b in ((-20, -26), (10, -40), (24, -8), (-4, -4), (-28, 14), (16, 26), (-8, 38))],
        "zig": [LineString([(-60 + 15 * k, (8 if k % 2 else -8) + row) for k in range(9)]).buffer(6) for row in (-14, 18)],
        "bands": [rect(-60, -26, 60, -14), rect(-60, 10, 60, 24)],
    }[kind]
    slab(place(unary_union(marks).intersection(whole.buffer(-7))), z + .030, .007, painted(f"mark{x}", second, .35, .2), .002)


def rabbit(x, y, s, z):
    fur, pale = painted("fur", (.50, .30, .16), .6, .7), painted("pale", (.90, .82, .74), .6, .2)
    p = lambda a, b, r1, r2, turn=0: oval(x + a * s, y + b * s, r1 * s, r2 * s, turn)
    ball(x - 48 * s, y - 28 * s, 17 * s, z + .012, pale, .7)
    slab(unary_union([p(16, -152, 11, 42, -6), p(44, -148, 11, 42, 14)]), z + .002, .018, fur, .006)
    slab(unary_union([p(16, -150, 5, 28, -6), p(44, -146, 5, 28, 14)]), z + .018, .006, painted("ear", (.86, .52, .46), .6, .2), .002)
    slab(p(0, -48, 48, 52), z + .006, .03, fur, .010)
    slab(p(34, -102, 34, 31), z + .024, .024, fur, .009)
    slab(p(18, -6, 34, 13), z + .032, .016, fur, .006)
    slab(p(48, -108, 5, 6), z + .046, .004, painted("eye2", (.03, .02, .02), .2, 0), .001)
    slab(p(65, -96, 5, 4), z + .046, .005, painted("nose", (.80, .28, .32), .4, 0), .001)


def gift(x, y, wide, high, z, colour, ribbon):
    slab(rect(x, y - high, x + wide, y), z, .034, painted(f"g{x}", colour, .4, .3), .005)
    r = painted(f"r{x}", ribbon, .35, .1)
    slab(rect(x + wide * .42, y - high, x + wide * .58, y), z + .031, .006, r, .002)
    slab(unary_union([oval(x + wide / 2 - 17, y - high - 10, 17, 10, 24), oval(x + wide / 2 + 17, y - high - 10, 17, 10, -24)]).difference(unary_union([oval(x + wide / 2 - 18, y - high - 10, 8, 4, 24), oval(x + wide / 2 + 18, y - high - 10, 8, 4, -24)])), z + .012, .012, r, .003)


def begin(n, exposure=-.12):
    """The window is further off than for the child's frame, since this is so wide."""
    sc = toys.begin(n, W, H, exposure)
    for lamp in [each for each in toys.bpy.data.objects if each.type == "LIGHT"]:
        lamp.location = [part * 2.3 for part in lamp.location]
        lamp.data.size *= 2
        lamp.data.energy *= 4.7
    return sc
def done(sc, name): toys.save(sc, str(HERE / f"renders/{name}.png"))


def winter(n):
    sc = begin(n); wall(painted("sky", (.42, .62, .76), .7, .25)); slab(Point(1385, 190).buffer(84, 96), .004, .014, painted("sun", (.97, .72, .42), .4, .2), .005)
    land(((.45, .60, .72), (.62, .74, .83), SNOW)); snow = painted("snow", (.90, .93, .96), .6, .1)
    for x, y, s in ((310, 520, .72), (430, 532, .95), (1220, 540, .85), (2440, 500, 1.0)): fir(x, y, s, .108, (.07, .24, .24), snow)
    cottage(2170, 520, 1.15, .108, (.66, .16, .09), (.90, .93, .96), True); bare(120, 545, 1.1, .16); dots(46, 3, .2, snow, (4, 5.5, 7.5)); done(sc, "winter")


def spring(n, easter=False):
    sc = begin(n); wall(painted("sky", (.42, .74, .90), .7, .25)); cream = painted("cloud", CREAM, .5, .3)
    slab(Point(1360, 150).buffer(76, 96), .004, .014, painted("sun", (.98, .78, .20), .4, .2), .005)
    for x, y, s in ((1660, 100, .9), (2060, 150, .7), (1000, 110, .55)): slab(cloud(x, y, s), .012, .022, cream, .008)
    land(((.45, .66, .24), (.26, .52, .15), (.13, .38, .09)))
    lamb(1000, 455, .85, .108); lamb(1180, 440, .7, .108, -1); lamb(1330, 452, .8, .108)
    leafy(2360, 505, 1.25, .108, ((.90, .50, .62), (.94, .62, .72), (.92, .56, .67), (.95, .70, .78))); cottage(2110, 500, 1.0, .108, (.86, .76, .58), (.55, .18, .11))
    for x, y, s in ((90, 600, 1.1), (170, 612, .9), (250, 602, 1.0), (1180, 610, .95), (1250, 618, .8), (2250, 606, 1.0), (2330, 616, .85), (2490, 604, 1.05)): daffodil(x, y, s, .16)
    if easter:
        egg(1430, 552, 1.0, .165, PINK, (.95, .88, .86), "zig", -8); egg(1550, 560, 1.12, .18, (.10, .44, .68), (.97, .80, .22), "dots", 5); egg(1672, 556, .96, .165, (.97, .66, .12), RED, "bands", -4); rabbit(1840, 612, 1.18, .165)
    done(sc, "easter" if easter else "spring")


def easter(n): spring(n, True)


def summer(n):
    sc = begin(n, -.08); wall(painted("sky", (.16, .58, .86), .7, .25)); cream = painted("cloud", CREAM, .5, .3)
    slab(Point(1385, 170).buffer(92, 96), .010, .018, painted("sun", (.99, .74, .08), .35, .2), .006)
    slab(unary_union([rotate(rect(1378, 20, 1392, 58), k * 30, origin=(1385, 170)) for k in range(12)]).buffer(4), .006, .012, painted("rays", (.99, .82, .30), .4, .2), .003)
    for x, y, s in ((1690, 110, .75), (2080, 130, .9)): slab(cloud(x, y, s), .012, .022, cream, .008)
    land(((.60, .66, .20), (.86, .66, .20), (.20, .46, .10)))
    cottage(2150, 505, 1.1, .108, (.90, .86, .76), (.10, .36, .50)); leafy(1230, 530, 1.05, .108, ((.14, .42, .12), (.20, .50, .14), (.17, .46, .13), (.26, .56, .18))); leafy(2410, 510, 1.2, .108, ((.14, .42, .12), (.20, .50, .14), (.17, .46, .13), (.26, .56, .18)))
    for x, y, s in ((100, 610, 1.15), (200, 620, .95), (300, 612, 1.05), (2290, 616, .95), (2480, 612, 1.1)):
        slab(unary_union([LineString([(x, y), (x, y - 84 * s)]).buffer(4.5 * s), leaf(x, y - 20, 50 * s, 12 * s, .9), leaf(x, y - 26, 50 * s, 12 * s, -.9)]), .16, .010, painted("stem", (.10, .36, .08), .5, .4), .003)
        slab(unary_union([rotate(oval(x, y - 122 * s, 8 * s, 18 * s), k * 30, origin=(x, y - 96 * s)) for k in range(12)]), .168, .010, painted("petal", (.98, .70, .05), .42, .2), .003); slab(Point(x, y - 96 * s).buffer(17 * s), .176, .012, painted("seeds", (.22, .10, .04), .7, .8), .005)
    done(sc, "summer")


def autumn(n):
    sc = begin(n); wall(painted("sky", (.88, .66, .42), .7, .25)); slab(Point(1385, 200).buffer(86, 96), .004, .014, painted("sun", (.97, .44, .12), .4, .2), .005)
    for x, y, s in ((1690, 120, .8), (2060, 90, .65)): slab(cloud(x, y, s), .012, .022, painted("cloud", (.93, .84, .72), .5, .3), .008)
    land(((.66, .36, .12), (.58, .26, .08), (.36, .30, .08)))
    fire = ((.80, .20, .05), (.90, .40, .05), (.84, .30, .05), (.94, .56, .08))
    leafy(1220, 528, 1.05, .108, fire); leafy(2400, 508, 1.25, .108, fire[::-1]); leafy(380, 528, .8, .108, fire[1:]); cottage(2130, 508, 1.1, .108, (.62, .20, .10), (.26, .16, .12), True); bare(130, 552, 1.05, .16)
    for x, y, s in ((2010, 606, .9), (2262, 612, 1.1), (2350, 616, .8)):
        for a in (-26, 26, 0): slab(oval(x + a * s, y - 26 * s, 26 * s, 30 * s), .16 + (.010 if a == 0 else 0), .026, painted("pumpkin", (.90, .34, .04), .4, .6), .010)
        slab(rect(x - 5 * s, y - 70 * s, x + 6 * s, y - 50 * s), .172, .012, painted("stalk", (.22, .30, .08), .5, .5), .003)
    by = random.Random(6)
    for _ in range(26): slab(leaf(by.randint(980, W - 30), by.randint(60, 470), 30, 9, by.uniform(0, 6.2)), .19, .006, painted(f"fall{by.randint(0, 3)}", by.choice(fire), .5, .4), .002)
    done(sc, "autumn")


def christmas(n):
    sc = begin(n, 0); wall(painted("night", (.020, .055, .17), .7, .4)); pale, snow = painted("pale", (.93, .88, .70), .4, .2), painted("snow", (.80, .86, .95), .6, .1)
    slab(Point(1370, 150).buffer(70, 96).difference(Point(1402, 132).buffer(62, 96)), .006, .016, pale, .005); dots(64, 7, .006, pale, (2.6, 3.6, 4.8), 14, 300, 900)
    for x, y, r in ((1150, 90, 15), (1500, 60, 13), (1960, 110, 15), (2060, 60, 12), (2330, 120, 14)): slab(star(x, y, r), .008, .010, painted("gold", GOLD, .32, .2), .003)
    land(((.07, .13, .32), (.17, .27, .50), (.66, .76, .90)))
    for x, y, s in ((310, 520, .72), (430, 532, .95), (1180, 536, .85), (1310, 544, 1.0), (2450, 502, 1.05)): fir(x, y, s, .108, (.05, .18, .20), snow)
    cottage(2170, 520, 1.15, .108, (.60, .13, .08), (.80, .86, .95), True)
    x, y, s = 1660, 590, 1.0
    slab(rect(x - 20, y - 60, x + 20, y + 14), .15, .02, painted("trunk", (.24, .12, .06), .5, 1), .005)
    for k, (w, b, t) in enumerate(((190, 40, 250), (156, 160, 356), (116, 274, 452))): slab(Polygon([(x - w, y - b), (x + w, y - b), (x, y - t)]).buffer(-10).buffer(18), .156 + .012 * k, .024, painted(f"t{k}", (.035, .24 + .03 * k, .12), .45, .6), .009)
    for k, (a, b, c) in enumerate(((-120, 66, 0), (-50, 84, 1), (28, 62, 2), (104, 80, 3), (-78, 128, 3), (62, 142, 0), (-6, 150, 1), (-88, 196, 2), (-28, 224, 0), (48, 208, 3), (84, 188, 1), (-46, 288, 3), (12, 300, 2), (56, 292, 0), (-12, 356, 1))):
        glow = ((1, .16, .10), (1, .66, .12), (.86, .92, 1), (.20, .52, 1))[c]; ball(x + a, y - b, 13, .20 + .012 * (b > 160) + .012 * (b > 274), mat(f"b{c}", glow, .18, 0, Emission_Color=(*glow, 1), Emission_Strength=.75), .9)
    slab(star(x, y - 480, 36, .48), .2, .018, mat("top", (1, .72, .16), .25, 0, Emission_Color=(1, .62, .14, 1), Emission_Strength=.8), .005)
    gift(1440, 612, 92, 66, .165, RED, GOLD); gift(1800, 612, 104, 58, .165, BLUE, SNOW); gift(1884, 604, 66, 92, .15, GOLD, RED); done(sc, "christmas")


def birthday(n):
    """On its own, to lie over whichever season it is."""
    sc = begin(n); toys.catcher(z=.12, size=8); colours = (RED, GOLD, BLUE, GREEN, PINK)
    for ax, bx, shift in ((960, 1760, 0), (1760, 2580, 2)):
        at = lambda t, ax=ax, bx=bx: (ax + (bx - ax) * t, -16 + 4 * 84 * t * (1 - t))
        slab(LineString([at(k / 40) for k in range(41)]).buffer(3), .15, .008, painted("string", (.35, .25, .22), .6, .3), .002)
        for k in range(11):
            (x1, y1), (x2, y2) = at((k + .1) / 11), at((k + .9) / 11); slab(Polygon([(x1, y1), (x2, y2), ((x1 + x2) / 2, (y1 + y2) / 2 + 62)]).buffer(-2).buffer(4), .156, .010, painted(f"flag{(k + shift) % 5}", colours[(k + shift) % 5], .45, .4), .003)
    tie = (1905, 470)
    for x, y, r, c in ((1800, 250, 60, RED), (1910, 190, 66, BLUE), (2010, 262, 58, GOLD)):
        slab(LineString([(x, y + r * 1.2), ((x + tie[0]) / 2 + 10, (y + tie[1]) / 2 + 24), tie]).buffer(2), .14, .005, painted("line", (.30, .22, .20), .6, .2), .001)
        slab(Polygon([(x - 10, y + r * 1.34), (x + 10, y + r * 1.34), (x, y + r * 1.12)]).buffer(2), .15, .010, painted(f"knot{x}", c, .3, .1), .003); o = ball(x, y, r, .19, mat(f"balloon{x}", c, .16, 0, Coat_Weight=1, Coat_Roughness=.05), .55); o.scale[1] = 1.16
    x, y = 1500, 596; white, pink, sky = painted("icing", (.94, .91, .87), .4, .1), painted("cake", (.90, .48, .56), .5, .3), painted("tier", (.38, .70, .82), .5, .3)
    slab(oval(x, y, 210, 20), .15, .014, painted("plate", CREAM, .3, .1), .005)
    drip = lambda left, right, top, deep, n: unary_union([rect(left, top, right, top + deep)] + [oval(left + (right - left) * (k + .5) / n, top + deep, (right - left) / n / 2, deep * (.75 + .45 * (k % 2))) for k in range(n)])
    slab(rect(x - 160, y - 124, x + 160, y - 4).buffer(4), .160, .036, pink, .010); slab(drip(x - 161, x + 161, y - 130, 26, 9).buffer(2), .192, .012, white, .005)
    slab(rect(x - 106, y - 226, x + 106, y - 126).buffer(4), .160, .036, sky, .010); slab(drip(x - 107, x + 107, y - 232, 22, 7).buffer(2), .192, .012, white, .005)
    for k in range(7): ball(x - 126 + k * 42, y - 34, 10, .2, painted(f"sweet{k % 5}", colours[k % 5], .3, .1), .8)
    for k in range(5):
        cx = x - 72 + k * 36; slab(rect(cx - 6, y - 286, cx + 6, y - 226), .17, .012, painted(f"candle{k}", colours[k], .4, .3), .004); slab(unary_union([Point(cx, y - 300).buffer(8), Polygon([(cx - 7, y - 303), (cx + 7, y - 303), (cx, y - 326)])]).buffer(1), .172, .010, mat("flame", (1, .60, .10), .4, 0, Emission_Color=(1, .55, .10, 1), Emission_Strength=1.4), .004)
    by = random.Random(5)
    for k in range(34):
        a, b = by.randint(1000, 2500), by.randint(90, 420); slab(rotate(rect(a - 7, b - 11, a + 7, b + 11), by.randint(0, 180)), .2, .005, painted(f"bit{k % 5}", colours[k % 5], .4, .2), .0015)
    done(sc, "birthday")


if __name__ == "__main__":
    (HERE / "renders").mkdir(exist_ok=True)
    for each in sys.argv[1].split(","): globals()[each](int(sys.argv[2]) if len(sys.argv) > 2 else 48)
