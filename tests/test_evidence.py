import hashlib
import html
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from tests.support import STORE_PAGE, agent, page
from gift_exit import app, records, rules, seed, view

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
        with mock.patch.object(records, "now", return_value=records.now()):  # every page is read in the same second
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

    def status(self, path):
        try:
            with urllib.request.urlopen(self.at + path) as answer:
                return answer.status, answer.read().decode()
        except urllib.error.HTTPError as no:
            with no:
                return no.code, no.read().decode()

    def test_the_view_names_the_page_the_time_the_hash_and_the_size(self):
        s = view.sentences(app.AGENT)[0]
        body = self.get(f"/evidence/{s['sha256']}?" + urllib.parse.urlencode({"q": s["sentence"]})).decode()
        self.assertEqual(hashlib.sha256(STORE_PAGE).hexdigest(), s["sha256"])
        for part in (s["store"], f'href="{html.escape(s["url"])}"', s["fetched"], s["sha256"], f"<dd>{len(STORE_PAGE):,}</dd>"):
            self.assertIn(part, body)
        self.assertNotIn("Filler line number 24", body)

    def test_whole_pages_and_bytes_are_not_served(self):
        sha = view.sentences(app.AGENT)[0]["sha256"]
        for path in (f"/evidence/{sha}.txt", f"/evidence/{sha}.bytes", f"/evidence/{sha}"):
            code, body = self.status(path)
            self.assertEqual(code, 404)
            self.assertNotIn("Filler", body)
        self.assertNotIn("Filler", self.get("/evidence.txt").decode())

    def test_only_a_sentence_on_show_opens_the_view(self):
        s = view.sentences(app.AGENT)[0]
        on_the_page = "Filler line number 7 about other things."
        self.assertIn(on_the_page.encode(), STORE_PAGE)
        for quoted in (on_the_page, s["sentence"][:-10], "We tell <b>everyone</b> about it.", "a" * 10_000, s["sentence"] + " " * 10_000, ""):
            code, body = self.status(f"/evidence/{s['sha256']}?" + urllib.parse.urlencode({"q": quoted}))
            self.assertEqual(code, 404, quoted[:40])
            for text in ("Filler", "recipient", "everyone", "aaaa"):
                self.assertNotIn(text, body)

    def test_a_sentence_from_one_page_does_not_open_another(self):
        s = view.sentences(app.AGENT)[0]
        self.assertEqual(self.status("/evidence/" + "0" * 64 + "?" + urllib.parse.urlencode({"q": s["sentence"]}))[0], 404)

    def test_an_answer_to_a_question_links_only_to_a_sentence_on_show(self):
        s = view.sentences(app.AGENT)[0]
        hit = {"store": s["store"], "score": .5, "url": s["url"], "fetched": s["fetched"], "sha256": s["sha256"]}
        app.AGENT.ask_stores = lambda q: [{**hit, "sentence": s["sentence"]}, {**hit, "sentence": "Filler line number 7 about other things."}]
        self.addCleanup(lambda: app.AGENT.__dict__.pop("ask_stores"))
        self.assertEqual(self.get("/ask?q=money").decode().count('href="/evidence/'), 1)

    def test_the_check_from_outside_passes_and_fails_when_a_sentence_changes(self):
        """The stores' pages come from a stand-in for curl; the agent's own answers come over HTTP."""
        script = Path(__file__).parent.parent / "tools" / "check-evidence.sh"
        with tempfile.TemporaryDirectory() as box:
            (Path(box) / "store.html").write_bytes(STORE_PAGE)
            fake = Path(box) / "curl"
            fake.write_text(f"""#!/bin/sh
case "$*" in
  *{self.at}*) exec {shutil.which("curl")} "$@" ;;
esac
while [ "$1" != -o ]; do shift; done
cp {box}/store.html "$2"
""")
            fake.chmod(0o755)
            run = lambda: subprocess.run([script, self.at], capture_output=True, text=True, env={**os.environ, "PATH": f"{box}:{os.environ['PATH']}"})
            good = run()
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            lines = good.stdout.splitlines()
            self.assertEqual(len(lines), len(view.sentences(app.AGENT)) + 3)
            self.assertTrue(any(x.startswith("store page: yes | excerpt: yes | same bytes: yes |") for x in lines))
            self.assertIn("A hash can only be compared when the store sends the same bytes to both machines.", lines[-1])
            real = view.sentences
            try:
                view.sentences = lambda a: [{**s, "sentence": s["sentence"].replace("recipient", "giver")} for s in real(a)]
                lost = run()
                self.assertIn("store page: NO |", lost.stdout)
                view.sentences = real
                listed = self.get("/evidence.txt").decode().replace("30 days", "90 days")
                (Path(box) / "list").write_text(listed)
                fake.write_text(fake.read_text().replace("case ", f'case "$*" in */evidence.txt) exec cat {box}/list ;; esac\ncase ', 1))
                self.assertEqual(run().returncode, 1)
                fake.write_text(fake.read_text().replace("while ", "exit 22\nwhile "))
                self.assertIn("store page: not read | excerpt: yes | same bytes: - |", run().stdout)
            finally:
                view.sentences = real


class Excerpt(unittest.TestCase):
    SENTENCE = "We refund the recipient on a gift card."

    def cut(self, before, after):
        p = page(f"<p>{before}{self.SENTENCE}{after}</p>".encode())
        return p.excerpt(p.place(self.SENTENCE))

    def test_at_most_300_characters_a_side_cut_between_words(self):
        words = [f"word{i}" for i in range(400)]
        text = " ".join(words)
        before, after, cut_before, cut_after = self.cut(text + ". ", " " + text.capitalize())
        self.assertTrue(cut_before and cut_after)
        for side in (before, after):
            self.assertTrue(280 < len(side) <= 300, len(side))
            self.assertLessEqual({w.strip(".").lower() for w in side.split()}, set(words))

    def test_a_short_page_is_not_marked_as_cut(self):
        self.assertEqual(self.cut("Hello there. ", " Bye now."), ("Hello there. ", " Bye now.", False, False))

    def test_neighbouring_blocks_count_toward_the_300(self):
        p = page(b"".join(b"<p>Line %d of the page.</p>" % i for i in range(40)) + f"<p>{self.SENTENCE}</p><p>The end.</p>".encode())
        before, after, cut_before, cut_after = p.excerpt(p.place(self.SENTENCE))
        self.assertTrue(before.endswith("Line 39 of the page.\n") and len(before) <= 300)
        self.assertEqual((after, cut_before, cut_after), ("\nThe end.", True, False))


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
