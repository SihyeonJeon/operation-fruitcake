"""A dry brush line as SVG paths. Shapes are written as points: "0,0 10,4 20,0!" runs smoothly through
each point and turns sharply at one that ends in "!"."""
import math
import random

INK = "#030305"
EDGE = 0.7  # how heavy the outline of a thing is, against the widths written with its parts
HATCH = 1.6  # length of a shading stroke, against the award drawing's 1.5% to 4% of its width


def points(spec):
    return [(float(x), float(y), sharp == "!") for x, y, sharp in
            ((*token.rstrip("!").split(","), token[-1]) for token in spec.split())] if isinstance(spec, str) else spec


def mirror(spec):
    return [(-x, y, sharp) for x, y, sharp in points(spec)]


def moved(spec, dx=0, dy=0, scale=1, turn=0):
    c, s = math.cos(math.radians(turn)) * scale, math.sin(math.radians(turn)) * scale
    return [(x * c - y * s + dx, x * s + y * c + dy, sharp) for x, y, sharp in points(spec)]


def oval(cx, cy, rx, ry=None, turn=0):
    ry = ry or rx
    return moved([(rx * math.cos(k * math.pi / 4), ry * math.sin(k * math.pi / 4), False) for k in range(8)], cx, cy, turn=turn)


def trace(spec, closed=False, step=6):
    """The curve through the points, as (x, y) every `step` units or so."""
    p, out = points(spec), []
    n = len(p)

    def heading(i, toward):
        """Direction of travel at point i; at a corner or an end it aims at the neighbour."""
        a, b = (i - 1) % n, (i + 1) % n
        end = not closed and i in (0, n - 1)
        if p[i][2] or end:
            a, b = (i, toward) if (toward - i) % n == 1 else (toward, i)
        dx, dy = p[b][0] - p[a][0], p[b][1] - p[a][1]
        length = math.hypot(dx, dy) or 1
        return dx / length, dy / length

    for i in range(n if closed else n - 1):
        j = (i + 1) % n
        (x0, y0, _), (x1, y1, _) = p[i], p[j]
        reach = math.hypot(x1 - x0, y1 - y0)
        (ax, ay), (bx, by) = heading(i, j), heading(j, i)
        count = max(1, round(reach / step))
        for k in range(count):
            t = k / count
            h1, h2 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t
            h3, h4 = 1 - h1, t**3 - t**2
            out.append((h1 * x0 + h2 * reach * ax + h3 * x1 + h4 * reach * bx, h1 * y0 + h2 * reach * ay + h3 * y1 + h4 * reach * by))
    if not closed:
        out.append((p[-1][0], p[-1][1]))
    return out


def number(value):
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def path(outline):
    """One closed polygon, written with short relative steps."""
    x, y = (round(v, 1) for v in outline[0])
    out = [f"M{number(x)} {number(y)}l"]
    steps = []
    for a, b in outline[1:]:
        a, b = round(a, 1), round(b, 1)
        steps.append(f"{number(a - x)} {number(b - y)}")
        x, y = a, b
    return out[0] + " ".join(steps).replace(" -", "-") + "z"


def shape(spec, closed=True, step=7):
    return path(trace(spec, closed, step))


def drift(rnd, count, every):
    """Noise from 0 to 1 that changes over about `every` samples."""
    knots = [rnd.random() for _ in range(int(count / every) + 3)]
    out = []
    for i in range(count):
        k, t = divmod(i / every, 1)
        t = t * t * (3 - 2 * t)
        out.append(knots[int(k)] * (1 - t) + knots[int(k) + 1] * t)
    return out


def brush(spec, thin, thick, seed, closed=False, dry=1.0, step=0, taper=False):
    """A stroke whose width wanders between thin and thick, with grainy edges, bristle marks beside it and
    slits in it where the brush ran dry. A closed shape is heavier on its lower right. A tapered stroke swells soon
    after its start and runs out to a point."""
    rnd = random.Random(str(seed))
    step = step or max(3, min(4.4, thin * 0.6))
    line = trace(spec, closed, step)
    if closed:
        line = line + line[:2]
    n = len(line)
    if n < 3:
        return ""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(line, line[1:])) if closed else 0
    side = 1 if area >= 0 else -1  # which of the two edges is the outer one
    wander, patches = drift(rnd, n, 70 / step), drift(rnd, n, 45 / step)
    left, right, extra = [], [], []
    for i, (x, y) in enumerate(line):
        (ax, ay), (bx, by) = line[max(0, i - 1)], line[min(n - 1, i + 1)]
        length = math.hypot(bx - ax, by - ay) or 1
        nx, ny = (by - ay) / length * side, -(bx - ax) / length * side  # points outward
        weight = 0.5 * wander[i] + 0.5 * max(0, 0.6 * nx + 0.8 * ny) if closed else wander[i]
        half = (thin + (thick - thin) * min(1, weight * 1.25)) / 2
        if taper:
            half *= min(1, 0.4 + 2.4 * i / n) * min(1, 0.06 + 1.7 * (n - 1 - i) / n)
        elif not closed:
            half *= min(1, 0.45 + 4 * min(i, n - 1 - i) / n)
        bite = lambda: rnd.gauss(0, 0.045) - (0.2 if rnd.random() < 0.07 * dry else 0)
        outer, inner = half * (1 + bite() + bite()), half * (1 + bite())
        left.append((x + nx * outer, y + ny * outer))
        right.append((x - nx * inner, y - ny * inner))
        if dry and patches[i] > 0.56 and 1 < i < n - 2 and thin > 2:
            tx, ty = (bx - ax) / length, (by - ay) / length
            if rnd.random() < 0.5 * dry:  # a bristle mark outside the edge
                off, long, wide = half + rnd.uniform(0.12, 0.6) * half, rnd.uniform(0.3, 1.3) * half, rnd.uniform(0.06, 0.2) * half
                extra.append(sliver(x + nx * off, y + ny * off, tx, ty, long, wide, side))
            if rnd.random() < 0.35 * dry:  # a slit inside, wound the other way so it stays open
                off, long, wide = rnd.uniform(0.1, 0.75) * half, rnd.uniform(0.3, 1.1) * half, rnd.uniform(0.08, 0.17) * half
                extra.append(sliver(x + nx * off, y + ny * off, tx, ty, long, wide, -side))
    return path(left + right[::-1]) + "".join(extra)


