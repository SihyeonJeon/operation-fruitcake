import re
import threading
import unittest
import urllib.error
import urllib.request

from tests.support import agent
from gift_exit import app, frame_a, seed, view
from gift_exit.sweater import drawing


def rows(html):
    """The cells of each gift in the table, without tags and without the label a phone shows."""
    body = re.search(r"<tbody>(.*?)</tbody>", html, re.S).group(1)
    return [[re.sub(r"<b>.*?</b> |<[^>]+>", "", cell) for cell in re.findall(r"<td>(.*?)</td>", row)] for row in re.findall(r"<tr>(.*?)</tr>", body)]


class Page(unittest.TestCase):
    def setUp(self):
        self.agent = agent()

    def plant(self):
        seed.plant(self.agent, work_out=False)

    def shown(self):
        return frame_a.show(view.state(self.agent), "gift.example")

    def add(self, item, **more):
        return self.agent.file({"people": [{"name": "Ed", "circles": ["work"]}], "gifts": [{"item": item, "giver": "Ed", **more}]})[0]

    def test_no_gifts(self):
        html = self.shown()
        self.assertEqual(rows(html), [])
        self.assertIn("<h2>Next check-ins</h2>\n<p>Nothing is due.</p>\n<p class=\"act\">", html)
        self.assertNotIn("checkins", html)

    def test_twelve_and_forty(self):
        self.plant()
        self.assertEqual([r[0] for r in rows(self.shown())], [f"{i:04d}" for i in range(1, 13)])
        for i in range(28):
            self.add(f"tie rack {i}")
        html = self.shown()
        self.assertEqual(len(rows(html)), 40)
        self.assertEqual(rows(html)[-1], ["0040", "tie rack 27", "Ed", "store unknown", "In custody", ""])
        self.assertIn(drawing(view.state(self.agent)["gifts"]), html)

    def test_each_state_in_words(self):
        self.plant()
        who = lambda name: self.agent.records.person_named(name)["id"]
        self.agent.decide(1, "returned")
        self.agent.decide(12, "returned")
        self.agent.decide(4, "kept")
        self.agent.give(7, who("Desmond Fipps"), already=True)
        self.agent.plan(5, who("Lupe Tansy"), "2027-01-30")
        said = {r[0]: r[4] for r in rows(self.shown())}
        self.assertEqual({k: said[k] for k in ("0001", "0002", "0004", "0005", "0007", "0012")}, {
            "0001": "Returned to Target", "0002": "In custody", "0004": "Kept", "0005": "Rehoming with Lupe Tansy on 30 January 2027",
            "0007": "Rehomed with Desmond Fipps", "0012": "Returned"})

    def test_soonest_last_day_first_and_none_last(self):
        ids = [self.add(x) for x in ("a", "b", "c", "d")]
        self.agent.set_last_day(ids[0], "2028-03-05")
        self.agent.set_last_day(ids[2], "2028-01-20")
        self.agent.set_last_day(ids[3], "2028-01-07")
        self.assertEqual([(r[1], r[5]) for r in rows(self.shown())],
                         [("d", "7 January 2028"), ("c", "20 January 2028"), ("a", "5 March 2028"), ("b", "")])

    def test_the_three_soonest_check_ins(self):
        ids = [self.add(x) for x in ("a", "b", "c", "d")]
        for id, day in zip(ids, ("2028-03-05", "2028-02-01", "2028-01-20", "2028-01-07")):
            self.agent.set_last_day(id, day)
        lines = lambda: re.findall(r"<li>([^<]+)</li>", re.search(r'<ul class="checkins">(.*?)</ul>', self.shown()).group(1))
        self.assertEqual(lines(), ["31 December 2027: d. Last day to return 7 January 2028.", "13 January 2028: c. Last day to return 20 January 2028.",
                                   "25 January 2028: b. Last day to return 1 February 2028."])
        with self.agent.records.write() as db:
            db.execute("update wakes set done='2027-12-31T14:00:01Z' where gift_id=?", (ids[3],))
        self.assertEqual(lines()[-1], "27 February 2028: a. Last day to return 5 March 2028.")

    def test_what_an_owner_typed_is_escaped(self):
        self.add('<b>"sock"', store="<i>shop")
        html = self.shown()
        self.assertIn("&lt;b&gt;&quot;sock&quot;</a>", html)
        self.assertNotIn("<i>", html)


class Served(unittest.TestCase):
    def setUp(self):
        self.agent = app.AGENT = agent()
        seed.plant(self.agent, work_out=False)
        server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}")

    def test_the_page_and_its_files(self):
        html = self.get("/a").read().decode()
        self.assertIn('<p class="where">127.0.0.1</p>', html)
        style = self.get("/a/style.css").read().decode()
        for path in set(re.findall(r'href="(/[^"#]+\.css)"', html) + re.findall(r"url\(([^)]+)\)", style)):
            self.assertEqual(self.get(path).status, 200, path)
        self.assertEqual(self.get("/a/bold.woff2").read(4), b"wOF2")
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/a/PublicSans-OFL.txt")

    def test_reading_it_writes_nothing(self):
        with self.agent.records.write() as db:
            db.execute("insert into wakes(gift_id,at,why) values(1,'2026-12-01T14:00:00Z','due')")
        dump = lambda: list(self.agent.records.db.iterdump())
        before = dump()
        self.get("/a").read()
        self.assertEqual(dump(), before)
        self.get("/").read()
        self.assertNotEqual(dump(), before)


class Tinsel(unittest.TestCase):
    def test_the_collars_colors_and_no_motion(self):
        svg = frame_a.tinsel()
        self.assertEqual(set(re.findall(r'fill="(#\w+)"', svg)), {"#ce2660", "#2d6c57", "#f0c669", "#ffffff", "#030305"})
        self.assertNotIn("animat", svg)


if __name__ == "__main__":
    unittest.main()
