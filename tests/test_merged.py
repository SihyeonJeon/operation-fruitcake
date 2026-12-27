"""The order the page shows: two searches, their hits put together, then Pinecone's hosted reranker. The limit of a
day, and the line in the journal when the reranker isn't used."""
import contextlib
import datetime as dt
import io
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from tests.support import FIXTURES, agent
from tests.test_hybrid import CARD, MAIL, Pinecone, an_agent, row
from gift_exit import config, partners, rules
from gift_exit import page as pages
from gift_exit.gateway import Gateway, NotConnected
from gift_exit.partners import MergedMemory, RerankedMemory

DENSE = "indexes/gift-exit/records/namespaces/stores/search"
LATE = "Gifts bought in December can be returned within 30 days of purchase."


class Merging(Pinecone):
    """Answers the rerank call in the shape the connector gave on 2026-12-27 (tests/fixtures/pinecone_rerank.json),
    last document first, so its order can be told from the order it was sent. The search by meaning minds a filter."""

    refuse = None

    def answer(self, method, path, body):
        if path == "rerank":
            if self.refuse:
                return self.refuse
            asked = json.loads(body)
            recorded = json.loads((FIXTURES / "pinecone_rerank.json").read_text())
            recorded["data"] = [{"index": i, "document": asked["documents"][i], "score": 0.9 / (n + 1)}
                                for n, i in enumerate(reversed(range(len(asked["documents"]))))][:asked["top_n"]]
            return 200, recorded
        if path == DENSE:
            wanted = json.loads(body)["query"].get("filter", {}).get("store", {}).get("$in")
            everything = self.dense
            self.dense = [r for r in everything if not wanted or r["store"] in wanted]
            try:
                return super().answer(method, path, body)
            finally:
                self.dense = everything
        return super().answer(method, path, body)

    def asked(self, path):
        return [json.loads(b) for _, p, b, _ in self.calls if p == path]


def filled(sent, *rows, **more):
    memory = MergedMemory(Gateway(sent), **more)
    memory.put("stores", list(rows))
    sent.calls.clear()
    return memory


def said(work):
    """What `work` returns and what it wrote to stderr."""
    with contextlib.redirect_stderr(io.StringIO()) as out:
        found = work()
    return found, out.getvalue()


TWO = row(MAIL), row(CARD, "Best Buy", "2")


