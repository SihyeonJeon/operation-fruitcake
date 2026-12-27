"""The bare sweater: ground, dots, one zigzag band, tinsel. All lengths are in units of a drawing 1269 wide and 900 high,
and the outline is 8 to 13 units thick, toward the low end of 0.7% to 1.4% of its width."""
import math
import random
from functools import lru_cache

from .ink import INK, Drawing, brush, moved, oval, shape, trace

WIDTH, HEIGHT = 1269, 900
GROUND, SHADE, DOT, BAND = "#9ba2eb", "#737bd3", "#1a6c52", "#f9feff"
TINSEL = ("#ce2660", "#2d6c57", "#f0c669", "#ffffff")
THIN, THICK = 8, 13
SHARES = (20, 16, 10, 54)  # how often each tinsel color comes up

BODY = ("462,118! 420,150 398,250 400,360 412,458! 392,560 356,668 343,760 366,834 440,868 560,880 690,866 800,848 900,856 "
        "968,866 992,820 994,720 982,560 966,440 968,360! 992,250 968,150 930,112! 700,150")
LEFT = "470,120! 372,168 286,268 226,372 166,470 88,570 36,662! 90,752 146,784! 236,716 326,606 414,458! 440,300"
RIGHT = "920,108! 1010,160 1090,248 1148,350 1166,440 1198,560 1246,684! 1206,768 1138,806! 1050,724 990,608 966,440! 950,280"
# what an outline shows of those three
OUTLINES = ("512,100 470,116 372,168 286,268 226,372 166,470 88,570 36,662", "150,784 236,716 326,606 412,462",
            "888,96 920,107 1010,160 1090,248 1148,350 1166,440 1198,560 1246,684", "1138,808 1050,724 1002,632 988,596",
            "413,456 392,560 356,668 343,760 366,834 440,868 560,880 690,866 800,848 900,856 968,866 992,820 994,720 982,560 966,440 962,372")
SEAM = "416,316 410,360 408,400 412,448"
CUFFS = ((98, 734, 80, 26, 38), (1188, 758, 74, 23, -36))  # x, y, half width, half height, turn
COLLAR = (706, 122, 236, 62)
DOTS = ((236, 440), (300, 330), (352, 238), (330, 470), (222, 598), (134, 640), (262, 664), (460, 330), (452, 446), (520, 268), (566, 408), (640, 330),
        (752, 312), (700, 432), (846, 292), (836, 420), (912, 356), (1016, 232), (1040, 372), (1106, 300), (1090, 596), (1172, 640), (1054, 668),
        (448, 612), (408, 740), (520, 700), (560, 816), (648, 640), (690, 780), (782, 662), (848, 800), (926, 638), (948, 768), (440, 838))


def regions():
    """Where things may lie: the garment without its collar and its cuffs."""
    body = trace("500,226! 440,176 408,250 406,360 420,458! 402,560 368,668 356,760 378,824 440,854 560,866 690,852 800,834 900,842 "
                 "958,850 978,820 980,720 968,560 954,440 958,360! 978,250 950,170 900,226! 706,262", True)
    left = trace("478,150! 380,182 298,278 238,382 180,478 104,582! 226,692! 316,596 402,452! 430,300", True)
    right = trace("930,140! 1002,172 1080,256 1136,356 1154,444 1180,560 1206,630! 1086,728! 1004,606 976,440! 958,280", True)
    return body, left, right


def silhouette():
    return [trace(BODY, True), trace(LEFT, True), trace(RIGHT, True)]


def zigzag(line, count, swing, thick):
    """A band of even thickness that zigzags along a straight line."""
    (x0, y0), (x1, y1) = line
    long = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5
    ux, uy = (x1 - x0) / long, (y1 - y0) / long
    rnd = random.Random(f"band/{line}")
    top, low = [], []
    for k in range(count + 1):
        along, across = k / count * long + rnd.uniform(-5, 5), swing * (1 if k % 2 else -1) + rnd.uniform(-5, 5)
        for edge, off in ((top, -thick / 2), (low, thick / 2)):
            edge.append((x0 + ux * along - uy * (across + off), y0 + uy * along + ux * (across + off), True))
    return top, low


def fringe(seed, spots, thin, thick, step=0, dry=1.0):
    """Tinsel: every tuft is its own stroke of color, some with an ink stroke beside it."""
    rnd, out = random.Random(seed), []
    for n, (x, y, dx, dy) in enumerate(spots):
        long = rnd.uniform(.72, 1.1)
        dx, dy = dx * long, dy * long
        bend = rnd.uniform(-.14, .14)
        middle = (x + dx * .5 - dy * bend, y + dy * .5 + dx * bend, False)
        tuft = [(x, y, False), middle, (x + dx, y + dy, False)]
        color = rnd.choices(TINSEL, SHARES)[0]
        out.append(f'<path fill="{color}" d="{brush(tuft, thin, thick, f"{seed}/{n}", dry=0, step=step, taper=True)}"/>')
        if rnd.random() < .6:
            side = rnd.choice((-1, 1)) * thick * .55
            size = (dx * dx + dy * dy) ** .5
            ox, oy = -dy / size * side, dx / size * side
            line = [(px + ox + dx * .12, py + oy + dy * .12, False) for px, py, _ in tuft]
            out.append(f'<path fill="{INK}" d="{brush(line, 3, 5.5, f"{seed}/ink/{n}", dry=dry, step=step, taper=True)}"/>')
    return "".join(out)


