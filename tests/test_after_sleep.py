"""After a sleep: the second try on the gateway's 502, the warm-up beside a request, the calls that wait for it, and the store
kept in the way back."""
import contextlib
import io
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from tests.support import agent
from tests.test_hybrid import CARD, MAIL, row
from tests.test_merged import DENSE, TWO, Merging, filled, said
from gift_exit import app
from gift_exit.gateway import Gateway, GatewayError

# As the page's journal had it on 2026-12-27.
UNRESOLVED = 502, b'{"error":"could not resolve the upstream target"}'


class Line:
    """Stands where HTTP does and gives the answers in turn."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, url, body=None, headers=None, timeout=0):
        if url.endswith("/gateway/list"):
            return 200, b'{"connections":[{"provider":"pinecone","id":"c"}]}'
        self.calls.append((method, url, body, headers))
        return self.answers.pop(0)


class SecondTry(unittest.TestCase):
    def setUp(self):
        waits = mock.patch("gift_exit.gateway.time.sleep")
        self.sleep = waits.start()
        self.addCleanup(waits.stop)

    def call(self, sent, path="rerank?key=hidden"):
        return Gateway(sent).call("pinecone", "POST", path, {"query": "private words"}, headers={"x-pinecone-api-version": "2026-10"})

    def test_that_502_is_sent_again_once_unchanged(self):
        sent = Line(UNRESOLVED, (200, b'{"data":[]}'))
        found, out = said(lambda: self.call(sent))
        self.assertEqual(found, {"data": []})
        self.assertEqual(len(sent.calls), 2)
        self.assertEqual(sent.calls[0], sent.calls[1])
        self.sleep.assert_called_once_with(1.0)
        self.assertEqual(out, "gateway: pinecone POST rerank answered 502 (upstream not resolved), sent again\n")

    def test_a_second_one_raises(self):
        sent = Line(UNRESOLVED, UNRESOLVED)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(GatewayError, "^pinecone answered 502: .*upstream target"):
            self.call(sent)
        self.assertEqual(len(sent.calls), 2)

    def test_the_second_answer_is_handled_like_any_other(self):
        sent = Line(UNRESOLVED, (429, b"{}"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(GatewayError, "answered 429"):
            self.call(sent)
        self.assertEqual(len(sent.calls), 2)

    def test_nothing_else_is_sent_again(self):
        for answer in (502, b'{"error":"bad gateway"}'), (500, UNRESOLVED[1]), (429, b"{}"):
            sent, out = Line(answer), io.StringIO()
            with contextlib.redirect_stderr(out), self.assertRaisesRegex(GatewayError, f"answered {answer[0]}"):
                self.call(sent)
            self.assertEqual((len(sent.calls), out.getvalue()), (1, ""))
        self.sleep.assert_not_called()


class Beside(unittest.TestCase):
    """The service with a gateway whose call waits until the test lets it go."""

    def setUp(self):
        self.clock, self.go, self.called = 1000.0, threading.Event(), []
        self.go.set()
        app.AGENT = agent()
        app.AGENT.gateway.call = self.call
        self.wrong = None
        self.err = io.StringIO()
        self.warm = app.WarmUp()
        for each in (mock.patch.object(app, "WARM_UP", self.warm), mock.patch.object(app.time, "time", lambda: self.clock),
                     contextlib.redirect_stderr(self.err)):
            each.__enter__()
            self.addCleanup(each.__exit__, None, None, None)
        self.addCleanup(self.go.set)
        server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def call(self, *a, **k):
        self.called.append((a, k))
        self.go.wait(10)
        if self.wrong:
            raise self.wrong

    def get(self, path="/health", after=0, **more):
        self.clock += after
        with urllib.request.urlopen(urllib.request.Request(self.base + path, **more), timeout=5) as answer:
            return answer.status

    def journal(self, lines):
        """What was written, once it has this many lines."""
        until = time.monotonic() + 5
        while self.err.getvalue().count("\n") < lines and time.monotonic() < until:
            threading.Event().wait(0.005)
        return self.err.getvalue().splitlines()

    def test_the_first_request_since_the_start(self):
        self.get()
        self.assertEqual(self.journal(1), ["gateway: warm-up at start: ok"])
        version = {"headers": {"x-pinecone-api-version": "2025-10"}}
        self.assertEqual(self.called, [(("pinecone", "GET", "indexes"), version), ((
            "pinecone", "POST", "indexes/gift-exit/records/namespaces/people/search",
            {"query": {"inputs": {"text": "a present"}, "top_k": 1}}), version)])

    def test_after_more_than_60_seconds_and_not_at_59_or_60(self):
        self.get()
        self.journal(1)
        self.get(after=59)
        self.get(after=60)
        self.assertEqual(len(self.called), 2)
        self.get(after=61.9)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 61 s idle: ok"])
        self.assertEqual(len(self.called), 4)  # two calls a warm-up

    def test_every_request_counts(self):
        self.get()
        self.journal(1)
        for path in "/a/style.css", "/health", "/people":
            self.get(path, after=50)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/nothing", after=50)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/note", after=50, data=b"", headers={"Origin": "http://elsewhere.example"})
        self.get(after=50, method="HEAD")
        self.assertEqual(len(self.called), 2)

    def test_a_post_starts_one_too(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/note", data=b"", headers={"Origin": "http://elsewhere.example"})
        self.assertEqual(self.journal(1), ["gateway: warm-up at start: ok"])

    def test_the_answer_does_not_wait_and_one_runs_at_a_time(self):
        self.go.clear()
        self.assertEqual(self.get(), 200)  # answered while the call is still held
        self.assertEqual(self.get(after=100), 200)
        self.assertEqual(self.err.getvalue(), "")
        self.assertTrue(self.warm.running)
        self.go.set()
        self.assertEqual(self.journal(1), ["gateway: warm-up at start: ok"])
        self.assertEqual(len(self.called), 2)
        self.get(after=100)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 100 s idle: ok"])

    def test_a_failure_is_named_and_the_next_pause_starts_another(self):
        self.wrong = GatewayError("pinecone answered 502: private")
        self.get()
        self.assertEqual(self.journal(1), ["gateway: warm-up at start: GatewayError"])
        self.get(after=300)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 300 s idle: GatewayError"])


class Clock:
    """Stands where the gateway's `time` does. Its sleep moves the clock and returns at once."""

    def __init__(self):
        self.at, self.then = 500.0, lambda: None

    def monotonic(self):
        return self.at

    def sleep(self, seconds):
        self.at += seconds
        self.then()


