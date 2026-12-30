"""The model that runs on the Sprite. A small server in this process stands in for llama.cpp's; its answers are written by hand."""
import base64
import html
import json
import threading
import unittest
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.support import STORE_PAGE, agent
from gift_exit import app, config, rules, seed, tasks, view
from gift_exit.agent import Refused
from gift_exit.gateway import Busy, GatewayError
from gift_exit.partners import Model

NOTE = {"gifts": [{"item": "fondue set", "giver": "Carol", "store": "Target"}, {"item": "scented candle", "giver": "Dave"}],
        "people": [{"name": "Carol", "circles": ["family"]}, {"name": "Dave", "circles": ["work"]}]}
ANSWERS = {tasks.READ_NOTE: NOTE, tasks.READ_PHOTO: {"gifts": [{"item": "ceramic owl"}]}, tasks.THANK: {"note": "Thank you for the fondue set, Carol."}}
WAIT = "A model on this Sprite's own processor reads this. It can take up to "


def task_of(body):
    """The task without the lines that follow it for this model."""
    return body["messages"][0]["content"].removesuffix(f"\n\n{tasks.READ_NOTE_HERE}\n\n{tasks.READ_NOTE_EXAMPLE}")


class StandIn(unittest.TestCase):
    def setUp(self):
        self.asked, self.status, self.said, self.gate = [], 200, None, None
        self.arrived = threading.Event()
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.asked.append((self.path, body))
                test.arrived.set()
                if test.gate:
                    test.gate.wait(20)
                said = json.dumps(ANSWERS[task_of(body)]) if test.said is None else test.said
                out = json.dumps({"choices": [{"message": {"role": "assistant", "content": said}}]}).encode()
                self.send_response(test.status)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.at = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), Handler))

    def serve(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def agent(self, granted=(), **more):
        a = agent(list(granted), **more)
        a.model.local = self.at
        return a

    def tasks_asked(self):
        return [task_of(body) for _, body in self.asked]


class Route(StandIn):
    def test_a_granted_connector_comes_first(self):
        for granted, route in ((["gemini", "openrouter"], "gemini"), (["openrouter"], "openrouter"), ([], "local"), (["pinecone"], "local")):
            self.assertEqual(self.agent(granted).model.route(), route)

    def test_it_needs_an_address_and_a_name(self):
        self.assertIsNone(agent().model.route())
        self.assertFalse(Model(agent().gateway, "", local=self.at).ready())
        self.assertTrue(Model(agent().gateway, "a", local=self.at).ready())

    def test_the_call(self):
        a = self.agent()
        self.assertEqual(a.model.ask(tasks.READ_PHOTO, {"note": "hm"}, ("image/png", b"\x89PNG")), ANSWERS[tasks.READ_PHOTO])
        (path, body), = self.asked
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body, {"model": "fixture-model", "temperature": 0, "response_format": {"type": "json_schema", "json_schema": {
            "name": "read_photo", "strict": True, "schema": tasks.SHAPES[tasks.READ_PHOTO][1]}}, "messages": [
            {"role": "system", "content": tasks.READ_PHOTO}, {"role": "user", "content": [
                {"type": "text", "text": '{"note": "hm"}'},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"\x89PNG").decode()}}]}]})
        self.assertFalse([c for c in a.sent.calls if not c[1].endswith("/gateway/list")], "nothing goes through the gateway")

    def test_every_task_it_takes_has_a_shape_with_all_fields_required(self):
        self.assertEqual(set(tasks.SHAPES), set(Model.LOCAL_TASKS))

        def check(shape):
            if shape["type"] == "object":
                self.assertEqual(shape["required"], list(shape["properties"]))
                for field in shape["properties"].values():
                    check(field)
            elif shape["type"] == "array":
                check(shape["items"])
        for _, shape in tasks.SHAPES.values():
            check(shape)
        store = tasks.SHAPES[tasks.READ_NOTE][1]["properties"]["gifts"]["items"]["properties"]["store"]
        self.assertEqual(store["enum"], [*rules.STORES, ""])

    def test_a_note_comes_with_one_example_here_only(self):
        self.agent().model.ask(tasks.READ_NOTE, {"note": "hm"})
        self.agent().model.ask(tasks.THANK, {})
        self.assertEqual([tasks.READ_NOTE_EXAMPLE in b["messages"][0]["content"] for _, b in self.asked], [True, False])
        example = json.loads(tasks.READ_NOTE_EXAMPLE.partition("Answer: ")[2])
        self.assertEqual({g["store"] for g in example["gifts"]} - set(rules.STORES), {""})
        g = agent(["gemini"], {":generateContent": "model_note"})
        g.model.ask(tasks.READ_NOTE, {"note": "hm"})
        self.assertNotIn(b"my boss Ravi", g.sent.calls[-1][2])
        self.assertNotIn(b"holds only the people the note names", g.sent.calls[-1][2])

    def test_the_example_leaves_out_known_people_the_note_does_not_name(self):
        known, _, answer = tasks.READ_NOTE_EXAMPLE.partition("Known: ")[2].partition(" Answer: ")
        known, answer = {p["name"] for p in json.loads(known)}, json.loads(answer)
        self.assertEqual(len(known), 3)
        self.assertEqual([p["name"] for p in answer["people"] if p["name"] in known], ["Ravi Menon"])
        self.assertNotIn("Ravi Menon", tasks.READ_NOTE_EXAMPLE.partition("Known: ")[0])
        self.assertIn("Ravi Menon", [g["giver"] for g in answer["gifts"]])

    def test_the_answers_file_and_the_day_limit(self):
        a = self.agent()
        a.limits.limits = {**a.limits.limits, "model": 1}
        for _ in range(2):
            a.model.ask(tasks.THANK, {})
        self.assertEqual((len(self.asked), a.limits.today()["model"]["used"]), (1, 1))
        with self.assertRaisesRegex(GatewayError, "used up"):
            a.model.ask(tasks.THANK, {"other": 1})


