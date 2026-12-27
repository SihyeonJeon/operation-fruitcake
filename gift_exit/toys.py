"""The things on the sweater: one stuffed toy for each present of the invented household, and a wrapped parcel with
a hang tag for everything else. Every drawing hangs from its pin at (0, 0)."""
import math
import random
from functools import lru_cache

from .ink import INK, Drawing, Outline, mirror, moved, oval, trace

RED, WINE, YELLOW, ORANGE = "#cf1f5d", "#93133e", "#f9c761", "#ffae62"
GREEN, COAL, FUR, GOLD, WHITE = "#1a6c52", "#434545", "#f7e4ea", "#ddb35b", "#ffffff"


def both(draw, spec, *args, **more):
    draw.part(spec, *args, **more)
    draw.part(mirror(spec), *args, **more)


def eye(d, x, y, r=8):
    """A button sewn on with a cross."""
    d.part(oval(x, y, r), WHITE, 3, 5, edge=False)
    d.line([(x - r * .4, y - r * .4, False), (x + r * .4, y + r * .4, False)], 2.5, 3.5, dry=0)
    d.line([(x + r * .4, y - r * .4, False), (x - r * .4, y + r * .4, False)], 2.5, 3.5, dry=0)


def bell(d, x, y, r=14):
    d.part(oval(x, y, r), YELLOW, 4, 8)
    d.line([(x - r * .75, y + r * .1, False), (x, y + r * .3, False), (x + r * .75, y + r * .1, False)], 2.5, 4, dry=0)
    d.line([(x, y + r * .3, False), (x, y + r * .85, False)], 3.5, 5, dry=0)


def spark(d, x, y, r, color=YELLOW):
    q = r * .26
    d.fill([(x, y - r, True), (x + q, y - q, True), (x + r, y, True), (x + q, y + q, True),
            (x, y + r, True), (x - q, y + q, True), (x - r, y, True), (x - q, y - q, True)], color)


def moose_waffle_maker(d):
    # the cord and its plug
    d.cord("78,186 104,196 116,176 104,160 98,140", COAL, 5)
    d.part("88,120! 109,120! 110,142! 87,142!", COAL, 4, 7)
    d.line("93,119 93,106", 4, 5, dry=0)
    d.line("104,119 104,106", 4, 5, dry=0)
    both(d, "-22,40 -40,34 -58,30 -70,2! -78,22 -86,-6! -96,18 -112,-2! -116,34 -98,62 -62,70 -34,62", FUR)
    d.hatch(-94, 56, 34, 6, 5)
    d.hatch(66, 60, 34, -6, 5)
    # the lower plate, with the waffle in it
    d.part("-86,166 -60,146 0,138 60,146 86,166 84,196 50,216 0,222 -50,216 -84,196", COAL)
    d.part("-24,214! 24,214! 20,238 -20,238", RED, 4, 8)
    d.part(oval(0, 172, 72, 27), YELLOW, 4, 8, edge=False)
    for x in (-42, -14, 14, 42):
        d.line([(x * .8, 150 + abs(x) * .06, False), (x * 1.12, 194 - abs(x) * .12, False)], 3.5, 6)
    d.line("-64,165 0,161 64,165", 3.5, 6)
    d.line("-66,180 0,181 66,180", 3.5, 6)
    # the lid is the face
    both(d, "-36,62 -62,58 -78,72 -58,86 -38,80", ORANGE, 4, 8)
    d.part("0,6 34,16 46,44 42,76 60,102 56,132 28,146 0,148 -28,146 -56,132 -60,102 -42,76 -46,44 -34,16", ORANGE)
    d.part("0,84 34,88 54,108 48,130 24,140 0,142 -24,140 -48,130 -54,108 -34,88", GOLD, 3, 6, edge=False)
    d.fill(oval(-22, 104, 8, 11, 20), INK)
    d.fill(oval(22, 104, 8, 11, -20), INK)
    d.line("-30,124 -10,132 10,132 30,124", 3, 6)
    eye(d, -18, 56, 10)
    eye(d, 18, 56, 10)
    d.seam("0,16 1,46", gap=9, long=9)
    d.hatch(26, 78, 12, -20, 4)