class Waits(unittest.TestCase):
    """A warm-up starts at second 0 and ends at `ends`; the times are those at which HTTP is reached."""

    def setUp(self):
        self.clock, self.sent_at = Clock(), []
        self.line = Line(*[(200, b"{}")] * 9)
        self.gateway = Gateway(self.send)
        each = mock.patch("gift_exit.gateway.time", self.clock)
        each.start()
        self.addCleanup(each.stop)

    def send(self, method, url, *a, **k):
        if not url.endswith("/list"):
            self.sent_at.append(round(self.clock.at - 500, 2))
        return self.line(method, url, *a, **k)

    def warm_up(self, ends):
        self.gateway.warming(mock.Mock(is_alive=lambda: self.clock.at < 500 + ends))

    def call(self, at=0.0, path="indexes/x/documents/list?key=hidden"):
        """When the call went out, and what the journal got."""
        self.clock.at = 500 + at
        _, out = said(lambda: self.gateway.call("pinecone", "POST", path, {"query": "private words"}))
        return self.sent_at.pop(), out

    def test_it_goes_out_when_the_warm_up_has_finished(self):
        self.warm_up(ends=2.4)
        at, out = self.call(0.2)
        self.assertAlmostEqual(at, 2.4, delta=0.051)
        self.assertEqual(out, "gateway: pinecone POST indexes/x/documents/list waited 2.2 s for the warm-up\n")

    def test_it_also_waits_until_a_second_and_a_half_have_passed(self):
        self.warm_up(ends=0.3)
        self.assertEqual(self.call(), (1.5, "gateway: pinecone POST indexes/x/documents/list waited 1.5 s for the warm-up\n"))
        self.assertEqual(self.call(1.0), (1.5, "gateway: pinecone POST indexes/x/documents/list waited 0.5 s for the warm-up\n"))

    def test_the_wait_ends_at_10_seconds(self):
        self.warm_up(ends=100)
        self.assertEqual(self.call(), (10.0, "gateway: pinecone POST indexes/x/documents/list waited 10.0 s for the warm-up\n"))

    def test_at_once_when_none_runs_and_a_second_and_a_half_have_passed(self):
        self.assertEqual(self.call(), (0.0, ""))  # none since the start
        self.warm_up(ends=0.3)
        self.assertEqual(self.call(1.5), (1.5, ""))
        self.assertEqual(self.call(40), (40.0, ""))

    def test_the_service_s_own_warm_up_goes_out_at_once_and_a_question_waits_for_it(self):
        """The service's warm-up on its own thread, held in HTTP until the question's call has slept for three seconds."""
        inside, go, warm = threading.Event(), threading.Event(), app.WarmUp()
        app.AGENT = agent()
        app.AGENT.gateway = self.gateway
        plain = self.gateway.send

        def held(method, url, *a, **k):
            answer = plain(method, url, *a, **k)
            if url.endswith("/indexes"):
                inside.set()
                go.wait(10)
            return answer

        def then():
            if self.clock.at >= 503:
                go.set()
                self.gateway.warm_up[0].join(10)
        self.gateway.send, self.clock.then = held, then
        self.addCleanup(go.set)

        def work():
            warm.arrived()
            self.assertTrue(inside.wait(10))
            self.assertEqual(self.sent_at, [0.0])
            self.gateway.call("pinecone", "POST", "rerank")
        _, out = said(work)
        self.assertEqual(self.sent_at, [0.0, 3.0, 3.0])  # the list, then the warm-up's search and the question
        self.assertEqual(out, "gateway: warm-up at start: ok\ngateway: pinecone POST rerank waited 3.0 s for the warm-up\n")


