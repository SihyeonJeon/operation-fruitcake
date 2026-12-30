import http.client
import json
import re
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from html import escape

from tests.support import agent
from gift_exit import app, config, frame_a, messages, page, seed, sweater, view
from gift_exit.sweater import drawing


def setUpModule():
    unittest.addModuleCleanup(setattr, config, "LOOK", config.LOOK)
    config.LOOK = "a"


def rows(html):
    """The cells of each gift in the docket, without tags and without what only a phone shows."""
    body = re.search(r'<table class="list docket">.*?<tbody>(.*?)</tbody>', html, re.S)
    clean = lambda cell: re.sub(r'<span class="narrow">.*?</span>|<b>.*?</b> |<[^>]+>', "", cell)
    return [[clean(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", row)] for row in re.findall(r"<tr>(.*?)</tr>", body.group(1))] if body else []


class Page(unittest.TestCase):
    def setUp(self):
        self.agent = agent()

    def plant(self):
        seed.plant(self.agent, work_out=False)

    def shown(self):
        return frame_a.render("gift.example", *frame_a.home(view.state(self.agent)))

    def add(self, item, **more):
        return self.agent.file({"people": [{"name": "Ed", "circles": ["work"]}], "gifts": [{"item": item, "giver": "Ed", **more}]})[0]

    def test_no_gifts(self):
        html = self.shown()
        self.assertEqual(rows(html), [])
        self.assertIn("<h2>Next check-ins</h2>\n<p>Nothing is due.</p>", html)
        self.assertIn('<h2 id="gifts">Gifts on file</h2>\n<p>No gifts on file.</p>', html)
        self.assertNotIn("<table", html)
        self.assertNotIn("checkins", html)

    def test_twelve_and_forty(self):
        self.plant()
        self.assertEqual([r[0] for r in rows(self.shown())], [f"{i:04d}" for i in range(1, 13)])
        for i in range(28):
            self.add(f"tie rack {i}")
        html = self.shown()
        self.assertEqual(len(rows(html)), 40)
        self.assertEqual(rows(html)[-1], ["0040", "tie rack 27", "Ed", "store unknown", "", "In custody", "The store's page does not say."])
        self.assertIn(drawing(view.state(self.agent)["gifts"]), html)

    def test_each_state_in_words(self):
        self.plant()
        who = lambda name: self.agent.records.person_named(name)["id"]
        self.agent.decide(1, "returned")
        self.agent.decide(12, "returned")
        self.agent.decide(4, "kept")
        self.agent.give(7, who("Desmond Fipps"), already=True)
        self.agent.plan(5, who("Lupe Tansy"), "2027-01-30")
        said = {r[0]: r[5] for r in rows(self.shown())}
        self.assertEqual({k: said[k] for k in ("0001", "0002", "0004", "0005", "0007", "0012")}, {
            "0001": "Returned to Target", "0002": "In custody", "0004": "Kept", "0005": "Rehoming with Lupe Tansy on 30 January 2027",
            "0007": "Rehomed with Desmond Fipps", "0012": "Returned"})

    def test_soonest_last_day_first_and_none_last(self):
        ids = [self.add(x) for x in ("a", "b", "c", "d")]
        self.agent.set_last_day(ids[0], "2028-03-05")
        self.agent.set_last_day(ids[2], "2028-01-20")
        self.agent.set_last_day(ids[3], "2028-01-07")
        self.assertEqual([(r[1], r[6]) for r in rows(self.shown())],
                         [("d", "7 January 2028"), ("c", "20 January 2028"), ("a", "5 March 2028"), ("b", "The store's page does not say.")])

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
        self.port = server.server_port
        self.get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}")

    def test_the_page_and_its_files(self):
        html = self.get("/a").read().decode()  # it leads to the home page
        self.assertIn('<p class="where">127.0.0.1</p>', html)
        style = self.get("/a/style.css").read().decode()
        for path in set(re.findall(r'href="(/[^"#]+\.css[^"]*)"', html) + re.findall(r"url\(([^)]+)\)", style)):
            self.assertEqual(self.get(path).status, 200, path)
        self.assertEqual(self.get("/a/bold.woff2").read(4), b"wOF2")
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/a/PublicSans-OFL.txt")

    def test_the_old_address_leads_home_and_writes_nothing(self):
        with self.agent.records.write() as db:
            db.execute("insert into wakes(gift_id,at,why) values(1,'2026-12-01T14:00:00Z','due')")
        dump = lambda: list(self.agent.records.db.iterdump())
        before = dump()
        wire = http.client.HTTPConnection("127.0.0.1", self.port)
        wire.request("GET", "/a")
        answer = wire.getresponse()
        self.assertEqual((answer.status, answer.getheader("Location")), (302, "/"))
        wire.close()
        self.assertEqual(dump(), before)
        self.assertIn("<h2>What woke it</h2>", self.get("/").read().decode())
        self.assertNotEqual(dump(), before)

    def test_the_switch(self):
        """Under `plain` each address answers with the bytes page.py makes, name included."""
        state, full = view.state(self.agent), view.state(self.agent, full=True)
        pages = {"/": page.home(state), "/people": page.people(state), "/ask": page.ask(), "/sweater": sweater.show(state),
                 "/gift/1": page.gift(full["gifts"][0], full)}
        for path in pages:
            self.assertIn('<link rel="stylesheet" href="/a/style.css?', self.get(path).read().decode())
        self.assertEqual(json.loads(self.get("/state.json").read())["product"], config.PRODUCT_NAME)
        self.addCleanup(setattr, config, "LOOK", config.LOOK)
        config.LOOK = "plain"
        for path, html in pages.items():
            self.assertEqual(self.get(path).read().decode(), html, path)
            self.assertIn("gift-exit</title>", html)
            self.assertNotIn(config.PRODUCT_NAME, html)
        self.assertEqual(json.loads(self.get("/state.json").read())["product"], "gift-exit")

    def test_every_page_has_the_frame(self):
        for path, title, current in (("/", "", None), ("/people", "Known associates | ", "/people"), ("/ask", "Ask the stores | ", "/ask"),
                                     ("/gift/3", "wireless earbuds | ", None), ("/sweater", "The sweater | ", None)):
            html = self.get(path).read().decode()
            self.assertIn(f"<title>{title}{config.PRODUCT_NAME}</title>", html)
            self.assertEqual(html.count('<nav class="side">'), 0 if path == "/" else 1, path)
            self.assertEqual(re.findall(r'<a href="([^"]+)" aria-current="page">', html), [current] if current else [])
            self.assertEqual(re.findall(r'<a href="([^"]+)">', html[html.index("<footer"):]), ["/", "/people", "/ask", "/evidence.txt", "/state.json"])
            self.assertEqual(html.count("<h1>"), 1)
            self.assertNotRegex(html, "(?i)deepgram|voice memo|[^a-z]box connector")
        with self.assertRaises(urllib.error.HTTPError) as gone:
            self.get("/gift/99")
        self.assertIn('<p class="refusal" role="alert">There is nothing at this address.</p>', gone.exception.read().decode())

    def test_a_refusal_is_red_and_a_success_is_not(self):
        for said, red in ((messages.RESET, False), ("This page takes 20 photos and papers a day, and today's are used up. The count starts again at midnight UTC.", True)):
            html = self.get("/?" + urllib.parse.urlencode({"said": said})).read().decode()
            self.assertIn('<p role="status"' + (' class="refusal">' if red else ">") + escape(said), html)


class Same(unittest.TestCase):
    """The forms lead where the plain pages' forms lead, with the same fields. The voice memo is left out, and so is each form
    that needs a model while none is connected."""

    def forms(self, html):
        found = []
        for action, inside in re.findall(r'<form[^>]*action="([^"]+)"[^>]*>(.*?)</form>', html, re.S):
            fields = re.findall(r'<(?:input|textarea|select)[^>]*name="(\w+)"', inside)
            limits = sorted(re.findall(r' (?:maxlength|accept|value|type)="[^"]*"| required', inside))
            found.append((action, fields, limits))
        return sorted(found)

    def check(self, name, *args, without="/memo$"):
        self.assertEqual(self.forms(frame_a.render("h", *getattr(frame_a, name)(*args))),
                         [f for f in self.forms(getattr(page, name)(*args)) if not re.match(without, f[0])], name)

    def test_the_forms_without_a_model(self):
        a = agent()
        seed.plant(a)
        state = view.state(a, full=True)
        for name, args in (("home", (state,)), ("people", (state,)), *(("gift", (g, state)) for g in state["gifts"])):
            self.check(name, *args, without="/(memo|note|photo)$|/gift/[0-9]+/thanks$")

    def test_the_forms(self):
        a = agent(["gemini"])
        self.check("home", view.state(a))
        seed.plant(a)
        a.set_last_day(12, "2028-01-02")
        state = view.state(a, full=True)
        for name, args in (("home", (state,)), ("people", (state,)), ("ask", ("a question",)), *(("gift", (g, state)) for g in state["gifts"])):
            self.check(name, *args)
        self.check("photo", {"id": "ab", "name": "p.jpg", "note": "hm", "at": "2026-12-26T00:00:00Z", "items": [{"item": "sock", "store": "", "bought": ""}]}, state)


class Case(unittest.TestCase):
    def setUp(self):
        self.agent = agent()
        seed.plant(self.agent)

    def shown(self, id):
        state = view.state(self.agent, full=True)
        g = state["gifts"][id - 1]
        return frame_a.render("h", *frame_a.gift(g, state)), g

    def test_where_the_refund_goes(self):
        self.agent.decide(2, "returned")
        said = {r[0]: r[4] for r in rows(frame_a.render("h", *frame_a.home(view.state(self.agent))))}
        for g in view.state(self.agent, full=True)["gifts"]:
            b, cell = g["way_back"], said[f'{g["id"]:04d}']
            if not g["open"] or not b or not b.get("store") or not b.get("read"):
                self.assertEqual(cell, "")
            elif any(r["tells"] for r in b["loud"]):
                self.assertEqual(cell, "Can go to the giver, and the store tells them")
            elif b["loud"]:
                self.assertEqual(cell, "Can go to the giver")
            else:
                self.assertEqual(cell, "Reaches you" if b["quiet"] else "The store's page does not say.")
        self.assertEqual(said["0002"], "")
        read = {"store": "Target", "read": True, "quiet": [], "loud": []}
        for b, word in (({**read, "loud": [{"tells": True}, {"tells": False}]}, "giver told"), ({**read, "quiet": [{}], "loud": [{"tells": False}]}, "giver"),
                        ({**read, "quiet": [{}]}, "you"), (read, "silent"), ({**read, "read": False}, None), ({**read, "store": ""}, None), (None, None)):
            self.assertEqual(view._refund({"state": "undecided"}, b), word)
            self.assertEqual(frame_a.refund({"refund": word}), frame_a.REFUND.get(word, ""))
        self.assertIsNone(view._refund({"state": "returned"}, {**read, "quiet": [{}]}))

    def test_a_store_that_was_read(self):
        html, g = self.shown(1)
        heads = re.findall(r"<h[23][^>]*>(.*?)</h", html)
        self.assertEqual(heads, ["The way back to the store", "Routes that leave the giver out of the money", "Ways to stay away from",
                                 "What the store's page says", "What people report", "A new home", "Not eligible", "Before it leaves the house", "Close the case", "Case history"])
        b = g["way_back"]
        for c in b["claims"]:
            if c["sentence"]:
                self.assertIn(f'“{escape(c["sentence"])}”', html)
        # one row a question, and a sentence that stands under a route is not said again under the money
        table = html[html.index("What the store's page says"):html.index("What people report")]
        self.assertEqual(len(re.findall(r'<td class="name">', table)), len({c["topic"] for c in b["claims"]} - (
            {"money"} if all(c["sentence"] in {r["sentence"] for r in (*b["quiet"], *b["loud"])} for c in b["claims"] if c["topic"] == "money") else set())))
        for r in (*b["quiet"], *b["loud"]):
            self.assertEqual(html.count(f'“{escape(r["sentence"])}”'), 1 + sum(c["sentence"] == r["sentence"] and c["topic"] != "money" for c in b["claims"]))
        above = {r["sentence"] for r in (*b["quiet"], *b["loud"])}
        lower = [c for c in b["claims"] if c["sentence"] and (c["topic"] != "money" or c["sentence"] not in above)]
        self.assertEqual(html.count("See it where the agent read it</a>"), len(above) + len(lower))
        self.assertEqual(html.count("The store&#x27;s page</a>, read <time"), len(b["quiet"]) + len(b["loud"]))
        pages = {c["url"] for c in lower}
        self.assertEqual(table.count("Read from"), 1)
        for url in pages:
            self.assertIn(f'href="{escape(url)}"', table)
        self.assertGreater(len(lower), 2)
        self.assertNotIn("match 0", html)

    def test_no_score_beside_a_person(self):
        state = view.state(self.agent, full=True)
        g = state["gifts"][0]
        g["way_on"]["people"][0]["why"] = "match 0.31"
        self.assertNotIn("0.31", frame_a.gift(g, state)[1])
        self.assertIn("0.31", page.gift(g, state))

    def test_a_store_that_could_not_be_read(self):
        a = self.agent = agent(status=403, body=b"")
        seed.plant(a)
        html, g = self.shown(11)
        self.assertEqual(re.findall(r"<h3[^>]*>(.*?)</h", html)[:2], ["An earlier capture", "What people report"])
        for sentence in g["way_back"]["earlier"]["sentences"]:
            self.assertIn(f"“{escape(sentence)}”", html)
        self.assertIn("This Sprite could not read the store's page.", html)
        self.assertIn("The store answered 403.", html)
        self.assertRegex(html, r'id="last-day"><th scope="row">Last day to return</th><td>The store.s page does not say.</td>')
        html, _ = self.shown(12)
        self.assertIn("<p>You haven't said which store it came from.</p>", html)

    def test_each_state(self):
        who = lambda name: self.agent.records.person_named(name)["id"]
        self.agent.decide(1, "returned")
        self.agent.decide(4, "kept")
        self.agent.give(7, who("Desmond Fipps"), already=True)
        self.agent.plan(5, who("Lupe Tansy"), "2027-01-30")
        for id, words, is_open in ((1, "Returned to Target", False), (4, "Kept", False), (7, "Rehomed with Desmond Fipps", False),
                                   (5, "Rehoming with Lupe Tansy on 30 January 2027", True), (2, "In custody", True)):
            html, _ = self.shown(id)
            self.assertIn(f'<th scope="row">Status</th><td>{words}</td>', html)
            self.assertEqual("Close the case" in html, is_open)
            self.assertEqual("Plan it for" in html, is_open)
        self.assertIn("30 January 2027, 14:00 UTC", self.shown(5)[0])

    def test_forty_gifts_and_none(self):
        for i in range(28):
            self.agent.file({"people": [{"name": "Ed", "circles": ["work"]}], "gifts": [{"item": f"tie rack {i}", "giver": "Ed"}]})
        self.assertIn('<th scope="row">Case</th><td>0040</td>', self.shown(40)[0])
        self.assertEqual(frame_a.people(view.state(self.agent))[1].count('<td class="name">'), 13)
        self.assertNotIn('class="name"', frame_a.people(view.state(agent()))[1])
        self.assertIn("No store sentence is on file yet.", frame_a.ask("q", [])[1])

    def test_evidence(self):
        c = next(c for c in self.shown(1)[1]["way_back"]["claims"] if c["sentence"])
        found, times = self.agent.library.read(c["sha256"])
        html = frame_a.evidence(found, times, 1234, found.place(c["sentence"]))[1]
        self.assertIn(f'<mark id="sentence">{escape(c["sentence"])}</mark>', html)
        self.assertEqual(re.findall(r'<th scope="row">(.*?)</th>', html), ["Store's page", "Read (UTC)", "SHA-256 of the page as fetched", "Size in bytes",
                                                                         "Heading it stood under", "Excerpt"])

    def test_answers_are_the_stores_sentences(self):
        c = next(c for c in self.shown(1)[1]["way_back"]["claims"] if c["sentence"])
        among = {"sentences": 74, "stores": 24, "reranked": True, "hybrid": True}
        html = frame_a.ask("<q>", [{**c, "store": "Target", "score": .05, "among": among, "on_show": False}])[1]
        self.assertIn('<td class="name">Target</td>', html)
        self.assertIn(f"<p>{page.order_from(among)}</p>", html)
        self.assertNotIn("0.05", html)
        self.assertNotIn("See it where", html)
        self.assertNotIn("<q>", html)


class Tinsel(unittest.TestCase):
    def test_the_collars_colors_and_no_motion(self):
        svg = frame_a.tinsel()
        long, high = map(int, re.search(r'width="(\d+)" height="(\d+)"', svg).groups())
        self.assertGreaterEqual(long * 28 / high, 1920, "one strip is as wide as the widest window")
        self.assertGreaterEqual(long * 18 / high, 640)
        self.assertEqual(set(re.findall(r'fill="(#\w+)"', svg)), {"#ce2660", "#2d6c57", "#f0c669", "#ffffff", "#030305"})
        self.assertNotIn("animat", svg)


if __name__ == "__main__":
    unittest.main()
