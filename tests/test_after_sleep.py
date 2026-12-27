"""After a sleep: the second try on the gateway's 502, the warm-up beside a request, and the store kept in the way back."""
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
        self.assertEqual(self.called, [(("pinecone", "GET", "indexes"), {"headers": {"x-pinecone-api-version": "2025-10"}})])

    def test_after_more_than_60_seconds_and_not_at_59_or_60(self):
        self.get()
        self.journal(1)
        self.get(after=59)
        self.get(after=60)
        self.assertEqual(len(self.called), 1)
        self.get(after=61.9)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 61 s idle: ok"])
        self.assertEqual(len(self.called), 2)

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
        self.assertEqual(len(self.called), 1)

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
        self.assertEqual(len(self.called), 1)
        self.get(after=100)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 100 s idle: ok"])

    def test_a_failure_is_named_and_the_next_pause_starts_another(self):
        self.wrong = GatewayError("pinecone answered 502: private")
        self.get()
        self.assertEqual(self.journal(1), ["gateway: warm-up at start: GatewayError"])
        self.get(after=300)
        self.assertEqual(self.journal(2)[1:], ["gateway: warm-up after 300 s idle: GatewayError"])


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

    def test_the_daily_limit_keeps_it_too(self):
        sent = Merging()
        memory = filled(sent, *TWO)
        memory.count = mock.Mock(start=lambda: False)
        hits, _ = said(lambda: memory.search("stores", "does Target write to them", 12))
        self.assertEqual([h["sentence"] for h in hits], [MAIL])