class Served(unittest.TestCase):
    def test_four_calls_and_what_they_ask(self):
        sent = Merging()
        filled(sent, *TWO).search("stores", "who hears of it", 12)
        self.assertEqual([p.replace("indexes/", "") for _, p, _, _ in sent.calls],
                         ["gift-exit-docs/namespaces/stores/documents/list", "gift-exit/records/namespaces/stores/search",
                          "gift-exit-docs/namespaces/stores/documents/search", "rerank"])
        self.assertEqual(sent.asked(DENSE), [{"query": {"inputs": {"text": "who hears of it"}, "top_k": 20}}])
        fused, = sent.sent("search")
        self.assertEqual((fused["top_k"], fused["fusion"]["type"], [c["type"] for c in fused["score_by"]]), (20, "rrf", ["embed", "text"]))
        self.assertEqual(sent.asked("rerank"), [{
            "model": "bge-reranker-v2-m3", "query": "who hears of it", "top_n": 12, "rank_fields": ["chunk_text"], "parameters": {"truncate": "END"},
            "documents": [{"chunk_text": f"Target gift return. {rules.TOPICS['money']}: {MAIL}"},
                          {"chunk_text": f"Best Buy gift return. {rules.TOPICS['money']}: {CARD}"}]}])
        self.assertEqual(sent.calls[-1][3]["x-pinecone-api-version"], "2026-10")

    def test_the_reranker_reads_what_the_older_index_embeds(self):
        sent = Merging()
        an_agent(sent).remember_store("Target", [rules.Claim("told", "", MAIL, "https://store.example/returns", "2026-12-26T00:00:00Z", "a" * 64)])
        MergedMemory(Gateway(sent)).search("stores", "q", 12)
        self.assertEqual(sent.asked("rerank")[0]["documents"], [{"chunk_text": sent.dense[0]["chunk_text"]}])

    def test_a_named_store_limits_both_searches_and_the_count(self):
        sent = Merging()
        hits = filled(sent, *TWO, row(CARD, "Macy's", "3")).search("stores", "will best buy tell them", 12)
        self.assertEqual(sent.asked(DENSE)[0]["query"]["filter"], {"store": {"$in": ["Best Buy"]}})
        self.assertEqual(sent.sent("search")[0]["filter"], {"store": {"$in": ["Best Buy"]}})
        self.assertEqual([(h["store"], h["among"]["sentences"], h["among"]["stores"]) for h in hits], [("Best Buy", 1, 1)])

    def test_a_store_with_nothing_on_file_is_no_filter(self):
        sent = Merging()
        filled(sent, *TWO).search("stores", "and at Costco", 12)
        self.assertNotIn("filter", sent.asked(DENSE)[0]["query"])
        self.assertNotIn("filter", sent.sent("search")[0])

    def test_hits_by_meaning_come_first_then_the_hybrid_ones_that_are_missing(self):
        sent = Merging()
        memory = filled(sent, *TWO)
        sent.docs = {i: {**row(s, store), "_id": i} for i, s, store in (("a", LATE, "Target"), ("b", MAIL, "Target"), ("c", MAIL, "Best Buy"))}
        with mock.patch.object(memory, "on_file", return_value={"Target": 2, "Best Buy": 1}):
            hits = memory.search("stores", "q", 12)
        sent_on = [d["chunk_text"] for d in sent.asked("rerank")[0]["documents"]]
        self.assertEqual([(t.split(" gift")[0], t.split(": ", 1)[1]) for t in sent_on],
                         [("Target", MAIL), ("Best Buy", CARD), ("Target", LATE), ("Best Buy", MAIL)])
        self.assertEqual([(h["store"], h["sentence"], h["score"]) for h in hits],
                         [("Best Buy", MAIL, 0.9), ("Target", LATE, 0.45), ("Best Buy", CARD, 0.3), ("Target", MAIL, 0.225)])

    def test_the_line_and_no_number_beside_the_store(self):
        shown = pages.ask("q", filled(Merging(), *TWO, row(LATE, "Best Buy", "3")).search("stores", "q", 12))
        self.assertIn("</ol><p><small>Order from: Pinecone, hybrid search and search by meaning, then Pinecone's hosted reranker, "
                      "over 3 sentences from 2 stores' own pages.</small></p>", shown)
        self.assertIn("<li><p>Best Buy</p>", shown)
        self.assertNotIn("(match", shown)

    def test_the_agent_uses_it_and_still_checks_each_sentence(self):
        sent = Merging()
        a = an_agent(sent)
        self.assertEqual(a.memory.count.file, config.DATA / "reranked.json")
        a.memory.put("stores", [row(MAIL), row("Gone from the page since then, this one.", id="2")])
        self.assertEqual([h["sentence"] for h in a.ask_stores("who hears of it")], [MAIL])
        self.assertEqual(len(sent.asked("rerank")), 1)

    def test_people_are_searched_by_meaning_only(self):
        sent = Merging()
        memory = filled(sent, *TWO)
        sent.answer = lambda *a: (200, {"result": {"hits": []}})
        memory.search("people", "Would enjoy: tea", 8)
        self.assertEqual([p for _, p, _, _ in sent.calls], ["indexes/gift-exit/records/namespaces/people/search"])