class ThreeTasks(StandIn):
    def test_which_it_takes(self):
        every = (tasks.READ_NOTE, tasks.READ_PHOTO, tasks.THANK, tasks.READ_STORE, tasks.PROPOSE)
        self.assertEqual([self.agent().model.takes(t) for t in every], [True, True, True, False, False])
        self.assertEqual([self.agent(["gemini"]).model.takes(t) for t in every], [True] * 5)
        self.assertEqual([agent().model.takes(t) for t in every], [False] * 5)

    def test_the_store_and_the_people_are_worked_out_as_without_a_model(self):
        found = []
        for a in (self.agent(), agent()):
            seed.plant(a)
            state = view.state(a, full=True)
            found.append([(g["way_back"]["reader"], g["way_back"]["claims"], g["way_on"]["how"], g["way_on"]["people"]) for g in state["gifts"]])
        # Every store has the same bytes here, so the time and the address of a page depend on which one was fetched last.
        self.assertEqual(*[[(r, [{**c, "fetched": "", "url": ""} for c in claims], how, who) for r, claims, how, who in f] for f in found])

    def test_a_reset_asks_the_model_nothing(self):
        a = self.agent()
        seed.plant(a)
        a.work_out(1)
        self.assertEqual((self.asked, a.limits.today()["model"]["used"]), ([], 0))
        a.thank(1, "It has antlers.")
        self.assertEqual(self.tasks_asked(), [tasks.THANK])
        g = agent(["gemini"], {":generateContent": "model_thanks"})
        g.work_out(g.records.add_gift("moose", g.records.save_person("Aunt Marigold", ["family"])))
        self.assertTrue(g.records.latest(1, "thank-you"), "a connected model drafts unasked, as before")

    def test_a_note_opens_two_cases(self):
        a = self.agent()
        a.read_note("My aunt Carol sent a fondue set from Target, and Dave from work gave me a scented candle.")
        self.assertEqual([(g["item"], g["store"]) for g in a.records.gifts()], [("fondue set", "Target"), ("scented candle", "")])

    def test_a_known_person_the_answer_leaves_out_keeps_their_record(self):
        a = self.agent()
        a.records.save_person("Carol", ["family"], "tea", [{"name": "birthday", "date": "2027-02-11"}])
        a.records.save_person("Lupe Tansy", ["choir"], "candles", [{"name": "birthday", "date": "2027-01-30"}])
        before = a.records.people()
        a.read_note("My aunt Carol sent a fondue set from Target, and Dave from work gave me a scented candle.")
        self.assertEqual(a.records.people()[:2], before)
        self.assertEqual([p["name"] for p in a.records.people()], ["Carol", "Lupe Tansy", "Dave"])

    def test_an_unknown_circle_is_none(self):
        shape = tasks.SHAPES[tasks.READ_NOTE][1]["properties"]["people"]["items"]["properties"]["circles"]
        self.assertEqual(shape["minItems"], 1)
        self.said = json.dumps({"gifts": [{"item": "mug", "giver": "Ann"}, {"item": "owl", "giver": "Bo"}],
                                "people": [{"name": "Ann", "circles": ["Unknown"]}, {"name": "Bo", "circles": ["unknown", "choir"]}]})
        a = self.agent()
        a.read_note("Ann gave me a mug and Bo from choir an owl.")
        self.assertEqual([(p["name"], p["circles"]) for p in a.records.people()], [("Ann", []), ("Bo", ["choir"])])