def trout_plaque(d):
    d.part("-104,14 -60,-6 0,-12 60,-6 104,14 112,60 104,106 60,124 0,130 -60,124 -104,106 -112,60", GOLD)
    d.line("-90,24 -50,8 0,4 50,8 90,24 97,60 90,96 50,110 0,115 -50,110 -90,96 -97,60", 2.5, 5, closed=True)
    d.hatch(34, 119, 40, -9, 6)
    d.part("-66,62 -92,40 -112,22! -104,58 -114,96! -88,82", RED, 4, 9)
    d.part("-12,34 8,8! 30,18 38,32", RED, 4, 8, edge=False)
    # the fish bends its head off the board and sings
    fish = "-72,62 -40,38 0,28 40,28 74,14 108,-14! 96,14! 122,26! 100,56 66,84 20,92 -30,86"
    d.part(fish, GREEN)
    d.fill("-62,68 -30,72 20,76 66,66 104,36 116,28 98,54 64,79 20,87 -30,81", FUR)
    d.line("-66,65 -30,71 20,75 66,65 100,38", 2.5, 4.5)
    d.fill("95,15! 107,-9! 110,8 119,24!", WINE)
    d.line("108,-14 96,14 122,26", 3, 6)
    d.line("62,26 56,44 64,64", 3, 6)
    d.part("20,64 44,72 34,96 18,86", RED, 3, 6, edge=False)
    for x, y in ((-44, 54), (-24, 44), (-10, 58), (8, 42), (26, 52), (40, 40), (-30, 62)):
        d.fill(oval(x, y, 4.5), YELLOW)
    d.seam("-50,77 -30,81 20,85 50,78", gap=13, long=8)
    eye(d, 80, 26, 9)
    d.part(oval(-70, 102, 11, 9), RED, 3, 6, edge=False)
    for x, y in ((-62, 24), (-34, 12)):
        d.fill(oval(x, y + 12, 7, 5, -20), INK)
        d.line([(x + 6, y + 10, False), (x + 7, y - 12, False)], 3, 4, dry=0)
    d.line("-55,12 -40,7 -27,0", 5, 7, dry=0)


def earbuds(d):
    d.cord("-7,86 -10,30 0,0 10,30 7,86", GREEN, 6, 4)  # the loop it hangs by
    d.part("-54,96 -50,68 0,60 50,68 54,96 50,120 0,124 -50,120", FUR)
    d.line("-40,82 0,76 40,82", 2.5, 4)
    bud = "-14,96! -15,58 -36,58 -48,40 -40,18 -18,14 0,28 -1,64 -1,96!"
    both(d, moved(bud, -7, 8), WHITE)
    for side in (-1, 1):
        d.part(oval(side * 49, 36, 11, 15, side * 14), COAL, 3, 6)
        d.fill(oval(side * 20, 36, 4, 7), COAL)
    d.part("-60,102 -54,96 0,98 54,96 60,102 62,136 48,160 0,166 -48,160 -62,136", WHITE)
    d.line("-60,116 0,121 60,116", 3, 5)
    d.fill(oval(0, 137, 6), GREEN)
    d.line(oval(0, 137, 7), 2, 3.5, closed=True, dry=0)
    d.hatch(22, 158, 30, -16, 5)
    d.seam("-52,126 -46,146 -34,157", gap=11, long=8)


def leopard_leggings(d):
    leg = "-52,-4! 0,2 52,-4! 60,60 58,120 52,192! 14,196! 10,120 0,62! -10,120 -14,196! -52,192! -58,120 -60,60"
    d.part(leg, ORANGE)
    rnd = random.Random("spots")
    for x, y in ((-40, 38), (-14, 34), (14, 40), (40, 36), (-28, 62), (28, 64), (-44, 86), (-22, 92), (22, 90), (45, 88),
                 (-35, 116), (34, 116), (-46, 142), (-22, 140), (24, 142), (45, 144), (-33, 166), (32, 168)):
        d.fill(oval(x, y, 6, 5), GOLD)
        turn, r = rnd.uniform(0, 360), rnd.uniform(8, 10)
        ring = trace(oval(0, 0, r, r * .8), True, 3)
        n = len(ring)
        for a, b in ((0, .36), (.48, .84)):
            d.line(moved([(*p, False) for p in ring[int(a * n):int(b * n)]], x, y, turn=turn), 3.5, 6)
    d.part("-53,-6! 0,0 53,-6! 56,18 0,24 -56,18", WINE, 4, 8, edge=False)
    d.line("0,24 0,60", 3, 5)
    d.seam("-52,182 -33,185 -15,186", gap=9, long=7)
    d.seam("15,186 33,185 52,182", gap=9, long=7)
    d.hatch(40, 126, 8, -52, 6)


