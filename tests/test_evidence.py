import hashlib
import html
import re
import subprocess
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tests.support import STORE_PAGE, agent, page
from gift_exit import app, rules, seed, view

HM = "Merchandise being returned with an H&M gift receipt or purchased with an H&M gift card will be issued a refund in the form of a merchandise credit."


class Place(unittest.TestCase):
    def test_a_label_joined_to_its_sentence_is_shown_as_two_pieces(self):
        p = page(b"<ul><li><b>Gift returns:<br>\r\n </b>Refund is issued as store credit.</li></ul>")
        place = p.place("Gift returns: Refund is issued as store credit.")
        self.assertEqual(place["pieces"], ["Gift returns:", "Refund is issued as store credit."])

    def test_only_the_pieces_of_the_sentence_are_listed(self):
        p = page(b"<p>First of all, <i>this</i>. We refund the <b>recipient</b> on a card. Then <i>that</i>.</p>")
        self.assertEqual(p.place("We refund the recipient on a card.")["pieces"], ["We refund the", "recipient", "on a card."])

    def test_text_from_a_script_is_marked_as_data(self):
        p = page(b'<script type="application/json">{"title":"How do refunds work?","body":"You get a refund on a gift card."}</script>')
        place = p.place("You get a refund on a gift card.")
        self.assertEqual((place["data"], place["heading"]), (True, "How do refunds work?"))

    def test_a_sentence_the_page_lacks_has_no_place(self):
        self.assertIsNone(page().place("We never tell the purchaser that a gift was returned."))


class Money(unittest.TestCase):
    def test_h_and_m_states_where_the_money_goes(self):
        p = page(f"<p>{html.escape(HM)}</p>".encode(), "H&M")
        quiet, loud = rules.routes(rules.check(rules.read_by_pattern([p]), [p]))
        self.assertEqual(([(r["to"], r["sentence"]) for r in quiet], loud), ([("you", HM)], []))

    def test_information_is_not_informing(self):
        s = ("The original purchaser will be refunded if a gift recipient refund is not clearly requested and complete gift "
             "recipient information is not included.")
        p = page(f"<p>{s}</p>".encode(), "REI")
        claims = rules.check(rules.read_by_pattern([p]), [p])
        self.assertEqual([c.statement for c in claims if c.topic == "told"], [rules.SILENT])
        self.assertIn(s, [c.sentence for c in claims if c.topic == "money"])


class Served(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.AGENT = agent()
        seed.plant(app.AGENT)
        cls.server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.at = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.at + path) as answer:
            return answer.read()

    def test_every_sentence_on_a_gift_page_links_to_its_place(self):
        shown = 0
        for g in app.AGENT.records.gifts():
            body = self.get(f"/gift/{g['id']}").decode()
            links = re.findall(r'href="(/evidence/[^"]+)"', body)
            for link in links:
                there = self.get(html.unescape(link).partition("#")[0]).decode()
                quoted = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(link)).query)["q"][0]
                self.assertIn(f'<mark id="sentence">{html.escape(quoted)}</mark>', there)
                shown += 1
            self.assertEqual(len(links), body.count("The store's page</a>, read"))
        self.assertGreater(shown, 20)

    def test_the_bytes_have_the_hash_and_a_made_up_sentence_is_called_out(self):
        s = view.sentences(app.AGENT)[0]
        self.assertEqual(self.get(f"/evidence/{s['sha256']}.bytes"), STORE_PAGE)
        self.assertEqual(hashlib.sha256(STORE_PAGE).hexdigest(), s["sha256"])
        body = self.get(f"/evidence/{s['sha256']}?q=" + urllib.parse.quote("We tell <b>everyone</b> about it.")).decode()
        self.assertIn("This is not in the text of the page", body)
        self.assertNotIn("<mark", body)
        self.assertNotIn("<b>everyone", body)

    def test_unknown_bytes_are_not_found(self):
        with self.assertRaises(urllib.error.HTTPError) as no:
            self.get("/evidence/" + "0" * 64)
        self.assertEqual(no.exception.code, 404)
        no.exception.close()

    def test_the_check_from_outside_passes_and_fails_when_a_sentence_changes(self):
        script = Path(__file__).parent.parent / "tools" / "check-evidence.sh"
        good = subprocess.run([script, self.at], capture_output=True, text=True)
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
        self.assertRegex(good.stdout, r"\n\d+ sentences, (\d+) in the served text with matching bytes, 0 not\.")
        real = view.sentences
        try:
            view.sentences = lambda a: [{**s, "sentence": s["sentence"].replace("30", "90")} for s in real(a)]
            self.assertEqual(subprocess.run([script, self.at], capture_output=True).returncode, 1)
        finally:
            view.sentences = real


class Keeping(unittest.TestCase):
    def test_bytes_stay_while_a_sentence_is_shown_and_go_after(self):
        a = agent()
        carol = a.records.save_person("Carol", ["family"])
        old, new = a.records.add_gift("scarf", carol, "REI"), a.records.add_gift("hammock", carol, "REI")
        a.work_out(old)
        first = view.sentences(a)[0]["sha256"]
        with a.records.write() as db:
            db.execute("update pages set fetched='2020-01-01T00:00:00Z'")
        a.library.fetcher = lambda url: (200, STORE_PAGE + b"<p>One more line on the page.</p>", "")
        a.work_out(new)
        self.assertIsNotNone(a.library.read(first)[0])
        a.work_out(old)
        a.library.prune()
        self.assertIsNone(a.library.read(first)[0])
        self.assertFalse((a.library.folder / f"{first}.html").exists())


if __name__ == "__main__":
    unittest.main()