class WayBack(unittest.TestCase):
    def ask(self, question):
        sent = Merging()
        memory = filled(sent, *TWO, row(CARD, "Macy's", "3"))
        sent.broken = ("documents/list",)
        hits, _ = said(lambda: memory.search("stores", question, 12))
        return [h["store"] for h in hits], sent.asked(DENSE)[-1]["query"].get("filter")

    def test_the_named_store_is_kept(self):
        self.assertEqual(self.ask("will best buy tell them"), (["Best Buy"], {"store": {"$in": ["Best Buy"]}}))

    def test_no_store_named_no_filter(self):
        self.assertEqual(self.ask("who hears of it"), (["Target", "Best Buy", "Macy's"], None))

    def test_a_named_store_without_a_sentence_is_searched_for_once_more_without_the_filter(self):
        for broken in ("documents/list",), ():
            sent = Merging()
            memory = filled(sent, *TWO)
            sent.broken = broken
            if not broken:
                memory.count = mock.Mock(start=lambda: False)
            hits, _ = said(lambda: memory.search("stores", "and at Costco", 12))
            self.assertEqual([h["store"] for h in hits], ["Target", "Best Buy"])
            self.assertEqual([a["query"].get("filter") for a in sent.asked(DENSE)], [{"store": {"$in": ["Costco"]}}, None])

    def test_the_daily_limit_keeps_it_too(self):
        sent = Merging()
        memory = filled(sent, *TWO)
        memory.count = mock.Mock(start=lambda: False)
        hits, _ = said(lambda: memory.search("stores", "does Target write to them", 12))
        self.assertEqual([h["sentence"] for h in hits], [MAIL])