def bath_set(d):
    d.part("-48,58 -52,36 -44,28 -26,28 -18,36 -20,58 -16,132! -56,132!", FUR, 5, 9)
    d.part("-46,14! -24,14! -24,30! -46,30!", WHITE, 4, 7)
    d.part("-60,36! -10,36! -14,132! -56,132!", RED)
    d.part("-58,8 -34,4 -26,8 -28,18 -58,16", WHITE, 4, 7)
    d.part("-52,66! -19,66! -20,100! -51,100!", WHITE, 3, 5, edge=False)
    # the puff
    d.part("20,2 40,6 58,0 68,18 82,30 76,48 78,66 58,72 44,82 28,72 10,70 10,52 0,38 12,22", ORANGE)
    d.line("30,40 36,30 48,34 48,46 36,52 24,42 28,24 48,20 62,34 58,54 42,64 22,58", 3, 5)
    # the jar
    d.part("8,92! 66,92! 68,132! 6,132!", YELLOW, 5, 9)
    d.part("2,80! 72,80! 72,94! 2,94!", COAL, 4, 7)
    # a tray with a bow
    d.part("-84,120! 84,120! 74,160 68,172 -68,172 -74,160", GREEN)
    d.part("0,146 -30,130 -38,146 -30,162", FUR, 4, 7, edge=False)
    d.part("0,146 30,130 38,146 30,162", FUR, 4, 7, edge=False)
    d.part(oval(0, 146, 8), FUR, 3, 6, edge=False)
    d.hatch(44, 166, 26, -8, 5)
    d.seam("-66,161 -30,163 30,163", gap=13, long=7, color=WHITE, cross=False)
    for x, y, r in ((-36, 83, 14), (36, 113, 12), (-78, 60, 15), (-70, 96, 10), (2, 14, 13), (56, 22, 10), (76, 104, 10), (24, 56, 8)):
        spark(d, x, y, r + 4, INK)
        spark(d, x, y, r, YELLOW if x != 56 else WHITE)


def running_shoes(d):
    def shoe(dx, dy, turn, body, flash):
        at = lambda spec: moved(spec, dx, dy, turn=turn)
        d.part(at("-82,46! -80,8 -70,-14 -52,-10 -30,-16! -6,6 24,22 60,30 80,48!"), body)
        d.part(at("-86,42! -40,50 20,50 84,42! 88,58 76,70 -76,70 -88,60"), WHITE, 5, 10)
        d.fill(at("-62,38! -36,8 -16,12! -30,30 -34,46!"), flash)
        d.fill(at("-24,46! -14,30 0,22! 6,30 0,46!"), flash)
        d.part(at("36,26 60,30 80,48! 40,47!"), flash, 3, 6, edge=False)
        for k in range(4):
            d.line(at([(-24 + k * 14, -2 + k * 7, False), (-10 + k * 14, -9 + k * 7, False)]), 5, 8, dry=0)
        d.line(at("-72,40 -74,10 -66,-4"), 3, 5)
        d.seam(at("-70,60 0,62 74,58"), gap=17, long=8, cross=False)
    shoe(44, 18, -9, RED, YELLOW)
    shoe(22, 84, 3, YELLOW, RED)
    d.hatch(-36, 122, 40, 4, 5)


