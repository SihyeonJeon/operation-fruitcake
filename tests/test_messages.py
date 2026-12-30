"""The pages without a model, and what they say after each action."""
import http.client
import re
import threading
import unittest
import urllib.parse
import urllib.request
from html import escape, unescape

from tests.support import agent
from gift_exit import app, config, frame_a, messages, seed, view

SLOW = "This looks at the store's pages and can take up to 5 seconds."
SLOWEST = "This works out every gift again and can take up to 20 seconds."


def setUpModule():
    unittest.addModuleCleanup(setattr, config, "LOOK", config.LOOK)
    config.LOOK = "a"


class Site(unittest.TestCase):
    granted = ()

    def setUp(self):
        self.agent = app.AGENT = agent(list(self.granted), {":generateContent": "model_note"})
        seed.plant(self.agent, work_out=False)
        server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        messages.given.clear()

    def get(self, path, said=None):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}" + ("" if said is None else "?" + urllib.parse.urlencode({"said": said}))) as answer:
            return answer.read().decode()

    def post(self, path, **fields):
        """Presses a button. Returns where it led, without its question part, and (the message there, whether it is red)."""
        wire = http.client.HTTPConnection("127.0.0.1", self.port)
        wire.request("POST", path, urllib.parse.urlencode(fields), {"Content-Type": "application/x-www-form-urlencoded"})
        there = wire.getresponse().getheader("Location")
        wire.close()
        return there.partition("?")[0], self.message(self.get(there.partition("#")[0]))

    def message(self, html):
        found = re.findall(r'<p role="status"( class="refusal")?>(.*?)</p>', html)
        self.assertLessEqual(len(found), 1)
        return (unescape(re.sub("<[^>]+>", "", found[0][1])), bool(found[0][0])) if found else None

    def who(self, name):
        return self.agent.records.person_named(name)["id"]


