"""The sweater page: which present lies where, and the drawing as links into the plain page.

A present keeps its place for good. Places depend on the list of presents and not on what was decided, so deciding
one leaves the others where they are and its own place stays empty, with the holes and the loose threads."""
from functools import lru_cache
from html import escape as e
from pathlib import Path
from random import Random

from . import page
from .garment import HEIGHT, SHADE, WIDTH, bare, regions, silhouette
from .ink import INK, brush, oval, path, shape
from .toys import GREEN, ORANGE, RED, SEEDED, WHITE, WINE, YELLOW, edges_of, toy

STYLE = (Path(__file__).parent / "data" / "sweater.css").read_text()
CELL = 9
COLUMNS, ROWS = WIDTH // CELL, HEIGHT // CELL
# The sweater's visible width at chest height; a present is between 8% and 25% of it.
CHEST_AT = 405
SHRINK = (1, .92, .84, .76, .68, .6, .54, .48, .42, .36, .3)
OVERLAP = .17  # of the smaller of two presents
COVERED = .3  # of one present, by all that lie on it

# Where the pin goes for the invented household's presents, and their scale. The two widest lie across the edge.
PLACES = {
    "waffle maker shaped like a moose": (333, 288, 0.98),
    "singing trout wall plaque": (1098, 396, 1),
    "wireless earbuds": (1098, 531, 0.86),
    "leopard print yoga leggings": (477, 648, 0.92),
    "glitter bath and body set": (810, 288, 0.94),
    "neon running shoes": (594, 693, 0.9),
    "camping hammock": (576, 288, 0.9),
    "sequined scarf with bells": (891, 477, 0.92),
    "phone case with a plush reindeer": (216, 504, 0.7),
    "farming game, digital gift": (531, 450, 0.92),
    "smart mug that glows": (972, 207, 0.86),
    "pine candle the size of a bucket": (774, 612, 0.92),
}
OVER_THE_EDGE = ("waffle maker shaped like a moose", "singing trout wall plaque")


def rows_of(polygons):
    """A shape as one integer a row, a bit a cell."""
    rows = [0] * ROWS
    for polygon in polygons:
        ys = [y for _, y in polygon]
        sides = [(a, b) for a, b in zip(polygon, polygon[1:] + polygon[:1]) if a[1] != b[1]]
        for r in range(max(0, int(min(ys) / CELL)), min(ROWS, int(max(ys) / CELL) + 1)):
            y = (r + .5) * CELL
            cuts = sorted((bx - ax) * (y - ay) / (by - ay) + ax for (ax, ay), (bx, by) in sides if (ay > y) != (by > y))
            for a, b in zip(cuts[::2], cuts[1::2]):
                first, last = max(0, round(a / CELL)), min(COLUMNS, round(b / CELL))
                if last > first:
                    rows[r] |= (1 << last) - (1 << first)
    return rows


def grown(rows):
    """The shape with one cell more on every side, for the thickness of its line."""
    wide = [x | x << 1 | x >> 1 for x in rows]
    return [a | b | c for a, b, c in zip([0] + wide[:-1], wide, wide[1:] + [0])]


def flat(rows):
    """All rows in one integer, so that two shapes are compared in one step."""
    return sum(x << r * COLUMNS for r, x in enumerate(rows))


@lru_cache(maxsize=1)
def room():
    return rows_of(regions())


@lru_cache(maxsize=1)
def chest():
    cuts = [x for polygon in silhouette() for x, y in polygon if abs(y - CHEST_AT) < 8]
    return max(cuts) - min(cuts)


@lru_cache(maxsize=2048)
def footprint(kind, scale):
    """The cells a toy covers around its pin, trimmed: the shape, the span of each row with a cell to spare, the
    first row and column, and how many cells."""
    x0, y0 = COLUMNS // 2, ROWS // 3
    covered = rows_of([[(x * scale + x0 * CELL, y * scale + y0 * CELL) for x, y in edge] for edge in edges_of(*kind)])
    wide = grown(covered)
    used = [r for r in range(ROWS) if wide[r]]
    first, last = used[0], used[-1] + 1
    low = lambda x: (x & -x).bit_length() - 1
    column = min(low(x) for x in wide if x)
    spans = tuple((low(x) - column, x.bit_length() - column) for x in wide[first:last])
    return flat(x >> column for x in covered[first:last]), spans, first - y0, column - x0, sum(x.bit_count() for x in covered)