class Pictures(StandIn):
    def test_a_photo_gives_the_present_only(self):
        self.assertEqual(list(tasks.SHAPES[tasks.READ_PHOTO][1]["properties"]["gifts"]["items"]["properties"]), ["item"])
        self.said = json.dumps({"gifts": [{"item": "scented candle", "store": "Target", "bought": "2026-12-20"}]})
        a = self.agent()
        self.assertEqual(a.draft(a.read_photo(b"x", "image/jpeg", "p"))["items"], [{"item": "scented candle", "store": "", "bought": ""}])

    def test_only_jpeg_and_png(self):
        a = self.agent()
        for kind in ("image/webp", "image/heic", "image/heif", "image/gif"):
            with self.assertRaises(Refused) as no:
                a.read_photo(b"x", kind, "p")
            if kind != "image/gif":
                self.assertEqual(str(no.exception), "This photo format can't be read here. Send a JPEG or PNG.")
        self.assertEqual((self.asked, a.limits.today()["photo"]["used"]), ([], 0))
        for kind in ("image/jpeg", "image/png"):
            self.assertEqual(a.draft(a.read_photo(kind.encode(), kind, "p"))["items"][0]["item"], "ceramic owl")


class BadAnswers(StandIn):
    def test_an_answer_that_is_no_object_leaves_the_ledger_alone(self):
        a = self.agent()
        for said in ("Two gifts!", "[1]", '{"gifts": ', ""):
            self.said = said
            with self.assertRaises(GatewayError):
                a.read_note("a note")
        self.assertEqual((a.records.gifts(), a.records.people(), a.records.rows("select * from answers")), ([], [], []))

    def test_a_server_that_fails_or_is_away(self):
        a = self.agent()
        self.status = 503
        with self.assertRaisesRegex(GatewayError, "answered 503"):
            a.model.ask(tasks.THANK, {})
        a.model.local = "http://127.0.0.1:1"
        with self.assertRaisesRegex(GatewayError, "did not answer"):
            a.model.ask(tasks.THANK, {})
        self.assertTrue(a.model.lock.acquire(blocking=False), "a failed call gives its turn back")


class OneAtATime(StandIn):
    def setUp(self):
        super().setUp()
        self.a = app.AGENT = self.agent(body=STORE_PAGE)
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)
        look = config.LOOK
        config.LOOK = "a"
        self.addCleanup(setattr, config, "LOOK", look)
        self.site = self.serve(app.Server(("127.0.0.1", 0), app.Handler))

    def post(self, path, **fields):
        with urllib.request.urlopen(self.site + path, urllib.parse.urlencode(fields).encode()) as answer:
            return html.unescape(answer.read().decode())

    def test_a_second_call_is_refused_at_once(self):
        first = threading.Thread(target=self.a.model.ask, args=(tasks.THANK, {}))
        first.start()
        self.arrived.wait(5)
        with self.assertRaises(Busy) as no:
            self.a.model.ask(tasks.THANK, {"other": 1})
        self.assertEqual(str(no.exception), "The model is reading something else. Try again in a minute.")
        self.assertEqual(self.a.limits.today()["model"]["used"], 1)
        self.gate.set()
        first.join(5)
        self.a.model.ask(tasks.THANK, {"other": 1})
        self.assertEqual(len(self.asked), 2)

    def test_the_page_says_so_while_a_note_is_read(self):
        gift = self.a.records.add_gift("moose", self.a.records.save_person("Aunt Marigold", ["family"]))
        shown = []
        first = threading.Thread(target=lambda: shown.append(self.post("/note", note="a note")))
        first.start()
        self.arrived.wait(5)
        for path, fields in (("/note", {"note": "another"}), (f"/gift/{gift}/thanks", {"said": "It is brown."})):
            self.assertIn('<p role="status" class="refusal">' + Busy.TEXT, self.post(path, **fields))
        self.gate.set()
        first.join(10)
        self.assertIn("2 cases opened.", shown[0])
        self.assertEqual(self.tasks_asked().count(tasks.READ_NOTE), 1)

    def test_the_forms_say_how_long_it_takes(self):
        gift = self.a.records.add_gift("moose", self.a.records.save_person("Aunt Marigold", ["family"]))
        read = lambda path: html.unescape(urllib.request.urlopen(self.site + path).read().decode())
        self.assertEqual((read("/").count(WAIT), read(f"/gift/{gift}").count(WAIT)), (2, 1))
        runs_here = " Its model, fixture-model, runs on this Sprite's own processor.</p>"
        self.assertTrue(all(runs_here in read(path) for path in ("/", "/people", "/ask")))
        self.a.model.local = ""
        self.assertNotIn(runs_here, read("/"))
        self.assertNotIn(WAIT, read("/") + read(f"/gift/{gift}"))


if __name__ == "__main__":
    unittest.main()
