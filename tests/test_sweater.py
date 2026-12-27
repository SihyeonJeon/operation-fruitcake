import math
import re
import threading
import unittest
import urllib.request

from tests.support import agent
from gift_exit import app, seed, sweater, view
from gift_exit.config import MAX_GIFTS
from gift_exit.garment import BAND, DOT, GROUND, HEIGHT, SHADE, WIDTH, regions, silhouette
from gift_exit.ink import Drawing, inside
from gift_exit.toys import LETTERS, SEEDED, edges_of, letter, words_for_tag

STEP = 4
ALLOWED, GARMENT = regions(), silhouette()
WORDS = ("fondue fountain", "socks with my face", "tie rack", "egg timer", "ship in a bottle")


def household(count):
    """The seeded presents first, then ones an owner typed in."""
    items = [g[0] for g in seed.GIFTS][:count]
    return tuple((item, None) for item in items) + tuple((WORDS[i % 5], i) for i in range(len(items) + 1, count + 1))


def outlines(spot):
    (x, y), scale = spot["at"], spot["scale"]
    return [[(px * scale + x, py * scale + y) for px, py in edge] for edge in edges_of(*spot["kind"])]


def cells(shapes):
    """The shape sampled every few units along rows, finer than the grid the placement works on."""
    out = set()
    for shape in shapes:
        ys = [y for _, y in shape]
        for gy in range(int(min(ys)) // STEP, int(max(ys)) // STEP + 1):
            y = gy * STEP + STEP / 2
            cuts = sorted((bx - ax) * (y - ay) / (by - ay) + ax for (ax, ay), (bx, by) in zip(shape, shape[1:] + shape[:1]) if (ay > y) != (by > y))
            for a, b in zip(cuts[::2], cuts[1::2]):
                out.update((gx, gy) for gx in range(math.ceil(a / STEP - .5), math.floor(b / STEP - .5) + 1))
    return out


class Places(unittest.TestCase):
    def check(self, kinds):
        spots = sweater.arrange(kinds)
        self.assertEqual([s["kind"] for s in spots], list(kinds))
        covered = [cells(outlines(s)) for s in spots]
        for i, a in enumerate(covered):
            for j in range(i):
                smaller = min(len(a), len(covered[j]))
                self.assertLessEqual(len(a & covered[j]) / smaller, .25, (kinds[i], kinds[j]))
        widths = [sweater.width_of(s["kind"]) * s["scale"] for s in spots]
        for width in widths:
            self.assertTrue(.08 <= width / sweater.chest() <= .25, width / sweater.chest())
        breaking = []
        for spot, width in zip(spots, widths):
            dots = [p for edge in outlines(spot) for p in edge]
            self.assertTrue(all(0 <= x <= WIDTH and 0 <= y <= HEIGHT for x, y in dots))
            if not all(any(inside(x, y, r) for r in ALLOWED) for x, y in dots):
                breaking.append(width)
                x, y = spot["at"]
                self.assertTrue(all(any(inside(x + dx, y, r) for r in GARMENT) for dx in (-46, 0, 46)), "its pin and stitches are on the garment")
        self.assertLessEqual(len(breaking), 2)
        self.assertEqual(sorted(breaking), sorted(widths)[len(widths) - len(breaking):], "only the largest break the edge")

    def test_no_presents(self):
        self.check(household(0))

    def test_one(self):
        self.check(household(1))
        self.check((("socks", 1),))

    def test_twelve(self):
        self.check(household(12))

    def test_forty(self):
        self.check(household(40))

    def test_as_many_as_the_ledger_takes(self):
        self.check(household(MAX_GIFTS))

    def test_forty_without_the_seeded_ones(self):
        self.check(tuple((WORDS[i % 5], i) for i in range(1, 41)))


class Drawn(unittest.TestCase):
    def setUp(self):
        self.agent = agent()
        seed.plant(self.agent, work_out=False)

    def shown(self):
        html = sweater.show(view.state(self.agent))
        links = dict(re.findall(r'<a href="/gift/(\d+)" aria-label="([^"]+)">', html))
        return html, links, re.findall(r'<g role="img" aria-label="([^"]+)"', html)

    def test_the_seeded_household_is_twelve_toys(self):
        _, links, marks = self.shown()
        self.assertEqual(sorted(links.values()), sorted(g[0] for g in seed.GIFTS))
        self.assertEqual(set(links.values()), set(SEEDED))
        self.assertEqual(marks, [])

    def test_a_decided_present_leaves_its_marks_and_nothing_moves(self):
        before, _, _ = self.shown()
        self.agent.decide(3, "returned")
        self.agent.give(7, self.agent.records.person_named("Desmond Fipps")["id"], already=True)
        after, links, marks = self.shown()
        self.assertEqual(marks, ["wireless earbuds: returned", "camping hammock: passed on"])
        self.assertEqual(len(links), 10)
        at = lambda html, item: re.search(rf'aria-label="{item}[^"]*"(?:><title>[^<]*</title><g)? transform="(translate[^"]+)"', html).group(1)
        for item in SEEDED:
            self.assertEqual(at(before, item), at(after, item), item)
        seed.plant(self.agent, work_out=False)
        again, links, marks = self.shown()
        self.assertEqual((again, len(links), marks), (before, 12, []))

    def test_an_added_present_is_a_parcel_and_its_name_is_escaped(self):
        self.agent.file({"people": [{"name": "Ed", "circles": ["work"]}], "gifts": [{"item": "<b>\"sock\" & 양말", "giver": "Ed"}]})
        html, links, _ = self.shown()
        self.assertEqual(links["13"], "&lt;b&gt;&quot;sock&quot; &amp; 양말")
        self.assertNotIn("<b>", html)

    def test_tag_words(self):
        self.assertEqual(words_for_tag("ship in a bottle, large"), ["SHIP IN A", "BOTTLE"])
        self.assertEqual(words_for_tag("unquestionably"), ["UNQUESTION"])
        self.assertTrue(all(c in LETTERS for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"))

    def test_every_letter_keeps_its_strokes(self):
        """At each size a parcel is given with 13 to 60 presents, no stroke of a letter comes out empty."""
        scales = {spot["scale"] for n in (13, 20, 30, 40, 50, 60) for spot in sweater.arrange(household(n)) if spot["kind"][1] is not None}
        self.assertLess(min(scales), .6)
        for scale in scales:
            for c in LETTERS:
                d = Drawing("tag", scale)
                letter(d, c, 0, 0, 13, 6)
                self.assertEqual(len(re.findall(r'd="M[^"]+z"', "".join(d.out))), len(LETTERS[c].split("|")), (c, scale))

    def test_the_collar_keeps_its_size_however_many_presents(self):
        few = sweater.drawing(view.state(self.agent)["gifts"])
        for i in range(28):
            self.agent.file({"gifts": [{"item": f"tie rack {i}", "giver": "Ed"}]})
        many = sweater.drawing(view.state(self.agent)["gifts"])
        garment = lambda svg: re.search(r"(<svg[^>]+>).*(<g aria-hidden=\"true\">.*?</g><g fill)", svg, re.S).groups()
        self.assertEqual(garment(few), garment(many))

    def test_a_focused_present_has_two_lines_and_the_dark_one_stands_out(self):
        html, _, _ = self.shown()
        self.assertEqual((html.count('class="ring"'), html.count('class="ring outer"')), (12, 12))

        def light(color):
            parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for w, c in zip((.2126, .7152, .0722), parts))
        dark = re.search(r"\.outer \{ stroke: (#\w{6}); stroke-width: 8px", sweater.STYLE).group(1)
        for ground in (GROUND, SHADE, DOT, BAND):
            self.assertGreaterEqual((light(ground) + .05) / (light(dark) + .05), 3, ground)

    def test_served_with_its_style(self):
        app.AGENT = self.agent
        server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}")
        self.assertIn(b'href="/gift/12"', get("/sweater").read())
        style = get("/sweater.css")
        self.assertEqual(style.headers["Content-Type"], "text/css; charset=utf-8")
        self.assertLess(int(re.search(r"animation: swing (\d+)ms", style.read().decode()).group(1)), 400)


if __name__ == "__main__":
    unittest.main()