def sliver(x, y, tx, ty, long, wide, way):
    nx, ny = ty * way, -tx * way
    return path([(x - tx * long, y - ty * long), (x + nx * wide, y + ny * wide), (x + tx * long, y + ty * long), (x - nx * wide, y - ny * wide)])


def inside(x, y, polygon):
    hit = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
    return hit


class Drawing:
    """Collects fills and ink in order, and the outer shapes for the shadow, the link area and the placement."""

    def __init__(self, seed, scale=1.0):
        self.seed, self.weight, self.step, self.out, self.edges, self.count = seed, scale ** -0.5, 3.4 / scale, [], [], 0

    def ink(self, d, color=INK):
        self.out.append(f'<path fill="{color}" d="{d}"/>')

    def fill(self, spec, color):
        self.out.append(f'<path fill="{color}" d="{shape(spec, step=1.5 if self.small(spec) else 7)}"/>')

    @staticmethod
    def small(spec):
        xs = [x for x, _, _ in points(spec)]
        return max(xs) - min(xs) < 40

    def line(self, spec, thin=3, thick=6, closed=False, color=INK, dry=1.0, step=0):
        self.count += 1
        self.ink(brush(spec, thin * self.weight, thick * self.weight, f"{self.seed}/{self.count}", closed, dry, step or self.step), color)

    def part(self, spec, color, thin=5, thick=11, edge=True):
        """A filled piece with its outline."""
        if edge:
            self.edges.append(trace(spec, True, 7))
        self.fill(spec, color)
        self.line(spec, thin * EDGE, thick * EDGE, closed=True)

    def cord(self, spec, color, width=6, thin=4):
        """A cord: ink underneath, color on top."""
        self.line(spec, width + thin * EDGE, width + thin * 1.6 * EDGE)
        self.line(spec, width - 1, width, color=color, dry=0)

    def hatch(self, x, y, across, down, count, slant=(0.45, -1), thin=2, thick=4):
        """Parallel strokes along the line from (x, y) to (x + across, y + down)."""
        rnd = random.Random(f"{self.seed}/hatch/{x}/{y}")
        d = []
        for k in range(count):
            t = k / max(1, count - 1)
            long = HATCH * (11 + 15 * math.sin(math.pi * (0.15 + 0.7 * t)) * rnd.uniform(0.6, 1.1))
            x0, y0 = x + across * t + rnd.uniform(-1.5, 1.5), y + down * t + rnd.uniform(-1.5, 1.5)
            self.count += 1
            d.append(brush([(x0, y0, False), (x0 + slant[0] * long * 0.5 + 1, y0 + slant[1] * long * 0.5, False),
                            (x0 + slant[0] * long, y0 + slant[1] * long, False)], thin * self.weight, thick * self.weight, f"{self.seed}/{self.count}", step=self.step))
        self.ink("".join(d))

    def seam(self, spec, closed=False, gap=15, long=8, color=INK, cross=True):
        """The hand stitches that close a stuffed toy: short strokes across the seam, or along it."""
        d, line = [], trace(spec, closed, gap)
        for i, ((ax, ay), (bx, by)) in enumerate(zip(line, line[1:])):
            length = math.hypot(bx - ax, by - ay) or 1
            tx, ty = (bx - ax) / length * long / 2, (by - ay) / length * long / 2
            if cross:
                tx, ty = -ty + tx * 0.4, tx + ty * 0.4
            self.count += 1
            d.append(brush([(ax - tx, ay - ty, False), (ax, ay, False), (ax + tx, ay + ty, False)], 2.6 * self.weight, 3.8 * self.weight, f"{self.seed}/{self.count}", dry=0, step=self.step))
        self.ink("".join(d), color)


class Outline(Drawing):
    """The same drawing with nothing but its outer shapes, for working out places quickly."""

    def nothing(self, *args, **more):
        pass
    ink = fill = line = hatch = seam = nothing