def width_of(kind):
    xs = [x for edge in edges_of(*kind) for x, _ in edge]
    return max(xs) - min(xs)


def fitted(kind, wish):
    """The scale nearest to `wish` that keeps the width between 8% and 25% of the chest."""
    wide = width_of(kind)
    return round(max(chest() * .082 / wide, min(chest() * .248 / wide, wish)), 3)


def open_columns(spans, r0):
    """A bit for each column where these rows, starting at row r0, lie wholly on the garment."""
    good = (1 << COLUMNS) - 1
    for (a, b), free in zip(spans, room()[r0:]):
        run, have = free >> a, 1  # bit c: the span's first `have` cells are free when the shape starts at column c
        while have < b - a:
            more = min(have, b - a - have)
            run &= run >> more
            have += more
        good &= run
        if not good:
            break
    return good


def pin_cells(row, column, scale):
    """Where the pin and its stitches go in, which nothing else may cover: a decided present leaves its marks there."""
    reach = round(56 * held(scale) / CELL)
    return sum((1 << column + reach) - (1 << column - reach) << r * COLUMNS for r in (row - 1, row, row + 1))


def held(scale):
    """The scale of the pin, which shrinks less than the thing it holds."""
    return max(.62, min(1, scale))


class Crowd:
    """What is on the sweater so far."""

    def __init__(self, tight=False):
        self.placed, self.cells, self.pins, self.tight = [], 0, 0, tight

    def add(self, found):
        for other, shared in found.pop("hides"):
            other["hidden"] += shared
        self.placed.append(found)
        self.cells |= found["cells"]
        self.pins |= found["pin"]


def seat(kind, scale, r0, c0, crowd):
    """The shape set down with its corner at that cell, or None if it covers too much of a neighbour."""
    shape_, _, up, across, size = footprint(kind, scale)
    mine, hides = shape_ << r0 * COLUMNS + c0, []
    if mine & crowd.pins:
        return None
    if mine & crowd.cells:
        for other in crowd.placed:
            shared = (mine & other["cells"]).bit_count()
            if shared:
                if shared > OVERLAP * min(size, other["area"]) or shared + other["hidden"] > COVERED * other["area"]:
                    return None
                hides.append((other, shared))
    row, column = r0 - up, c0 - across
    return {"cells": mine, "area": size, "hidden": 0, "hides": hides, "pin": pin_cells(row, column, scale),
            "at": (column * CELL, row * CELL), "scale": scale, "kind": kind, "edge": False}


def settle(kind, scale, x, y, crowd, edge):
    """A set place, if it is still free."""
    _, spans, up, across, _ = footprint(kind, scale)
    r0, c0 = round(y / CELL) + up, round(x / CELL) + across
    if not edge and not open_columns(spans, r0) >> c0 & 1:
        return None
    found = seat(kind, scale, r0, c0, crowd)
    if found:
        found["edge"] = edge
    return found