def hammock(d):
    for side in (-1, 1):
        flip = (lambda spec: spec) if side < 0 else mirror
        d.part(flip("-108,34! -92,34! -90,128! -112,128!"), GOLD, 4, 8)
        d.part(flip("-100,-14! -88,10 -78,20! -86,22 -74,46 -66,56! -100,60 -118,54! -114,44 -114,22! -120,20! -110,6"), GREEN, 5, 10)
        d.line(flip("-104,62 -106,96"), 2.5, 4)
    for x, y in ((-94, 28), (-100, 46), (98, 24), (90, 44)):
        d.line([(x - 7, y - 3, False), (x, y + 2, False), (x + 7, y - 3, False)], 2.5, 4, dry=0)
    d.line("-92,72 -78,74 -66,78", 5, 8)
    d.line("92,72 78,74 66,78", 5, 8)
    # the cloth sags between them, over a line that the pin holds
    d.line("-94,36 -40,8 0,0 40,8 94,36", 4, 6)
    d.part("-70,70 -36,88 0,93 36,88 70,70 62,104 34,128 0,134 -34,128 -62,104", RED)
    d.fill("-53,84 -38,89 -32,122 -42,117", YELLOW)
    d.fill("-11,95 11,95 10,128 -10,128", YELLOW)
    d.fill("53,84 38,89 32,122 42,117", YELLOW)
    d.part("-70,68 -36,80 0,85 36,80 70,68 36,96 0,102 -36,96", WINE, 4, 8, edge=False)
    d.part("-62,68 -48,58 -30,62 -24,76 -38,84 -54,80", FUR, 4, 7, edge=False)
    for x in range(-44, 45, 11):
        y = 131 - abs(x) * .22
        d.line([(x, y, False), (x + 1, y + 13, False)], 3, 5, dry=0)


def sequined_scarf(d):
    d.part("8,34! 50,40! 62,100 54,168! 12,166! 18,100", WINE)
    d.part("-10,34! -50,38! -66,110 -58,196! -14,198! -20,110", RED)
    d.part("-58,20 -34,-4 0,-10 34,-4 58,20 52,46 26,56 0,58 -26,56 -52,46", RED)
    d.part("-30,20 0,12 30,20 0,30", COAL, 4, 7, edge=False)

    def scales(rows, tones):
        for r, (y, x0, x1) in enumerate(rows):
            count = max(1, round((x1 - x0) / 13))
            for k in range(count):
                x = x0 + (x1 - x0) * (k + (.5 if r % 2 == 0 else .25)) / count
                d.fill(oval(x, y + 2, 5, 4.5), tones[(k + r) % len(tones)])
                d.line([(x - 6, y, False), (x, y + 7, False), (x + 6, y, False)], 2.2, 3.4, dry=0)
    scales([(y, -54 - (y - 50) * .06, -16 - (y - 50) * .03) for y in range(64, 190, 13)], (YELLOW, FUR, ORANGE))
    scales([(y, 18, 55) for y in range(62, 160, 13)], (ORANGE, YELLOW, FUR))
    scales([(38, -40, 40), (47, -26, 26)], (YELLOW, FUR, ORANGE))
    d.line("-44,16 -20,2 0,-1 20,2 44,16", 2.5, 4)
    for x, y in ((-54, 208), (-36, 212), (-17, 209), (17, 178), (34, 181), (51, 179)):
        bell(d, x, y, 11)


def reindeer_phone_case(d):
    d.part("-52,8 -46,-2 0,-6 46,-2 52,8 54,96 52,186 44,196 0,200 -44,196 -52,186 -54,96", GREEN, 6, 12)
    d.part("-42,12 -36,6 -8,6 -4,12 -4,44 -8,50 -36,50 -42,44", COAL, 4, 7, edge=False)
    for x, y in ((-31, 18), (-15, 37), (-31, 38)):
        d.fill(oval(x, y, 7), WHITE)
        d.fill(oval(x, y, 4), INK)
    # antlers reach past the edge
    antler = "-16,94 -30,82 -56,84 -70,66 -64,60! -52,70 -52,52 -44,50! -40,68 -26,70 -24,56 -16,56! -12,76 -6,90"
    both(d, antler, FUR, 4, 8)
    both(d, "-34,106 -62,94 -72,108 -56,120 -36,120", ORANGE, 4, 8)
    d.part("0,82 30,88 40,112 36,140 24,168 0,176 -24,168 -36,140 -40,112 -30,88", ORANGE)
    d.fill("0,138 20,144 22,160 0,170 -22,160 -20,144", FUR)
    d.part(oval(0, 143, 15, 13), RED, 4, 8, edge=False)
    d.fill(oval(-5, 138, 4, 3), WHITE)
    d.line("-10,162 0,166 10,162", 3, 4)
    eye(d, -17, 114, 8)
    eye(d, 17, 114, 8)
    d.hatch(24, 150, 10, -26, 4)
    d.seam("0,86 1,104", gap=8, long=8)
    d.seam("-40,185 0,189 40,185", gap=12, long=7, cross=False)