def ring(cx, cy, rx, ry, start, stop, count, inner, outer, seed, lift=0):
    """Tuft roots along part of an ellipse, pointing away from its middle."""
    rnd, out = random.Random(seed), []
    for k in range(count):
        a = math.radians(start + (stop - start) * (k + rnd.uniform(-.3, .3)) / max(1, count - 1))
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        dx, dy = math.cos(a) * .8, math.sin(a) + lift
        lean = rnd.uniform(-.38, .38)
        dx, dy = dx * math.cos(lean) - dy * math.sin(lean), dx * math.sin(lean) + dy * math.cos(lean)
        x, y = x + rnd.uniform(-5, 5), y + rnd.uniform(-9, 9)
        size = math.hypot(dx, dy) or 1
        long = rnd.uniform(inner, outer)
        out.append((x, y, dx / size * long, dy / size * long))
    return out


def cuff(cx, cy, rx, ry, turn, seed):
    mouth = moved(oval(0, 0, rx, ry), cx, cy, turn=turn)
    rnd, spots = random.Random(seed), []
    for row in range(2):
        for k in range(23):
            along = (k / 22 * 2 - 1) * rx * 1.02
            lean = along / rx
            spots.append((along, -8 + abs(lean) * 10, lean * 34 + rnd.uniform(-6, 6), -(62 - abs(lean) * 24)))
    roots = [(*moved([(x, y, False)], cx, cy, turn=turn)[0][:2], *moved([(dx, dy, False)], turn=turn)[0][:2]) for x, y, dx, dy in spots]
    base = moved([(-rx, 0, False), (-rx * .9, -44, False), (0, -58, False), (rx * .9, -44, False), (rx, 0, False), (0, 10, False)], cx, cy, turn=turn)
    return (f'<path fill="#ffffff" d="{shape(base)}"/>' + fringe(seed, roots, 6, 10)
            + f'<path fill="{INK}" d="{shape(mouth)}{brush(mouth, 6, 11, seed, closed=True)}"/>')


@lru_cache(maxsize=1)
def bare():
    """(under, over): everything beneath the presents, and the tinsel, which lies on top of the ground only."""
    out = []
    add = lambda spec, color, more="": out.append(f'<path fill="{color}"{more} d="{shape(spec)}"/>')
    ink = lambda spec, thin, thick, name, **more: out.append(f'<path fill="{INK}" d="{brush(spec, thin, thick, name, **more)}"/>')
    for spec in (LEFT, RIGHT, BODY):
        add(spec, GROUND)
    # flat shade: along the hem, inside the sleeves, under the tinsel
    out.append('<g clip-path="url(#garment)">')
    add("330,690! 372,742 398,800 470,832 580,846 700,828 800,806 880,812 1000,832! 1000,900! 330,900!", SHADE)
    add("414,452! 330,596 236,712 158,806! 120,760 206,682 300,560 356,470", SHADE)
    add("960,440! 1000,560 1068,664 1150,760 1136,836! 1040,740 975,600", SHADE)
    add("500,150! 484,208 520,240 566,262 620,264 660,290 720,280 770,292 820,266 870,262 912,232 936,206 910,150!", SHADE)
    rnd = random.Random("dots")
    for x, y in DOTS:
        out.append(f'<path fill="{DOT}" d="{shape(oval(x, y, rnd.uniform(11.5, 14), rnd.uniform(12, 15), rnd.uniform(0, 90)), step=3.5)}"/>')
    out.append("</g>")
    for name, line, count, swing, thick in (("left", ((150, 452), (424, 548)), 7, 26, 40), ("body", ((398, 522), (984, 520)), 12, 27, 42),
                                            ("right", ((960, 540), (1196, 478)), 6, 26, 40)):
        top, low = zigzag(line, count, swing, thick)
        out.append(f'<g clip-path="url(#{name})">')
        out.append(f'<path fill="{BAND}" d="M{"L".join(f"{x:.0f} {y:.0f}" for x, y, _ in top + low[::-1])}z"/>')
        ink(top, 5, 9, f"{name}/top")
        ink(low, 6, 10, f"{name}/low")
        out.append("</g>")
    for k, line in enumerate(OUTLINES):
        ink(line, THIN, THICK, f"outline/{k}", dry=1.3)
    ink(SEAM, 2.5, 6, "seam", dry=1.6)
    for k, (x, y, a, b) in enumerate(((968, 700, -26, 4), (372, 812, 60, 30))):
        d = Drawing(f"garment/{k}")
        d.hatch(x, y, a, b, 6, thin=3, thick=5)
        out += d.out
    for k, spec in enumerate(CUFFS):
        out.append(cuff(*spec, f"cuff/{k}"))
    # the neck: a dark opening inside a ring of tinsel
    cx, cy, rx, ry = COLLAR
    add(oval(cx, cy, rx * .8, ry * .74), "#ffffff")
    out.append(fringe("collar/back", ring(cx, cy - 26, rx * .82, ry * .5, 174, 366, 92, 46, 68, "back", -.55), 6, 10))
    out.append(fringe("collar/inner", ring(cx, cy - 8, rx * .6, ry * .3, 178, 362, 54, 30, 48, "inner", -.6), 5, 9))
    add(oval(cx, cy - 6, rx * .5, ry * .22), INK)
    out.append(fringe("collar/middle", ring(cx, cy + 6, rx * .62, ry * .34, -4, 184, 70, 44, 70, "middle", .3), 6, 10))
    out.append(fringe("collar/front", ring(cx, cy + 30, rx * .86, ry * .7, -8, 188, 104, 54, 84, "front", .45), 6, 10))
    return "".join(out)
