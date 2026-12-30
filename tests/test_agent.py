import datetime as dt
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from tests.support import agent
from gift_exit import app, config, seed, wake
from gift_exit.agent import Refused
from gift_exit.gateway import GatewayError
from gift_exit.records import now, stamp

NOTE = "Aunt Carol gave me a waffle maker from Target and Dave from work gave me a candle"


class Intake(unittest.TestCase):
    def check_two(self, a):
        self.assertEqual([(g["item"], a.records.person(g["giver_id"])["name"], g["store"]) for g in a.records.gifts()],
                         [("waffle maker", "Aunt Carol", "Target"), ("candle", "Dave", "")])
        self.assertEqual([(p["name"], p["circles"]) for p in a.records.people()], [("Aunt Carol", ["family"]), ("Dave", ["work"])])

    def test_fixture_note_gives_two_gifts_and_two_people(self):
        a = agent(["gemini"], {":generateContent": "model_note"})
        a.read_note(NOTE)
        self.check_two(a)
        method, url, body = a.sent.calls[-1]
        self.assertEqual((method, url), ("POST", f"{config.GATEWAY}/gemini/fixture-id/v1beta/models/fixture-model:generateContent"))
        self.assertIn(b"waffle maker from Target", body)

    def test_fixture_memo_goes_through_deepgram_to_the_same_place(self):
        a = agent(["gemini", "deepgram"], {":generateContent": "model_note", "v1/listen": "deepgram_listen"})
        words = a.hear(b"RIFF....", "audio/wav")
        self.assertEqual(words.rstrip("."), NOTE)
        a.read_note(words)
        self.check_two(a)

    def test_fixture_answer_that_is_not_json_leaves_the_ledger_alone(self):
        a = agent(["gemini"], {":generateContent": "box_upload"})
        with self.assertRaises(GatewayError):
            a.read_note(NOTE)
        self.assertEqual((a.records.gifts(), a.records.people()), ([], []))

    def test_without_a_model_the_note_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(Refused, "none is connected yet"):
            agent().read_note(NOTE)

    def test_a_present_named_as_who_was_there_is_dropped(self):
        a = agent()
        a.file({"gifts": [{"item": "Waffle maker", "giver": "Aunt Carol", "present": ["waffle  maker", "Candle", "Mum"]},
                          {"item": "candle", "giver": "Dave", "present": "candle"}], "people": []})
        self.assertEqual([[a.records.person(i)["name"] for i in g["present"]] for g in a.records.gifts()], [["Mum"], []])

    def test_a_person_named_after_a_present_is_not_added(self):
        a = agent()
        a.file({"gifts": [{"item": "waffle maker", "giver": "Aunt Carol"}],
                "people": [{"name": "Aunt Carol", "circles": ["family"]}, {"name": "Waffle Maker", "circles": []}]})
        self.assertEqual([p["name"] for p in a.records.people()], ["Aunt Carol"])

    def test_a_person_mentioned_again_stays_one_person(self):
        a = agent()
        first = a.records.save_person("Dave", ["work"])
        self.assertEqual(a.records.save_person(" dave ", ["choir", "Work"]), first)
        self.assertEqual(a.records.person(first)["circles"], ["work", "choir"])

    def test_fixture_photo_goes_to_box_when_granted_and_to_disk_when_not(self):
        for granted, place in ((["box"], "box"), ([], "disk")):
            a = agent(granted, {"upload/files/content": "box_upload"})
            gift = a.records.add_gift("moose", a.records.save_person("Carol", ["family"]))
            a.keep_file(gift, "photo", "moose.jpg", b"\xff\xd8photo", "image/jpeg")
            row = a.records.one("select * from files")
            self.assertEqual(row["place"], place)
            if place == "disk":
                self.assertEqual(a.disk.get(row["ref"]), b"\xff\xd8photo")

    def test_fixture_thank_you_note_is_kept_with_the_gift(self):
        a = agent(["gemini"], {":generateContent": "model_thanks"})
        gift = a.records.add_gift("waffle maker", a.records.save_person("Aunt Carol", ["family"]))
        a.thank(gift, "I like breakfast")
        self.assertIn("breakfasts", a.records.latest(gift, "thank-you")["note"])
        self.assertIn(b"I like breakfast", a.sent.calls[-1][2])