def farming_game(d):
    # a little screen with a farm on it
    d.part("-88,6 -82,-6 0,-10 82,-6 88,6 88,104 82,116 0,120 -82,116 -88,104", COAL, 6, 12)
    d.part("-74,8! 74,8! 74,102! -74,102!", FUR, 4, 7, edge=False)
    d.fill(oval(48, 28, 13), YELLOW)
    d.line(oval(48, 28, 13), 2.5, 4, closed=True)
    d.part("-74,62! -30,56 20,60 74,54! 74,102! -74,102!", GREEN, 3, 6, edge=False)
    for x0, x1 in ((4, -20), (18, 14), (32, 48), (46, 82)):
        d.line([(x0, 60, False), (max(-72, min(72, x1)), 100 if x1 < 72 else 88, False)], 4, 6, color=YELLOW, dry=0)
    d.part("-62,46! -36,18! -8,46! -8,80! -62,80!", RED, 4, 8, edge=False)
    d.line("-68,48 -36,15 -2,48", 6, 8, color=WHITE, dry=0)
    d.line("-70,51 -36,12 0,51", 3, 5)
    d.part("-46,56! -24,56! -24,80! -46,80!", WHITE, 3, 5, edge=False)
    d.line("-46,56 -24,80", 2.5, 3.5, dry=0)
    d.line("-24,56 -46,80", 2.5, 3.5, dry=0)
    d.seam("-82,14 -83,60 -82,104", gap=14, long=7, color=WHITE, cross=False)
    d.seam("82,14 83,60 82,104", gap=14, long=7, color=WHITE, cross=False)
    # and the thing you play it with
    d.part("-50,104 -26,98 0,102 26,98 50,104 68,140 66,170 48,174 28,150 0,148 -28,150 -48,174 -66,170 -68,140", WHITE)
    d.fill("-41,118! -33,118! -33,125! -26,125! -26,133! -33,133! -33,140! -41,140! -41,133! -48,133! -48,125! -41,125!", INK)
    for x, y, c in ((36, 118, YELLOW), (48, 129, RED), (24, 129, GREEN), (36, 140, ORANGE)):
        d.fill(oval(x, y, 7), INK)
        d.fill(oval(x, y, 4.6), c)
    d.part(oval(-10, 136, 9, 8), COAL, 3, 5, edge=False)
    d.part(oval(10, 136, 9, 8), COAL, 3, 5, edge=False)


def glowing_mug(d):
    rays = [(-88, 74, -72, 76), (-82, 34, -66, 42), (-60, 0, -50, 14), (62, -4, 50, 12), (94, 28, 80, 38),
            (-84, 118, -68, 112), (-62, 160, -52, 148), (62, 162, 52, 148)]
    d.part("0,-10 48,0 84,30 98,76 84,124 46,150 0,158 -46,150 -78,124 -88,76 -76,30 -46,0", YELLOW, 1.5, 3)
    for ax, ay, bx, by in rays:
        d.line([(ax, ay, False), (bx, by, False)], 5, 8, color=WHITE, dry=0)
    d.part("48,58 76,50 90,74 78,104 48,112 48,96 66,92 72,76 64,66 48,74", COAL, 5, 9)
    d.part("-52,40! 52,40! 50,100 44,138 0,144 -44,138 -50,100", COAL)
    d.part(oval(0, 40, 52, 13), ORANGE, 4, 8, edge=False)
    d.fill(oval(0, 43, 40, 7), YELLOW)
    # its light, and the signal it waits for
    d.line("-46,126 0,133 46,126", 6, 9, color=YELLOW, dry=0)
    d.fill(oval(0, 108, 6), YELLOW)
    for r in (15, 26, 37):
        d.line([(-r * .75, 108 - r * .7, False), (0, 108 - r, False), (r * .75, 108 - r * .7, False)], 5, 6.5, color=YELLOW, dry=0)
    d.seam("-46,54 -43,96 -39,122", gap=13, long=8, color=WHITE)
    d.line("-20,28 -26,14 -16,6 -22,-6", 4, 6)
    d.line("20,28 14,14 24,6 18,-6", 4, 6)


