"""Search by meaning, then Pinecone's hosted reranker, in one request, and the way back without it."""
import json
import unittest

from tests.support import FIXTURES, agent
from tests.test_hybrid import CARD, MAIL, Pinecone, an_agent, row
from gift_exit import page as pages
from gift_exit.gateway import Gateway, NotConnected
from gift_exit.partners import RerankedMemory

SEARCH = "indexes/gift-exit/records/namespaces/stores/search"


class Reranking(Pinecone):
    """Answers a search that asks for a rerank in the shape the connector gave on 2026-12-27
    (tests/fixtures/pinecone_reranked.json), last sentence first, so the two orders can be told apart."""

    refuse = None

    def answer(self, method, path, body):
        asked = json.loads(body) if path == SEARCH else {}
        if "rerank" not in asked:
            return super().answer(method, path, body)
        if self.refuse:
            return self.refuse
        recorded = json.loads((FIXTURES / "pinecone_reranked.json").read_text())
        near = self.dense[:asked["query"]["top_k"]][::-1][:asked["rerank"]["top_n"]]
        recorded["result"]["hits"] = [{"_id": r["_id"], "_score": 0.9 / (n + 1), "fields": {k: v for k, v in r.items() if k != "_id"}}
                                      for n, r in enumerate(near)]
        return 200, recorded

    def searches(self):
        return [json.loads(b) for _, p, b, _ in self.calls if p == SEARCH]


def filled(sent, *rows):
    memory = RerankedMemory(Gateway(sent))
    memory.put("stores", list(rows))
    return memory


TWO = row(MAIL), row(CARD, "Best Buy", "2")


class Served(unittest.TestCase):
    def test_one_request_searches_and_reranks(self):
        sent = Reranking()
        hits = filled(sent, *TWO).search("stores", "does best buy tell the giver", 12)
        asked, = sent.searches()
        self.assertEqual(asked, {
            "query": {"inputs": {"text": "does best buy tell the giver"}, "top_k": 20},
            "rerank": {"model": "bge-reranker-v2-m3", "top_n": 12, "rank_fields": ["chunk_text"], "parameters": {"truncate": "END"}}})
        self.assertEqual([h["sentence"] for h in hits], [CARD, MAIL])
        self.assertFalse(sent.sent("search"))  # the document index is counted, not searched

    def test_the_match_is_what_the_order_is_sorted_by(self):
        scores = [h["score"] for h in filled(Reranking(), *TWO, row(MAIL, "REI", "3")).search("stores", "q", 12)]
        self.assertEqual(scores, [0.9, 0.45, 0.3])

    def test_the_recorded_answer_reads(self):
        recorded = json.loads((FIXTURES / "pinecone_reranked.json").read_text())
        sent = Reranking()
        memory = filled(sent, *TWO)
        sent.answer = lambda method, path, body: (200, recorded) if path == SEARCH else Pinecone.answer(sent, method, path, body)
        self.assertEqual([(h["store"], h["score"]) for h in memory.search("stores", "q", 12)],
                         [("Nintendo", 0.0014), ("REI", 0.0012), ("REI", 0.0004)])

    def test_the_line_says_what_was_used_and_counts(self):
        hits = filled(Reranking(), *TWO, row(CARD, "Best Buy", "3")).search("stores", "q", 12)
        self.assertEqual(hits[0]["among"], {"sentences": 3, "stores": 2, "reranked": True})
        self.assertIn("<p><small>Order from: Pinecone, search by meaning, then Pinecone's hosted reranker, over 3 sentences from "
                      "2 stores' own pages.</small></p>", pages.ask("q", hits))

    def test_the_agent_uses_it_and_still_checks_each_sentence(self):
        sent = Reranking()
        a = an_agent(sent)
        a.memory = RerankedMemory(a.gateway)
        a.memory.put("stores", [row(MAIL), row("Gone from the page since then, this one.", id="2")])
        self.assertEqual([h["sentence"] for h in a.ask_stores("who hears of it")], [MAIL])
        self.assertIn("rerank", sent.searches()[0])

    def test_people_are_not_reranked(self):
        sent = Reranking()
        memory = filled(sent, *TWO)
        sent.answer = lambda *a: (200, {"result": {"hits": []}})
        memory.search("people", "Would enjoy: tea", 8)
        self.assertNotIn("rerank", json.loads(sent.calls[-1][2]))


class WayBack(unittest.TestCase):
    def dense(self, sent):
        hits = filled(sent, *TWO).search("stores", "q", 12)
        self.assertEqual([(h["sentence"], h["score"]) for h in hits], [(MAIL, 0.4), (CARD, 0.4)])
        self.assertNotIn("Order from", pages.ask("q", hits))
        self.assertEqual(["rerank" in s for s in sent.searches()], [True, False])

    def test_the_month_is_used_up(self):
        sent = Reranking()
        sent.refuse = 429, {"error": {"code": "RESOURCE_EXHAUSTED"}, "status": 429}
        self.dense(sent)

    def test_the_reranker_is_down(self):
        sent = Reranking()
        sent.refuse = 503, {}
        self.dense(sent)

    def test_an_answer_without_the_rerank_is_not_called_one(self):
        sent = Reranking()
        sent.refuse = 200, {"usage": {"read_units": 1}, "result": {"hits": []}}
        self.dense(sent)

    def test_without_the_document_index_the_order_stays_and_the_line_goes(self):
        for sent in Reranking(documents=False), Reranking():
            sent.broken = ("documents/list",)
            hits = filled(sent, *TWO).search("stores", "q", 12)
            self.assertEqual([h["sentence"] for h in hits], [CARD, MAIL])
            self.assertNotIn("Order from", pages.ask("q", hits))

    def test_no_connector(self):
        with self.assertRaises(NotConnected):
            RerankedMemory(agent().gateway).search("stores", "anything")