class Waking(unittest.TestCase):
    def setUp(self):
        self.a = agent()
        self.held = self.a.waker.automations.held
        self.carol = self.a.records.save_person("Carol", ["family"])
        self.rosa = self.a.records.save_person("Rosa", ["choir"])
        self.far = (now().date() + dt.timedelta(days=40)).isoformat()

    def gift(self, item="moose"):
        return self.a.records.add_gift(item, self.carol)

    def test_one_wake_up_a_week_before_and_none_after_deciding(self):
        for decide in (lambda g: self.a.decide(g, "returned"), lambda g: self.a.decide(g, "kept"), lambda g: self.a.give(g, self.rosa)):
            g = self.gift()
            self.a.set_last_day(g, self.far)
            self.a.set_last_day(g, self.far)
            self.assertEqual([at.date() for at in self.held.values()], [dt.date.fromisoformat(self.far) - dt.timedelta(days=7)])
            decide(g)
            self.assertEqual(self.held, {})

    def test_two_gifts_on_one_day_share_an_automation(self):
        one, two = self.gift(), self.gift("trout")
        for g in (one, two):
            self.a.set_last_day(g, self.far)
        self.assertEqual(len(self.held), 1)
        self.a.decide(one, "kept")
        self.assertEqual(len(self.held), 1)
        self.a.decide(two, "kept")
        self.assertEqual(len(self.held), 0)

    def test_a_plan_replaces_the_reminder_with_the_day_itself(self):
        g = self.gift()
        self.a.set_last_day(g, self.far)
        day = (now().date() + dt.timedelta(days=12)).isoformat()
        self.a.plan(g, self.rosa, day)
        self.assertEqual([at.date().isoformat() for at in self.held.values()], [day])

    def test_more_days_than_a_sprite_holds(self):
        for i in range(15):
            self.a.set_last_day(self.gift(), (now().date() + dt.timedelta(days=20 + i)).isoformat())
        self.assertEqual(len(self.held), config.MAX_AUTOMATIONS)
        self.assertEqual(min(self.held.values()).date(), now().date() + dt.timedelta(days=13))

    def test_what_is_due_is_written_once_and_only_while_undecided(self):
        g, done = self.gift(), self.gift("trout")
        past = stamp(now() - dt.timedelta(minutes=1))
        with self.a.records.write() as db:
            for id in (g, done):
                db.execute("insert into wakes(gift_id,at,why) values(?,?,'due')", (id, past))
        self.a.records.set_gift(done, state="kept")
        self.assertEqual(self.a.waker.run_due(), ["due"])
        self.assertEqual(self.a.waker.run_due(), [])
        self.assertEqual([j["gift_id"] for j in self.a.records.rows("select * from journal")], [g])

    def test_a_last_day_inside_the_week_wakes_the_next_morning(self):
        moment = dt.datetime(2026, 12, 26, 20, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(wake.before(dt.date(2026, 12, 29), moment), dt.datetime(2026, 12, 27, 14, 0, tzinfo=dt.timezone.utc))
        self.assertIsNone(wake.before(dt.date(2026, 12, 26), moment))


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.AGENT = agent()
        seed.plant(app.AGENT)
        cls.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.at = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path, **fields):
        data = urllib.parse.urlencode(fields).encode() if fields else None
        with urllib.request.urlopen(self.at + path, data) as answer:
            return answer.read().decode()

    def test_every_page_answers(self):
        self.assertIn("singing trout", self.get("/"))
        self.assertIn("Grandma Philippa", self.get("/people"))
        self.assertIn("Your question", self.get("/ask"))
        for g in app.AGENT.records.gifts():
            self.assertIn("The way back to the store", self.get(f"/gift/{g['id']}"))
        self.assertIn('"way_back"', self.get("/state.json"))

    def test_text_from_a_stranger_is_escaped(self):
        body = self.get("/gift", item="<script>alert(1)</script>", giver="Zed", circles="chess", store="", said='"><img>')
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;alert(1)", body)

    def test_a_refusal_is_shown_and_nothing_changes(self):
        g = app.AGENT.records.gifts()[0]
        near = app.AGENT.records.person_named("Cousin Ottilie")["id"]
        self.assertIn("both in your family circle", self.get(f"/gift/{g['id']}/give", person=near))
        self.assertEqual(app.AGENT.records.gift(g["id"])["state"], "undecided")

    def test_an_unknown_address_and_a_foreign_form(self):
        with self.assertRaises(urllib.error.HTTPError) as no:
            self.get("/nope")
        self.assertEqual(no.exception.code, 404)
        no.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as no:
            urllib.request.urlopen(urllib.request.Request(self.at + "/reset", b"x=1", {"Origin": "https://elsewhere.example"}))
        self.assertEqual(no.exception.code, 403)
        no.exception.close()


if __name__ == "__main__":
    unittest.main()