def pine_candle(d):
    d.line("-76,72 -70,20 -34,-2 0,-6 34,-2 70,20 76,72", 7, 11)
    for x, y, h in ((-30, 52, 34), (0, 50, 42), (31, 52, 32)):
        d.line([(x, y + 8, False), (x, y - 10, False)], 4, 6, dry=0)
        d.part([(x, y - 6, False), (x - 11, y - 16, False), (x - 6, y - 6 - h * .6, False), (x + 2, y - 8 - h, True),
                (x + 10, y - 8 - h * .5, False), (x + 10, y - 14, False)], ORANGE, 3, 6)
        d.fill(oval(x + 1, y - 14, 4, 7), YELLOW)
    d.part("-84,74! 84,74! 76,140 68,206 40,214 0,217 -40,214 -68,206 -76,140", WHITE)
    d.part(oval(0, 74, 86, 21), GOLD, 5, 10)
    d.part(oval(0, 74, 72, 14), GREEN, 3, 6, edge=False)
    for x in (-30, 0, 31):
        d.line([(x, 76, False), (x, 58, False)], 4, 6, dry=0)
    d.line("-80,104 -40,113 0,115 40,113 80,104", 3, 6)
    d.line("-71,194 -36,201 0,203 36,201 71,194", 3, 6)
    d.part("0,116! 20,142 12,141! 30,166 18,164! 36,190! -36,190! -18,164! -30,166! -12,141! -20,142!", GREEN, 4, 7, edge=False)
    d.fill("-6,190! 6,190! 6,200! -6,200!", GOLD)
    d.hatch(52, 186, 14, -54, 7)
    both(d, "-84,64 -74,60 -70,74 -78,82 -88,76", COAL, 3, 6)


SEEDED = {
    "waffle maker shaped like a moose": moose_waffle_maker,
    "singing trout wall plaque": trout_plaque,
    "wireless earbuds": earbuds,
    "leopard print yoga leggings": leopard_leggings,
    "glitter bath and body set": bath_set,
    "neon running shoes": running_shoes,
    "camping hammock": hammock,
    "sequined scarf with bells": sequined_scarf,
    "phone case with a plush reindeer": reindeer_phone_case,
    "farming game, digital gift": farming_game,
    "smart mug that glows": glowing_mug,
    "pine candle the size of a bucket": pine_candle,
}

# Capital letters as strokes on a grid 4 wide and 6 high.
LETTERS = {
    "A": "06 20 46|14 34", "B": "06 00 30 42 33 03|33 45 36 06", "C": "41 20 02 04 26 45", "D": "00 06 26 44 42 20 00", "E": "40 00 06 46|03 33",
    "F": "40 00 06|03 33", "G": "41 20 02 04 26 45 43 23", "H": "00 06|40 46|03 43", "I": "20 26", "J": "40 45 26 05", "K": "00 06|40 03 46",
    "L": "00 06 46", "M": "06 00 23 40 46", "N": "06 00 46 40", "O": "20 02 04 26 44 42 20", "P": "06 00 30 42 33 03", "Q": "20 02 04 26 44 42 20|34 56",
    "R": "06 00 30 42 33 03|23 46", "S": "41 20 01 23 45 26 05", "T": "00 40|20 26", "U": "00 04 26 44 40", "V": "00 26 40", "W": "00 16 23 36 40",
    "X": "00 46|40 06", "Y": "00 23 40|23 26", "Z": "00 40 06 46", "0": "20 02 04 26 44 42 20|24 22", "1": "11 20 26", "2": "01 20 42 06 46",
    "3": "00 40 23 44 26 05", "4": "36 30 04 44", "5": "40 00 02 32 44 26 05", "6": "40 02 04 26 44 23 03", "7": "00 40 16",
    "8": "20 01 45 26 05 41 20", "9": "06 44 42 20 02 23 43", "&": "46 01 20 31 04 26 44", "'": "20 21", "-": "03 43", "?": "01 20 41 23 24|25 26", ".": "25 26",
}


def words_for_tag(item, width=10, lines=2):
    """The item's first words, as many as two short lines take."""
    out = [""]
    for word in item.upper().replace(",", " ").split():
        if out[-1] and len(out[-1]) + 1 + len(word) > width:
            if len(out) == lines:
                break
            out.append("")
        out[-1] = (out[-1] + " " + word).strip()[:width]
    return [line for line in out if line]


