import base64
import json
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.support import FixtureGateway, agent
from gift_exit import app, seed
from gift_exit.agent import Refused
from gift_exit.gateway import Gateway, GatewayError
from gift_exit.limits import LimitReached, Limits
from gift_exit.partners import Model
from gift_exit.records import Records

FEW = {"note": 100, "photo": 2, "memo": 2, "model": 7}


def few(a, **changed):
    a.limits.limits = {**FEW, **changed}
    return a


def model_calls(sent):
    return sum(":generateContent" in url for _, url, _ in sent.calls)


def together(n, work):
    gate = threading.Barrier(n)

    def one(i):
        gate.wait()
        return work(i)
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


class FiftyAtOnce(unittest.TestCase):
    def test_fifty_notes_sent_together_stay_inside_the_model_limit(self):
        app.AGENT = few(agent(["gemini"], {":generateContent": "model_note"}))
        server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def send(i):
            data = urllib.parse.urlencode({"note": f"Note {i}: a waffle maker and a candle"}).encode()
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/note", data) as answer:
                return answer.read().decode()
        pages = together(50, send)
        server.shutdown()
        server.server_close()
        self.assertEqual(len(pages), 50)
        self.assertEqual(model_calls(app.AGENT.sent), 7)
        self.assertTrue(any("takes 7 calls to the model a day, and today&#x27;s are used up" in p for p in pages))

    def test_fifty_calls_from_two_processes_worth_of_connections(self):
        path = Path(tempfile.mkdtemp()) / "ledger.sqlite3"
        sent = FixtureGateway(["gemini"], {":generateContent": "model_thanks"})
        models = [Model(Gateway(sent), "m", Limits(r, FEW), r) for r in (Records(path), Records(path))]

        def ask(i):
            try:
                return models[i % 2].ask("task", {"n": i})
            except LimitReached:
                return None
        answers = together(50, ask)
        self.assertEqual((sum(a is not None for a in answers), model_calls(sent)), (7, 7))


class Counting(unittest.TestCase):
    def test_notes_photos_and_memos_have_their_own_counts(self):
        a = few(agent(["gemini", "deepgram"], {":generateContent": "model_note", "v1/listen": "deepgram_listen"}), note=1, model=99)
        a.read_note("one")
        with self.assertRaisesRegex(LimitReached, "takes 1 notes a day"):
            a.read_note("two")
        for _ in range(2):
            a.read_note(a.hear(b"RIFF", "audio/wav"), heard=True)
        with self.assertRaisesRegex(LimitReached, "voice memos"):
            a.hear(b"RIFF", "audio/wav")
        for _ in range(2):
            a.keep_file(1, "photo", "x.jpg", b"x", "image/jpeg")
        with self.assertRaisesRegex(LimitReached, "photos"):
            a.keep_file(1, "photo", "x.jpg", b"x", "image/jpeg")

    def test_putting_the_household_back_keeps_the_counts_and_costs_no_second_round(self):
        a = few(agent(["gemini"], {":generateContent": "model_store"}), model=500)
        seed.plant(a)
        first = model_calls(a.sent)
        seed.plant(a)
        self.assertGreater(first, 12)
        self.assertEqual((model_calls(a.sent), a.limits.today()["model"]["used"]), (first, first))

    def test_a_store_is_still_read_when_the_model_is_used_up(self):
        found = few(agent(["gemini"], {":generateContent": "model_store"}), model=0).read_store("Target", "waffle maker")
        self.assertEqual(found["reader"], "word patterns")
        self.assertIn("used up", found["limited"])
        self.assertTrue(found["quiet"])


class Photo(unittest.TestCase):
    def read(self, fixture, **changed):
        a = few(agent(["gemini"], {":generateContent": fixture}), model=99, **changed)
        ids = a.read_photo(b"\xff\xd8owl", "image/jpeg", "owl.jpg", "Aunt Carol", ["family"], "It blinks")
        return a, a.records.gift(ids[0])

    def test_fixture_photo_of_a_gift_becomes_a_gift(self):
        a, gift = self.read("model_photo")
        self.assertEqual((gift["item"], gift["store"], a.records.person(gift["giver_id"])["name"], gift["said"]),
                         ("ceramic owl lamp", "", "Aunt Carol", "It blinks"))
        self.assertEqual(a.records.rows("select gift_id,name from files"), [{"gift_id": gift["id"], "name": "owl.jpg"}])
        method, url, body = next(c for c in a.sent.calls if ":generateContent" in c[1])
        part = json.loads(body)["contents"][0]["parts"][0]["inlineData"]
        self.assertEqual((part["mimeType"], base64.b64decode(part["data"])), ("image/jpeg", b"\xff\xd8owl"))

    def test_fixture_gift_receipt_gives_the_store_and_the_day_it_was_bought(self):
        gift = self.read("model_receipt")[1]
        self.assertEqual((gift["item"], gift["store"], gift["bought"]), ("waffle maker", "Target", "2026-12-12"))

    def test_fixture_photo_with_no_gift_in_it(self):
        with self.assertRaisesRegex(Refused, "No present could be made out"):
            self.read("model_photo_nothing")

    def test_a_photo_is_refused_before_any_call_without_a_giver_a_model_or_a_picture_type(self):
        for a, kind, giver in ((agent(["gemini"]), "image/jpeg", ""), (agent(), "image/jpeg", "Carol"), (agent(["gemini"]), "image/gif", "Carol")):
            with self.assertRaises(Refused):
                a.read_photo(b"x", kind, "x", giver, ["family"])
            self.assertEqual((model_calls(a.sent), a.limits.today()["photo"]["used"]), (0, 0))


class GeminiShape(unittest.TestCase):
    def model(self, fixture):
        sent = FixtureGateway(["gemini"], {":generateContent": fixture})
        return Model(Gateway(sent), "fixture-model"), sent

    def test_fixture_request_and_answer(self):
        model, sent = self.model("model_note")
        self.assertEqual(len(model.ask("the task", {"note": "hello"})["gifts"]), 2)  # the thought part is left out
        method, url, body = sent.calls[-1]
        self.assertTrue(url.endswith("/gateway/gemini/fixture-id/v1beta/models/fixture-model:generateContent"))
        self.assertEqual(json.loads(body), {
            "systemInstruction": {"parts": [{"text": "the task"}]},
            "contents": [{"role": "user", "parts": [{"text": '{"note": "hello"}'}]}],
            "generationConfig": {"responseMimeType": "application/json"}})

    def test_fixture_blocked_and_cut_answers_are_errors(self):
        for fixture, words in (("model_blocked", "SAFETY"), ("model_cut", "MAX_TOKENS")):
            with self.assertRaisesRegex(GatewayError, words):
                self.model(fixture)[0].ask("task", {})

    def test_fixture_openrouter_answer(self):
        sent = FixtureGateway(["openrouter"], {"chat/completions": "openrouter_note"})
        self.assertEqual(len(Model(Gateway(sent), "a/b").ask("task", {})["gifts"]), 2)


if __name__ == "__main__":
    unittest.main()
