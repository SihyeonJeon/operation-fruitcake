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
from gift_exit.agent import Refused, circle, from_copied, known_name
from gift_exit.gateway import Busy, GatewayError
from gift_exit.partners import Model

NOTE = {"gifts": [{"item": "fondue set", "giver": "Carol", "how_known": "aunt", "store": "Target", "present": []},
                  {"item": "scented candle", "giver": "Dave", "how_known": "from work", "store": "", "present": []}]}
ANSWERS = {tasks.READ_NOTE: NOTE, tasks.READ_PHOTO: {"gifts": [{"item": "ceramic owl"}]}, tasks.THANK: {"note": "Thank you for the fondue set, Carol."}}
WAIT = "A model on this Sprite's own processor reads this. It can take up to "


def task_of(body):
    """The task whose text for this model was sent."""
    said = body["messages"][0]["content"]
    return {tasks.READ_NOTE_LOCAL: tasks.READ_NOTE, tasks.READ_PHOTO_LOCAL: tasks.READ_PHOTO, tasks.THANK_LOCAL: tasks.THANK}.get(said, said)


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
            {"role": "system", "content": tasks.READ_PHOTO_LOCAL}, {"role": "user", "content": [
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

    def test_a_note_and_a_photo_have_a_text_of_their_own_here(self):
        for task, picture in ((tasks.READ_NOTE, None), (tasks.READ_PHOTO, ("image/png", b"x")), (tasks.THANK, None)):
            self.agent().model.ask(task, {"note": "hm"}, picture)
        self.assertEqual([b["messages"][0]["content"] for _, b in self.asked], [tasks.READ_NOTE_LOCAL, tasks.READ_PHOTO_LOCAL, tasks.THANK_LOCAL])
        g = agent(["gemini"], {":generateContent": "model_note"})
        g.model.ask(tasks.READ_NOTE, {"note": "hm"})
        self.assertEqual(json.loads(g.sent.calls[-1][2])["systemInstruction"]["parts"][0]["text"], tasks.READ_NOTE)

    def test_the_example_has_the_shape_and_a_known_name_in_full(self):
        note, _, rest = tasks.READ_NOTE_LOCAL.partition("Example. Note: ")[2].partition(" Known: ")
        known, _, answer = rest.partition(" Answer: ")
        known, gifts = json.loads(known), json.loads(answer)["gifts"]
        fields = list(tasks.SHAPES[tasks.READ_NOTE][1]["properties"]["gifts"]["items"]["properties"])
        self.assertEqual([list(g) for g in gifts], [fields] * 2)
        self.assertEqual({g["store"] for g in gifts} - set(rules.STORES), {""})
        self.assertIn(gifts[1]["giver"], known)
        self.assertNotIn(gifts[1]["giver"], note)

    def test_what_is_sent_with_a_note_and_a_photo(self):
        a = self.agent()
        a.records.save_person("Lupe Tansy", ["choir"])
        a.read_note("a note")
        a.read_photo(b"x", "image/jpeg", "p", "blue")
        note, photo = (b["messages"][1]["content"] for _, b in self.asked)
        self.assertEqual((json.loads(note), json.loads(photo[0]["text"])), ({"note": "a note", "known": ["Lupe Tansy"]}, {"note": "blue"}))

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
        self.assertNotIn("antlers", json.dumps(self.asked[-1][1]), "the model on the Sprite gets no remark")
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

    def test_the_circle_comes_from_the_words_of_the_note(self):
        for how_known, name, circles in (
                ("aunt", "Carol", ["family"]), ("", "Aunt Carol", ["family"]), ("from work", "Dave", ["work"]), ("at the office", "Dave", ["work"]),
                ("neighbour", "Wil", ["neighbours"]), ("from choir", "Lupe", ["choir"]), ("", "Dave", [])):
            self.assertEqual(circle(how_known, name), circles, (how_known, name))

    def test_what_was_copied_becomes_gifts_and_new_givers(self):
        found = {"gifts": [
            {"item": "vacuum", "giver": "Barnaby Quill", "how_known": "from work", "store": "Best Buy", "present": ["barnaby  quill", "Uncle Thaddeus"]},
            {"item": "mug", "giver": "Dave", "how_known": "from work", "store": "", "present": []},
            {"item": "owl", "giver": "dave", "how_known": "", "store": "", "present": ["Ann"]}]}
        self.assertEqual(from_copied(found, ["Barnaby Quill", "Uncle Thaddeus"]), {
            "gifts": [{"item": "vacuum", "giver": "Barnaby Quill", "store": "Best Buy", "present": ["Uncle Thaddeus"]},
                      {"item": "mug", "giver": "Dave", "store": "", "present": []}, {"item": "owl", "giver": "dave", "store": "", "present": ["Ann"]}],
            "people": [{"name": "Dave", "circles": ["work"]}]})

    def test_a_short_name_that_fits_one_ledger_name_becomes_it(self):
        ledger = ["Barnaby Quill", "Cousin Ottilie", "Aunt Marigold", "Uncle Thaddeus"]
        for name, full in (("Barnaby", "Barnaby Quill"), ("ottilie", "Cousin Ottilie"), ("Aunt Marigold", "Aunt Marigold"), ("Carol", "Carol"), ("", "")):
            self.assertEqual(known_name(name, ledger), full, name)
        self.assertEqual(known_name("Barnaby", [*ledger, "Barnaby Stone"]), "Barnaby")

    def test_a_recorded_answer_with_a_short_name_finds_the_person_in_the_household(self):
        # What Gemma 4 E2B on the Sprite answered in all runs of 2026-12-30 to a note that began "Barnaby from work gave me a robot vacuum".
        found = {"gifts": [
            {"item": "robot vacuum", "giver": "Barnaby", "how_known": "from work", "store": "Best Buy", "present": []},
            {"item": "fondue set", "giver": "Aunt Marigold", "how_known": "aunt", "store": "Target", "present": ["Uncle Thaddeus"]}]}
        taken = from_copied(found, [p[0] for p in seed.PEOPLE])
        self.assertEqual([(g["giver"], g["present"]) for g in taken["gifts"]], [("Barnaby Quill", []), ("Aunt Marigold", ["Uncle Thaddeus"])])
        self.assertEqual(taken["people"], [])


class Pictures(StandIn):
    def test_a_photo_gives_the_present_only(self):
        self.assertEqual(list(tasks.SHAPES[tasks.READ_PHOTO][1]["properties"]["gifts"]["items"]["properties"]), ["item"])
        self.said = json.dumps({"gifts": [{"item": "scented candle", "store": "Target", "bought": "2026-12-20"}]})
        a = self.agent()
        self.assertEqual(a.draft(a.read_photo(b"x", "image/jpeg", "p"))["items"], [{"item": "scented candle", "store": "", "bought": ""}])

    def test_the_same_present_twice_is_one(self):
        self.said = json.dumps({"gifts": [{"item": "Scented candle"}, {"item": "scented  candle"}]})
        a = self.agent()
        self.assertEqual([i["item"] for i in a.draft(a.read_photo(b"x", "image/jpeg", "p"))["items"]], ["Scented candle"])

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
        self.assertNotIn('name="said"', read(f"/gift/{gift}"))
        runs_here = " Its model, fixture-model, runs on this Sprite's own processor.</p>"
        self.assertTrue(all(runs_here in read(path) for path in ("/", "/people", "/ask")))
        self.a.model.local = ""
        self.assertNotIn(runs_here, read("/"))
        self.assertNotIn(WAIT, read("/") + read(f"/gift/{gift}"))


if __name__ == "__main__":
    unittest.main()