def letter(d, text, x, y, size, turn):
    """Letters in the drawing's own hand; a script this alphabet lacks is set in the browser's font."""
    if any(c not in LETTERS and c != " " for c in text):
        from html import escape
        d.out.append(f'<text x="{x:.0f}" y="{y + size:.0f}" font-size="{size * 1.2:.0f}" text-anchor="middle" fill="{INK}" '
                     f'transform="rotate({turn} {x:.0f} {y:.0f})">{escape(text)}</text>')
        return
    unit = size / 6
    left = -(len(text) * 5.6 - 1.6) * unit / 2
    for k, c in enumerate(text):
        for stroke in LETTERS.get(c, "").split("|") if c != " " else ():
            spots = [(left + (k * 5.6 + int(p[0])) * unit, int(p[1]) * unit, len(c) == 1 and c in "AEFHIKLMNTVWXYZ147") for p in stroke.split()]
            # a small present is drawn with long steps, and a stroke needs two of them to be drawn at all
            step = min([d.step] + [math.dist(a[:2], b[:2]) / 2 for a, b in zip(spots, spots[1:])])
            d.line(moved(spots, x, y, turn=turn), 2.4, 3.4, dry=0, step=step)


def parcel(d, item, id):
    rnd = random.Random(f"parcel/{id}")
    paper, ribbon = [(RED, YELLOW), (GREEN, FUR), (YELLOW, WINE), (WINE, ORANGE), (ORANGE, GREEN), (FUR, RED), (WHITE, WINE), (GOLD, RED), (COAL, YELLOW)][id % 9]
    w, h = [(62, 112), (72, 92), (52, 128)][id // 9 % 3 if id > 8 else id % 3]
    top = 30
    sag = rnd.uniform(-5, 5)
    box = [(-w, top, True), (0, top - 5 + sag, False), (w, top + 2, True), (w - 5, top + h, True), (0, top + h + 5, False), (-w + 4, top + h - 2, True)]
    d.part(box, paper, 6, 12)
    pattern = id // 3 % 3
    spot = next(c for c in (WHITE, YELLOW, RED) if c not in (paper, ribbon))
    if pattern != 2:
        for x in (-w + 18, -w + 38, w - 38, w - 19):
            if abs(x) > 15:
                for y in range(top + 18, top + h - 8, 24):
                    y += 10 if x in (-w + 38, w - 19) else 0
                    if y < top + h - 8:
                        d.fill(oval(x, y, 5.5), spot) if pattern == 0 else spark(d, x, y, 9, spot)
    d.part([(-11, top - 2, True), (11, top - 2, True), (12, top + h + 4, True), (-10, top + h + 4, True)], ribbon, 4, 7, edge=False)
    d.hatch(w - 34, top + h - 6, 24, -10, 5)
    # the bow
    both(d, "-4,26 -26,38 -44,60 -50,46! -62,44! -40,18 -8,10", ribbon, 4, 8)
    both(d, "0,16 -18,-8 -44,-12 -56,6 -46,26 -20,28", ribbon, 5, 9)
    d.line("-10,14 -28,4 -40,8", 3, 5)
    d.line("10,14 28,4 40,8", 3, 5)
    d.part(oval(0, 14, 12, 13), ribbon, 4, 8)
    # the tag hangs from it
    turn = rnd.choice((-9, -6, 6, 9))
    lines = words_for_tag(item)
    y = top + 34
    d.line([(2, 24, False), (8, y - 12, False), (0, y + 4, False)], 3, 4.5, dry=0)
    d.part(moved("0,-14! 30,3! 66,3! 68,48! -68,50! -66,3! -30,3!", 0, y, turn=turn), WHITE, 5, 9)
    d.line(moved(oval(0, 1, 4), 0, y, turn=turn), 2.5, 4, closed=True, dry=0)
    size = 14
    for k, text in enumerate(lines):
        fit = min(size, 118 / (len(text) * 5.6 - 1.6) * 6)
        first = 9 if len(lines) == 2 else 17
        (x1, y1, _), = moved([(0, first + k * 20, False)], 0, y, turn=turn)
        letter(d, text, x1, y1, fit, turn)


def draw(d, item, id):
    parcel(d, item, id) if id is not None else SEEDED[item](d)
    return d


@lru_cache(maxsize=256)
def toy(item, id, scale):
    """The finished drawing. `id` is None for the seeded things, which look the same every time."""
    return draw(Drawing(f"{item}/{id}", scale), item, id)


@lru_cache(maxsize=512)
def edges_of(item, id):
    return draw(Outline(f"{item}/{id}"), item, id).edges