class After(Site):
    """b. A message after each action."""

    GNOME = {"item": "gnome", "giver": "Aunt Marigold", "circles": "family", "store": "Target"}

    def test_each_action(self):
        for path, fields, there, said in (
                ("/gift", self.GNOME, "/gift/13", "Case opened."),
                ("/gift/1/plan", {"person": self.who("Lupe Tansy")}, "/gift/1", "Planned for Lupe Tansy on 30 January 2027."),
                ("/gift/1/work", {}, "/gift/1", "Worked out again."),
                ("/gift/1/day", {"day": "2028-03-05"}, "/gift/1", "Last day set to 5 March 2028."),
                ("/gift/1/decide", {"state": "returned"}, "/gift/1", "Marked as returned. The pin is off the sweater."),
                ("/gift/2/decide", {"state": "kept"}, "/gift/2", "Marked as kept. The pin is off the sweater."),
                ("/gift/3/give", {"person": self.who("Lupe Tansy")}, "/gift/3", "Marked as given to Lupe Tansy. The pin is off the sweater."),
                ("/person", {"name": 'Ed "<b>"'}, "/people", 'Saved: Ed "<b>".'),
                ("/person", {"name": "aunt marigold", "likes": "tea"}, "/people", "Saved: Aunt Marigold."),
                ("/reset", {}, "/", "The invented household is back as it was.")):
            self.assertEqual(self.post(path, **fields), (there, (said, False)), path)

    def test_the_message_stands_under_the_heading(self):
        self.assertIn('<h1>Known associates</h1><p role="status">Saved: Lupe Tansy.</p>', self.get("/people", "Saved: Lupe Tansy."))

    def test_a_refusal_stays_red(self):
        lupe = self.who("Lupe Tansy")
        for path, fields, there, said in (
                ("/gift", {"item": "gnome"}, "/", "The note names no gift together with the person who gave it."),
                ("/person", {}, "/", "A person needs a name."),
                ("/gift/1/plan", {"person": self.who("Uncle Thaddeus")}, "/gift/1",
                 "Uncle Thaddeus was there when you opened it. Uncle Thaddeus and Aunt Marigold are both in your family circle."),
                ("/gift/1/plan", {"person": lupe, "day": "2020-01-01"}, "/gift/1", "Pick a day from today on. Lupe Tansy has no occasion recorded."),
                ("/gift/1/day", {"day": "soon"}, "/gift/1", "That date can't be read."),
                ("/gift/1/decide", {"state": "lost"}, "/gift/1", "That isn't one of the choices."),
                ("/gift/1/thanks", {"said": "x"}, "/gift/1", "Drafting the note needs the model connector, and none is connected yet."),
                ("/note", {"note": "x"}, "/", "Reading a note in your own words needs the model connector, and none is connected yet. "
                 "The form below takes the same facts one by one."),
                ("/gift/1/file", {}, "/gift/1", "That isn't a photo or a PDF."),
                ("/gift", {"item": "x" * 21000}, "/", "That is too large; the limit is 20 KB.")):
            self.assertEqual(self.post(path, **fields), (there, (said, True)), path)
            messages.given.clear()
            self.assertEqual(self.message(self.get(there, said)), (said, True), "known from the records alone")
        self.post("/gift/1/decide", state="kept")
        self.assertEqual(self.post("/gift/1/work"), ("/gift/1", ("This gift is already kept.", True)))

    def test_a_wake_up_that_could_not_be_scheduled(self):
        self.agent.waker.automations.create = lambda name, at: (_ for _ in ()).throw(RuntimeError("sprite-env automation create: full"))
        red = ("Saved, but the wake-up could not be scheduled: sprite-env automation create: full", True)
        self.assertEqual(self.post("/gift/1/plan", person=self.who("Lupe Tansy")), ("/gift/1", red))
        self.assertEqual(self.post("/gift", **self.GNOME), ("/gift/13", red))
        self.assertIsNone(self.message(self.get("/gift/1", messages.UNSCHEDULED + "call this number")))

    def test_an_invented_message_is_not_shown(self):
        self.post("/gift/2/decide", state="kept")
        for path, said in (("/", "Your refund is ready."), ("/", "Case opened."), ("/", "13 cases opened."), ("/", "1 cases opened."), ("/", "Saved: Lupe Tansy."),
                           ("/people", "Saved: Mallory."), ("/people", messages.RESET), ("/gift/1", "Planned for Mallory on 30 January 2027."),
                           ("/gift/1", "Planned for Lupe Tansy on 30 January 2027."), ("/gift/1", "Last day set to 5 March 2028."),
                           ("/gift/1", "Marked as returned. The pin is off the sweater."), ("/gift/2", "Marked as returned. The pin is off the sweater."),
                           ("/gift/1", "Marked as given to Lupe Tansy. The pin is off the sweater."), ("/gift/1", "This gift is already lost."),
                           ("/gift/1", "case opened."), ("/gift/1", "Case opened. Call this number."), ("/", "A person needs a name. Call this number.")):
            self.assertIsNone(self.message(self.get(path, said)), said)
        self.assertEqual(self.message(self.get("/", "12 cases opened.")), ("12 cases opened.", False))
        self.assertNotIn("Go to the form", self.get("/?form=typed&said=x"))

    def test_the_plain_pages_get_no_new_message(self):
        config.LOOK = "plain"
        self.addCleanup(setattr, config, "LOOK", "a")
        for path, fields, there in (("/gift", self.GNOME, "/gift/13"), ("/gift/1/work", {}, "/gift/1"), ("/gift/1/decide", {"state": "kept"}, "/gift/1"),
                                    ("/person", {"name": "Ed"}, "/people")):
            self.assertEqual(self.post(path, **fields), (there, None))
        self.assertEqual(self.post("/reset"), ("/", (messages.RESET, False)))
        self.assertIn('<p role="status">anything</p>', self.get("/", "anything"))


class Several(Site):
    granted = ("gemini",)

    def test_several_gifts(self):
        before = len(self.agent.records.gifts())
        there, said = self.post("/note", note="two presents")
        n = len(self.agent.records.gifts()) - before
        self.assertGreater(n, 1)
        self.assertEqual((there, said), ("/", (f"{n} cases opened.", False)))

    def test_every_form_is_back(self):
        """a. With a model the pages have what they had."""
        home, case = self.get("/"), self.get("/gift/1")
        for words in ('<h3 id="tell">Tell it in your own words</h3>', "<h3>Or send a photo</h3>", '<h3 id="typed">Or fill in the form</h3>'):
            self.assertIn(words, home)
        self.assertEqual(re.findall(r'action="(/\w+)"', home), ["/note", "/photo", "/gift", "/reset"])
        self.assertIn("<p>Used today: 0 of 40 notes, 0 of 20 photos and papers, 0 of 200 calls to the model.</p>", home)
        self.assertIn('<p class="refusal">Not connected yet: Pinecone.</p>', home)
        self.assertIn("Cover story", case)
        self.assertIn('action="/gift/1/thanks"', case)