def search(kind, scale, crowd):
    """The place that hides least and is farthest from the others, or None. In a tight crowd, the first from the top."""
    spans = footprint(kind, scale)[1]
    best, best_score = None, None
    for r0 in range(0, ROWS - len(spans), 2):
        columns = open_columns(spans, r0)
        for c0 in range(r0 // 2 % 2, COLUMNS, 2):
            if columns >> c0 & 1:
                found = seat(kind, scale, r0, c0, crowd)
                if found and crowd.tight:
                    return found
                if found:
                    x, y = found["at"]
                    near = min((abs(x - p["at"][0]) + abs(y - p["at"][1]) for p in crowd.placed), default=0)
                    score = (sum(n for _, n in found["hides"]) * 3 - min(near, 260) / 9, abs(x - 690) + abs(y - 430))
                    if best_score is None or score < best_score:
                        best, best_score = found, score
    return best


def attempt(kinds, shrink, tight=False):
    crowd, taken = Crowd(tight), set()
    for kind in kinds:
        found = None
        if kind[0] in PLACES and kind[1] is None and kind not in taken:
            taken.add(kind)
            x, y, size = PLACES[kind[0]]
            found = settle(kind, fitted(kind, shrink * size), x, y, crowd, kind[0] in OVER_THE_EDGE)
        for smaller in (1, .85, .72, .6):
            found = found or search(kind, fitted(kind, shrink * smaller), crowd)
        if not found:
            return None
        crowd.add(found)
    return crowd.placed


@lru_cache(maxsize=64)
def arrange(kinds):
    """A place for each kind, in order. Everything shrinks together until all of it fits."""
    space = sum(x.bit_count() for x in room())
    for shrink in SHRINK:
        if sum(footprint(k, fitted(k, shrink * .6))[4] for k in kinds) > space * 1.1:
            continue
        placed = attempt(kinds, shrink)
        if placed is not None:
            return placed
    placed = attempt(kinds, SHRINK[-1], tight=True)
    if placed is not None:
        return placed
    raise ValueError(f"{len(kinds)} presents do not fit on the sweater")


def kind_of(gift):
    item = " ".join(gift["item"].split())
    return (item, None) if item in SEEDED else (item, gift["id"])


THREADS = (RED, YELLOW, GREEN, ORANGE, WHITE, WINE)


def stitches(thread):
    """The two crossed stitches that hold a present beside its pin."""
    out = []
    for x in (-46, 46):
        for turn in (-1, 1):
            stitch = [(x - 8, 8 * turn, False), (x + 8, -8 * turn, False)]
            out.append(f'<path fill="{INK}" d="{brush(stitch, 7.5, 9, f"pin/{x}/{turn}", dry=0)}"/><path fill="{thread}" d="{brush(stitch, 3.8, 5, f"pin/{x}/{turn}", dry=0)}"/>')
    return "".join(out)


def safety_pin():
    """Closed, through the wool: the coil at the left, the cap at the right."""
    out = []
    wire = "24,-9 -18,-9 -27,-11 -34,-4 -32,5 -24,6 -20,-1 -26,-5 -29,2 -18,9 24,8"
    out.append(f'<path fill="{INK}" d="{brush(wire, 8, 9.5, "pin", dry=0)}"/><path fill="{WHITE}" d="{brush(wire, 3.4, 4, "pin", dry=0)}"/>')
    cap = "18,-15! 28,-15 37,-8 37,8 28,14 18,14!"
    out.append(f'<path fill="{YELLOW}" d="{shape(cap)}"/><path fill="{INK}" d="{brush(cap, 3.5, 6, "cap", closed=True, dry=0)}"/>')
    return "".join(out)


def scar(id):
    """What a present leaves behind: the holes of its pin and stitches, and two loose threads."""
    rnd = Random(f"scar/{id}")
    thread = THREADS[id % 6]
    out = []
    for x, y in ((-62, 2), (-46, 16), (-46, -15), (62, 1), (46, 15), (46, -16)):  # the wool is still pulled in there
        out.append(f'<path fill="{INK}" d="{brush([(x, y, False), (x + (x > 0) * 9 - (x < 0) * 9, y * 1.7, False)], 2.5, 4, f"{id}/{x}/{y}", dry=0)}"/>')
    for x in (-46, 46):
        long = rnd.uniform(44, 66)
        way = -1 if x < 0 else 1
        curl = [(x, 0, False), (x + way * rnd.uniform(4, 14), long * .3, False), (x - way * rnd.uniform(6, 14), long * .62, False),
                (x + way * rnd.uniform(2, 14), long, False), (x + way * rnd.uniform(16, 24), long * .94, False)]
        out.append(f'<path fill="{INK}" d="{brush(curl, 7.5, 9.5, f"{id}/{x}", dry=0)}"/><path fill="{thread}" d="{brush(curl, 3.5, 5, f"{id}/{x}", dry=0)}"/>')
    for x, y in ((-54, -8), (-38, -8), (-54, 8), (-38, 8), (38, -8), (54, -8), (38, 8), (54, 8), (-14, 1), (14, 1)):
        out.append(f'<path fill="{INK}" d="{shape(oval(x, y, 4.6, 3.8), step=3)}"/>')
    return "".join(out)


def drawing(gifts):
    return _drawing(tuple((g["id"], g["item"], g["open"], g["state"]) for g in gifts))


@lru_cache(maxsize=8)
def _drawing(key):
    gifts = [dict(zip(("id", "item", "open", "state"), row)) for row in key]
    places = arrange(tuple(kind_of(g) for g in gifts))
    defs, scars, shadows, things = [], [], [], []
    for g, spot in zip(gifts, places):
        (x, y), scale = spot["at"], spot["scale"]
        there = f'translate({x} {y})'
        if not g["open"]:
            scars.append(f'<g role="img" aria-label="{e(g["item"])}: {e(g["state"])}" transform="{there}"><g transform="scale({held(scale):.2f})">{scar(g["id"])}</g></g>')
            continue
        d = toy(*spot["kind"], scale)
        size = f' scale({scale})' if scale != 1 else ""
        grip = held(scale)
        defs.append(f'<path id="edge{g["id"]}" d="{"".join(path(edge) for edge in d.edges)}"/>')
        shadows.append(f'<use href="#edge{g["id"]}" transform="translate({x - 9} {y + 14}){size}"/>')
        xs, ys = [p[0] * scale for q in d.edges for p in q], [p[1] * scale for q in d.edges for p in q]
        left, top = min(min(xs), -56 * grip) - 9, min(min(ys), -16) - 9
        wide, high = max(max(xs), 56 * grip) + 9 - left, max(ys) + 11 - top
        ring = f'x="{left:.0f}" y="{top:.0f}" width="{wide:.0f}" height="{high:.0f}"'
        # the second focus line shows outside the first one only, so its inner half is cut away
        defs.append(f'<clipPath id="out{g["id"]}"><path clip-rule="evenodd" d="M{left - 99:.0f} {top - 99:.0f}h{wide + 198:.0f}v{high + 198:.0f}h{-wide - 198:.0f}z'
                    f'M{left:.0f} {top:.0f}h{wide:.0f}v{high:.0f}h{-wide:.0f}z"/></clipPath>')
        name = e(g["item"])
        things.append(
            f'<a href="/gift/{g["id"]}" aria-label="{name}"><title>{name}</title><g transform="{there}">'
            f'<g class="swing"><g transform="scale({scale})">{"".join(d.out)}</g></g>'
            f'<g transform="rotate({(g["id"] * 7) % 23 - 11}) scale({grip:.2f})"><use href="#stitch{g["id"] % 6}"/><use href="#pin"/></g>'
            f'<use class="hit" href="#edge{g["id"]}" transform="scale({scale})"/>'
            f'<rect class="ring outer" {ring} clip-path="url(#out{g["id"]})"/><rect class="ring" {ring}/></g></a>')
    body, left, right = (path(p) for p in silhouette())
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-14 -14 {WIDTH + 28} {HEIGHT + 16}" role="group" aria-label="The sweater">'
            f'<defs><clipPath id="garment"><path d="{body}"/><path d="{left}"/><path d="{right}"/></clipPath>'
            f'<clipPath id="body"><path d="{body}"/></clipPath><clipPath id="left"><path d="{left}"/></clipPath><clipPath id="right"><path d="{right}"/></clipPath>'
            '<filter id="grain" x="0" y="0" width="1" height="1" color-interpolation-filters="sRGB">'
            '<feTurbulence type="fractalNoise" baseFrequency=".33" numOctaves="2" seed="7" result="noise"/>'
            '<feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  .19 0 0 0 -.095" result="dark"/>'
            '<feColorMatrix in="noise" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  -.35 0 0 0 .175" result="light"/>'
            '<feMerge><feMergeNode in="dark"/><feMergeNode in="light"/></feMerge></filter>'
            f'<g id="pin">{safety_pin()}</g>{"".join(f"""<g id="stitch{i}">{stitches(c)}</g>""" for i, c in enumerate(THREADS))}{"".join(defs)}</defs>'
            f'<g aria-hidden="true">{bare()}</g><g fill="{SHADE}" clip-path="url(#garment)" aria-hidden="true">{"".join(shadows)}</g>'
            f'{"".join(scars)}{"".join(things)}<g clip-path="url(#garment)" class="grain" aria-hidden="true"><rect width="{WIDTH}" height="{HEIGHT}" filter="url(#grain)"/></g></svg>')


def show(state):
    return page.shell("The sweater", f'<link rel="stylesheet" href="/sweater.css"><h1>The sweater</h1><div class="sweater">{drawing(state["gifts"])}</div>')