class WayBack(unittest.TestCase):
    def dense(self, sent, line, question="who hears of it"):
        hits, out = said(lambda: filled(sent, *TWO).search("stores", question, 12))
        self.assertEqual([(h["sentence"], h["score"]) for h in hits], [(MAIL, 0.4), (CARD, 0.4)])
        self.assertNotIn("Order from", pages.ask("q", hits))
        self.assertNotIn("filter", sent.asked(DENSE)[-1]["query"])
        self.assertRegex(out, f"^ask: reranker not used: {line}\n$")

    def test_each_service_that_can_fail(self):
        for piece in "documents/list", "documents/search", "rerank":
            sent = Merging()
            sent.broken = (piece,)
            self.dense(sent, 'GatewayError: pinecone answered 500: {"error":"down"}')

    def test_the_month_is_used_up(self):
        sent = Merging()
        sent.refuse = 429, {"error": {"code": "RESOURCE_EXHAUSTED"}, "status": 429}
        self.dense(sent, "GatewayError: pinecone answered 429: .*RESOURCE_EXHAUSTED.*")

    def test_an_answer_of_another_shape(self):
        sent = Merging()
        sent.refuse = 200, {"usage": {}}
        self.dense(sent, "KeyError: 'data'")

    def test_the_line_is_one_line_cut_at_200_and_leaves_the_question_out(self):
        sent = Merging()
        sent.refuse = 400, {"error": "cannot read who told\nthem about it " + "x" * 400}
        memory = filled(sent, *TWO)
        _, out = said(lambda: memory.search("stores", "who told", 12))
        self.assertEqual(out.count("\n"), 1)
        self.assertNotIn("who told", out)
        self.assertEqual(len(out.strip().removeprefix("ask: reranker not used: GatewayError: ")), 200)

    def test_a_question_that_works_writes_nothing(self):
        self.assertEqual(said(lambda: filled(Merging(), *TWO).search("stores", "q", 12))[1], "")

    def test_no_connector(self):
        with self.assertRaises(NotConnected):
            MergedMemory(agent().gateway).search("stores", "anything")


class ADay(unittest.TestCase):
    def setUp(self):
        self.file = Path(tempfile.mkdtemp(prefix="gift-exit-test-")) / "reranked.json"
        self.sent = Merging()
        self.memory = filled(self.sent, *TWO, count=self.file)

    def ask(self, times=1):
        """How many of `times` questions were reranked, and what the journal got."""
        found, out = said(lambda: [self.memory.search("stores", "q", 12) for _ in range(times)])
        return sum("among" in hits[0] for hits in found), out

    def test_the_40th_is_reranked_and_the_41st_is_not(self):
        self.assertEqual(RerankedMemory.A_DAY, 40)
        self.assertEqual(self.ask(39), (39, ""))
        self.assertEqual(self.ask(), (1, ""))
        self.assertEqual(self.ask(), (0, "ask: reranker not used: daily limit of 40 reached\n"))
        self.assertEqual(len(self.sent.asked("rerank")), 40)

    def test_a_new_day_starts_at_zero_and_a_restart_does_not(self):
        late = dt.datetime(2026, 12, 28, 23, 59, 59, tzinfo=dt.timezone.utc)
        with mock.patch.object(partners, "now", return_value=late):
            self.assertEqual(self.ask(40)[0], 40)
            self.memory = MergedMemory(Gateway(self.sent), count=self.file)
            self.assertEqual(self.ask()[0], 0)
        with mock.patch.object(partners, "now", return_value=late + dt.timedelta(seconds=1)):
            self.assertEqual(self.memory.count.used(), 0)
            self.assertEqual(self.ask()[0], 1)
            self.assertEqual(json.loads(self.file.read_text()), {"day": "2026-12-29", "used": 1})

    def test_one_that_falls_back_for_another_reason_is_not_counted(self):
        self.sent.refuse = 503, {}
        self.assertEqual(self.ask(3)[0], 0)
        self.assertEqual((self.memory.count.used(), self.memory.count.running), (0, 0))
        self.sent.refuse = None
        self.assertEqual((self.ask()[0], self.memory.count.used()), (1, 1))

    def test_fifty_at_once_stay_inside_it(self):
        gate = threading.Barrier(50)

        def one(_):
            gate.wait()
            return "among" in self.memory.search("stores", "q", 12)[0]
        with contextlib.redirect_stderr(io.StringIO()), ThreadPoolExecutor(50) as pool:
            self.assertLessEqual(sum(pool.map(one, range(50))), 40)
        self.assertLessEqual(len(self.sent.asked("rerank")), 40)
        self.assertEqual(self.memory.count.used(), len(self.sent.asked("rerank")))

    def test_called_without_a_count_nothing_is_written(self):
        filled(self.sent, *TWO).search("stores", "q", 12)
        self.assertFalse(self.file.exists())