class Without(Site):
    def test_the_forms_that_need_a_model_are_left_out(self):
        home, case = self.get("/"), self.get("/gift/1")
        self.assertEqual(re.findall(r'action="(/\w+)"', home), ["/gift", "/reset"])
        self.assertIn('<h2 id="new">Open a new case</h2>\n<h3 id="typed">Fill in the form</h3>', home)
        self.assertNotIn("Used today", home)
        self.assertIn('<p class="refusal">Not connected yet: Pinecone.</p>', home)
        for html in (home, case):
            self.assertNotRegex(html, "(?i)own words|send a photo|cover story|thank|the model")

    def test_nothing_is_missing_with_pinecone(self):
        s = view.state(self.agent)
        s["connected"]["pinecone"] = True
        self.assertNotIn("Not connected", frame_a.home(s)[1])

    def test_words_for_slow_actions(self):
        """c. Each stands right under its button."""
        words = lambda html: [(unescape(a), unescape(b)) for a, b in re.findall(r'>([^<]+)</button></p></form><p class="wait">([^<]+)</p>', html)]
        self.assertEqual(words(self.get("/")), [("Add to the file", SLOW), ("Reset the household", SLOWEST)])
        self.assertEqual(words(self.get("/gift/1")), [("Work it out again", SLOW)])
        self.assertIn("main p.wait { margin: 8px 0 0; }", self.get("/a/style.css"))

    def test_the_section_a_page_belongs_to(self):
        """d. A case file belongs to the gifts; an evidence view to none."""
        self.agent.work_out(1)
        mark = lambda path: re.findall(r'<a href="([^"]+)" aria-current="(\w+)">', self.get(path))
        self.assertEqual(mark("/gift/1"), [("/", "true")])
        self.assertEqual((mark("/people"), mark("/ask"), mark("/sweater")), ([("/people", "page")], [("/ask", "page")], []))
        proof = re.search(r'href="(/evidence/[^"#]+)', self.get("/gift/1"))
        self.assertEqual(mark(unescape(proof.group(1))), [])

    def test_the_person_form(self):
        """e."""
        self.assertIn('<label>Date of the occasion <input type="date" name="date"></label>', self.get("/people"))


class History(Site):
    """f. Case history in sentences."""

    def lines(self, id):
        g = view.gift(self.agent, self.agent.records.gift(id), {p["id"]: p["name"] for p in self.agent.records.people()}, full=True)
        return [frame_a.event(h) for h in g["history"]]

    def test_each_kind(self):
        a, lupe = self.agent, self.who("Lupe Tansy")
        a.set_last_day(1, "2028-03-05")
        self.post("/gift/1/plan", person=self.who("Uncle Thaddeus"))
        a.plan(1, lupe)
        a.records.note(1, "thank-you", {"note": "Dear aunt"})
        a.records.note(1, "smelled", {"like": "pine"})
        a.give(1, lupe)
        a.decide(2, "returned")
        self.assertEqual(self.lines(1), [
            "Case opened. Given by Aunt Marigold.", "Last day set to 5 March 2028.",
            "Not given to Uncle Thaddeus. Uncle Thaddeus was there when you opened it. Uncle Thaddeus and Aunt Marigold are both in your family circle.",
            "Planned for Lupe Tansy on 30 January 2027.", "Thank-you note drafted.", "smelled: like pine", "Marked as given to Lupe Tansy."])
        self.assertEqual(self.lines(2), ["Case opened. Given by Uncle Thaddeus.", "Marked as returned."])
        barnaby = a.records.gift(3)["giver_id"]
        a.give(3, barnaby, already=True)
        self.assertRegex(self.lines(3)[-1], r"^Marked as given to Barnaby Quill\. Outside the circle rule: .+\.$")
        html = self.get("/gift/1")
        for line in self.lines(1):
            self.assertIn(f"</b> {escape(line)}</td>", html)


del Site

if __name__ == "__main__":
    unittest.main()
