"""A photo becomes a gift. Every model answer here is a hand-written fixture."""
import base64
import html
import json
import re
import threading
import unittest
import urllib.parse
import urllib.request

from tests.support import agent
from tests.test_limits import few, model_calls
from gift_exit import app, config, sweater, view
from gift_exit.agent import Refused

OWL = b"\xff\xd8owl\x00\r\n"


class Photo(unittest.TestCase):
    """Over HTTP, the way the page sends it."""

    def start(self, fixture="model_photo", granted=("gemini",), **changed):
        self.a = app.AGENT = few(agent(list(granted), {":generateContent": fixture, "upload/files/content": "box_upload"}), **{"model": 99, **changed})
        self.server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.at = f"http://127.0.0.1:{self.server.server_port}"

    def open(self, request):
        with urllib.request.urlopen(request) as answer:
            return answer.url.removeprefix(self.at), html.unescape(answer.read().decode())

    def send(self, kind="image/jpeg", note="It blinks"):
        edge = "edge"
        body = (f'--{edge}\r\nContent-Disposition: form-data; name="note"\r\n\r\n{note}\r\n--{edge}\r\n'
                f'Content-Disposition: form-data; name="photo"; filename="owl.jpg"\r\nContent-Type: {kind}\r\n\r\n').encode() + OWL + f"\r\n--{edge}--\r\n".encode()
        return self.open(urllib.request.Request(self.at + "/photo", body, {"Content-Type": f"multipart/form-data; boundary={edge}"}))

    def add(self, there, page, n=0, **changed):
        """Presses the button on the page's n-th form, with the fields as they stand unless changed."""
        inside = re.findall(r'<form method="post" action="/photo/[^"]+/add">(.*?)</form>', page, re.S)[n]
        fields = {name: (re.search(r'value="([^"]*)"', rest) or [0, ""])[1] for name, rest in re.findall(r'<input[^>]*name="(\w+)"([^>]*)>', inside)}
        fields |= {"giver": "Aunt Carol", "circles": "family", **changed}
        return self.open(urllib.request.Request(self.at + there + "/add", urllib.parse.urlencode(fields).encode()))

    def nothing_new(self):
        self.assertEqual((self.a.records.gifts(), self.a.records.people(), self.a.records.rows("select * from drafts"), self.a.records.rows("select * from files")),
                         ([], [], [], []))

    def test_fixture_item_and_known_store(self):
        self.start("model_receipt")
        there, page = self.send()
        self.assertRegex(there, r"^/photo/[0-9a-f]{32}$")
        for value in ("waffle maker", "Target", "2026-12-12", "It blinks"):
            self.assertIn(f'value="{value}"', page)
        for name in ("item", "giver", "circles", "store", "received", "bought", "present", "said"):
            self.assertIn(f'name="{name}"', page)
        self.assertEqual(self.a.records.gifts(), [], "nothing counts before the owner has checked it")
        where, _ = self.add(there, page, item="waffle maker, chrome", received="2026-12-25")
        gift, = self.a.records.gifts()
        self.assertEqual(where, f"/gift/{gift['id']}")
        self.assertEqual((gift["item"], gift["store"], gift["bought"], gift["received"], gift["said"], self.a.records.person(gift["giver_id"])["name"]),
                         ("waffle maker, chrome", "Target", "2026-12-12", "2026-12-25", "It blinks", "Aunt Carol"))
        self.assertTrue(view.sentences(self.a))
        self.assertTrue(all(self.a.library.saved(s["url"]).find(s["sentence"]) for s in view.sentences(self.a)))
        self.assertEqual(self.a.limits.today()["photo"]["used"], 1)
        row, = self.a.records.rows("select * from files")
        self.assertEqual((row["gift_id"], row["kind"], row["name"], row["place"], self.a.disk.get(row["ref"])), (gift["id"], "photo", "owl.jpg", "disk", OWL))
        self.assertEqual(self.a.records.rows("select * from drafts"), [])
        self.assertFalse((self.a.waiting.folder / there.removeprefix("/photo/")).exists())

    def test_fixture_the_picture_goes_through_the_one_model_call(self):
        self.start()
        self.send()
        call, = [c for c in self.a.sent.calls if ":generateContent" in c[1]]
        part = json.loads(call[2])["contents"][0]["parts"][0]["inlineData"]
        self.assertEqual((part["mimeType"], base64.b64decode(part["data"])), ("image/jpeg", OWL))
        self.assertEqual(self.a.limits.today()["model"]["used"], 1)

    def test_fixture_item_and_unknown_store(self):
        self.start("model_photo_unknown_store")
        there, page = self.send()
        self.assertIn('value="Hollow Tree Gifts"', page)
        where, shown = self.add(there, page)
        gift, = self.a.records.gifts()
        self.assertEqual((gift["item"], gift["store"], gift["last_day"]), ("ceramic owl lamp", "Hollow Tree Gifts", None))
        self.assertEqual((view.sentences(self.a), self.a.waker.pending(), self.a.waker.automations.held), ([], [], {}))
        self.assertIn("Hollow Tree Gifts isn't on the list of stores this agent reads.", shown)

    def test_fixture_unreadable_picture(self):
        self.start("model_photo_nothing")
        there, page = self.send()
        self.assertIn("No present could be made out in that photo.", page)
        self.assertIn('<a href="#typed">Go to the form</a>', page)
        self.nothing_new()

    def test_no_model_switched_on(self):
        self.start(granted=())
        there, page = self.send()
        self.assertIn("A photo can't be read yet, because no model is connected.", page)
        self.assertIn('<a href="#typed">Go to the form</a>', page)
        self.assertRegex(page, r'<h3 id="typed">Or fact by fact</h3>\s*<form method="post" action="/gift">')
        self.nothing_new()
        self.assertEqual((model_calls(self.a.sent), self.a.limits.today()["photo"]["used"]), (0, 0))

    def test_fixture_the_daily_photo_limit(self):
        self.start(photo=2)
        for i in range(2):
            self.assertTrue(self.send(note=f"photo {i}")[0].startswith("/photo/"))
        there, page = self.send(note="photo 3")
        self.assertIn("This page takes 2 photos and papers a day, and today's are used up.", page)
        self.assertEqual((model_calls(self.a.sent), self.a.records.gifts(), len(self.a.records.rows("select * from drafts"))), (2, [], 2))

    def test_fixture_it_hangs_on_the_sweater_as_a_parcel(self):
        self.start()
        self.add(*self.send())
        gift, = view.state(self.a)["gifts"]
        self.assertEqual(sweater.kind_of(gift), ("ceramic owl lamp", gift["id"]))
        self.assertIn(f'<a href="/gift/{gift["id"]}" aria-label="ceramic owl lamp">', self.open(self.at + "/sweater")[1])

    def test_fixture_a_receipt_with_two_presents_is_added_one_at_a_time(self):
        self.start("model_receipt_two")
        there, page = self.send()
        where, page = self.add(there, page, 1)
        self.assertEqual((where.partition("?")[0], [g["item"] for g in self.a.records.gifts()]), (there, ["tie rack"]))
        self.assertNotIn("tie rack", page)
        self.add(there, page)
        self.assertEqual([g["item"] for g in self.a.records.gifts()], ["tie rack", "fondue fountain"])
        self.assertIn("/?", self.add(there, page)[0])  # the button pressed again on an old page adds nothing
        self.assertEqual((len(self.a.records.gifts()), len(self.a.records.rows("select * from files"))), (2, 2))

    def test_fixture_the_photo_goes_to_box_when_it_is_granted(self):
        self.start(granted=("gemini", "box"))
        self.add(*self.send())
        self.assertEqual([r["place"] for r in self.a.records.rows("select place from files")], ["box"])

    def test_a_full_ledger_and_a_strange_file_cost_no_call(self):
        self.start()
        self.assertIn("That kind of picture can't be read.", self.send("image/gif")[1])
        carol = self.a.records.save_person("Carol")
        for i in range(config.MAX_GIFTS):
            self.a.records.add_gift(f"sock {i}", carol)
        self.assertIn("The ledger is full.", self.send()[1])
        self.assertEqual((model_calls(self.a.sent), self.a.limits.today()["photo"]["used"]), (0, 0))

    def test_fixture_without_a_giver_it_is_not_added(self):
        self.start()
        draft = self.a.read_photo(OWL, "image/jpeg", "owl.jpg")
        with self.assertRaisesRegex(Refused, "the person who gave it"):
            self.a.add_from_photo(draft, 0, {"name": ""}, {"item": "owl", "giver": " "})
        self.assertEqual(len(self.a.records.rows("select * from drafts")), 1)


if __name__ == "__main__":
    unittest.main()
