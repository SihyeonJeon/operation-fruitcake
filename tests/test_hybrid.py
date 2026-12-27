"""The search over store sentences: the document index, what it is asked, and the way back to the search by meaning."""
import json
import unittest

from tests.support import FIXTURES, STORE_PAGE, agent, page
from gift_exit import app, fill, rules
from gift_exit import page as pages
from gift_exit.agent import Agent
from gift_exit.gateway import Gateway, NotConnected
from gift_exit.pages import Library
from gift_exit.partners import HybridMemory, Memory
from gift_exit.records import Records

MAIL = "For gifts returned by mail, we will credit the gift purchaser and notify them via email."
CARD = "With a gift receipt, we refund the recipient on a Sample Store gift card."
URL = "https://store.example/returns"


class Pinecone:
    """Stands where HTTP does. Answers have the shape the connector gave on 2026-12-27; the fused one is a
    recording (tests/fixtures/pinecone_fused.json) with other sentences put in."""

    def __init__(self, documents=True, dense=(), page_size=100):
        self.docs = {} if documents else None
        self.dense, self.page_size = list(dense), page_size
        self.calls, self.broken = [], ()

    def __call__(self, method, url, body=None, headers=None, timeout=0):
        if url.endswith("/gateway/list"):
            return 200, b'{"connections":[{"provider":"pinecone","id":"c"}]}'
        path = url.split("/pinecone/c/")[1]
        self.calls.append((method, path, body, headers))
        if any(piece in path for piece in self.broken):
            return 500, b'{"error":"down"}'
        code, answer = self.answer(method, path, body)
        return code, json.dumps(answer).encode()

    def answer(self, method, path, body):
        if path == "indexes" and method == "GET":
            return 200, {"indexes": [{"name": "gift-exit"}]}
        if path == "indexes":
            self.docs = {}
            return 201, {"status": {"ready": False}}
        if path == "indexes/gift-exit/records/namespaces/people/upsert":
            return 201, {}
        if path.startswith("indexes/gift-exit/records/namespaces/stores"):
            if path.endswith("/upsert"):
                self.dense += [json.loads(line) for line in body.splitlines()]
                return 201, {}
            hits = [{"_id": r["_id"], "_score": 0.4, "fields": {k: v for k, v in r.items() if k != "_id"}} for r in self.dense]
            return 200, {"result": {"hits": hits[:json.loads(body)["query"]["top_k"]]}}
        if self.docs is None:
            return 404, {"error": "could not resolve the upstream resource"}
        if path == "indexes/gift-exit-docs":
            return 200, {"status": {"ready": True}}
        call, body = path.rpartition("/")[2], json.loads(body)
        if call == "upsert":
            self.docs.update({d["_id"]: d for d in body["documents"]})
            return 202, {"upserted_count": len(body["documents"]), "usage": {"embed_total_tokens": 51}}
        if call == "list":
            ids = sorted(self.docs)
            start = int(body.get("pagination_token", 0))
            answer = {"documents": [{"_id": i} for i in ids[start:start + self.page_size]], "usage": {"read_units": 1}}
            if start + self.page_size < len(ids):
                answer["pagination"] = {"next": str(start + self.page_size)}
            return 200, answer
        recorded = json.loads((FIXTURES / "pinecone_fused.json").read_text())
        wanted = body.get("filter", {}).get("store", {}).get("$in")
        found = [d for d in self.docs.values() if not wanted or d["store"] in wanted][:body["top_k"]]
        recorded["matches"] = [{**recorded["matches"][min(n, 2)], **d} for n, d in enumerate(found)]
        return 200, recorded

    def sent(self, call):
        return [json.loads(b) for _, p, b, _ in self.calls if p.endswith(f"documents/{call}")]


def row(sentence, store="Target", id="1"):
    return {"_id": id, "chunk_text": "with context", "store": store, "topic": "money", "sentence": sentence, "url": URL,
            "fetched": "2026-12-26T00:00:00Z", "sha256": "a" * 64}


def an_agent(sent, body=STORE_PAGE):
    records = Records(":memory:")
    made = Agent(records, Gateway(sent), Library(records, lambda url: (200, body, "")))
    made.library.get("Target", URL)
    return made


class Documents(unittest.TestCase):
    def test_a_sentence_goes_to_both_indexes_and_the_document_has_the_named_fields(self):
        sent = Pinecone()
        HybridMemory(Gateway(sent)).put("stores", [row(MAIL)])
        self.assertEqual([r["sentence"] for r in sent.dense], [MAIL])
        self.assertEqual(sent.docs, {"target-1": {"_id": "target-1", "sentence": MAIL, "store": "Target", "topic": "money", "url": URL,
                                                 "fetched": "2026-12-26T00:00:00Z", "sha256": "a" * 64}})
        self.assertTrue(all(h["x-pinecone-api-version"] == "2026-10" for _, p, _, h in sent.calls if "documents/" in p))

    def test_people_stay_where_they_were(self):
        sent = Pinecone()
        HybridMemory(Gateway(sent)).put("people", [{"_id": "person-1", "chunk_text": "tea", "person": "1"}])
        self.assertEqual([p for _, p, _, _ in sent.calls], ["indexes", "indexes/gift-exit/records/namespaces/people/upsert"])

    def test_one_question_is_one_fused_search_with_the_words_in_both_rankings(self):
        sent = Pinecone()
        memory = HybridMemory(Gateway(sent))
        memory.put("stores", [row(MAIL), row(CARD, "Best Buy", "2"), row(CARD, "Best Buy", "3")])
        hits = memory.search("stores", "who hears of it", 3)
        asked, = sent.sent("search")
        self.assertEqual([(c["type"], c["fields"], c["query"]) for c in asked["score_by"]],
                         [("embed", ["sentence"], "who hears of it"), ("text", ["sentence"], "who hears of it")])
        self.assertEqual(asked["fusion"]["type"], "rrf")
        self.assertNotIn("filter", asked)
        self.assertEqual(hits[0]["among"], {"sentences": 3, "stores": 2})
        self.assertEqual(hits[0]["score"], 0.3554)  # the closeness in meaning from the recording, not the fused 0.0328
        self.assertFalse([p for _, p, _, _ in sent.calls if p.endswith("records/namespaces/stores/search")])

    def test_a_store_named_in_the_question_is_a_filter(self):
        sent = Pinecone()
        memory = HybridMemory(Gateway(sent))
        memory.put("stores", [row(MAIL), row(CARD, "Best Buy", "2"), row(CARD, "Macy's", "3")])
        hits = memory.search("stores", "will best buy tell them", 3)
        self.assertEqual(sent.sent("search")[0]["filter"], {"store": {"$in": ["Best Buy"]}})
        self.assertEqual([(h["store"], h["among"]) for h in hits], [("Best Buy", {"sentences": 1, "stores": 1})])
        memory.search("stores", "and at Costco", 3)  # it has no sentence on file
        self.assertNotIn("filter", sent.sent("search")[1])

    def test_more_than_one_page_of_ids_is_counted(self):
        sent = Pinecone(page_size=2)
        memory = HybridMemory(Gateway(sent))
        memory.put("stores", [row(MAIL, "Target", str(n)) for n in range(5)])
        self.assertEqual(memory.on_file(), {"Target": 5})
        self.assertEqual(len(sent.sent("list")), 3)

    def test_store_names_as_people_write_them(self):
        for text, stores in {"at Macy\u2019s": ["Macy's"], "macys thing": ["Macy's"], "H and M": ["H&M"], "h&m?": ["H&M"], "HOME DEPOT": ["Home Depot"],
                             "an Apple watch from Best Buy": ["Apple", "Best Buy"], "retargeted": [], "shopping": []}.items():
            self.assertEqual(rules.stores_in(text, rules.STORES), stores, text)


class WayBack(unittest.TestCase):
    """The search by meaning answers when the document index can't."""

    def ask(self, sent):
        return HybridMemory(Gateway(sent)).search("stores", "who hears of it", 3)

    def test_no_document_index(self):
        sent = Pinecone(documents=False, dense=[row(MAIL)])
        hits = self.ask(sent)
        self.assertEqual([(h["sentence"], h["score"]) for h in hits], [(MAIL, 0.4)])
        self.assertNotIn("among", hits[0])
        HybridMemory(Gateway(sent)).put("stores", [row(CARD, id="2")])  # still kept, and no index is made
        self.assertEqual(len(sent.dense), 2)
        self.assertFalse([c for c in sent.calls if c[:2] == ("POST", "indexes")])

    def test_an_empty_one(self):
        self.assertEqual([h["sentence"] for h in self.ask(Pinecone(dense=[row(MAIL)]))], [MAIL])

    def test_one_that_does_not_answer(self):
        sent = Pinecone(dense=[row(MAIL)])
        sent.docs["target-1"] = row(MAIL)
        sent.broken = ("documents/search",)
        self.assertEqual([h["score"] for h in self.ask(sent)], [0.4])

    def test_a_failed_write_is_sent_again(self):
        sent = Pinecone()
        a = an_agent(sent)
        sent.broken = ("documents/upsert",)
        claims = [rules.Claim("told", "", MAIL, URL, "2026-12-26T00:00:00Z", "a" * 64)]
        self.assertIn("500", a.remember_store("Target", claims))
        sent.broken = ()
        self.assertEqual(a.remember_store("Target", claims), "")
        self.assertEqual(len(sent.docs), 1)

    def test_no_connector(self):
        with self.assertRaises(NotConnected):
            HybridMemory(agent().gateway).search("stores", "anything")


class Answers(unittest.TestCase):
    def test_only_sentences_still_on_the_saved_page_and_three_of_them(self):
        sent = Pinecone()
        a = an_agent(sent)
        gone = [row(f"Gifts can be returned within {n} days of never.", id=f"x{n}") for n in range(4)]
        rows = gone + [row(MAIL, id="1"), row(CARD, id="2"), row("We will not refund the giver\u2019s card for a gift returned in store.", id="3"),
                       row("Gifts bought in December can be returned within 30 days of purchase.", id="4")]
        a.memory.put("stores", rows)
        hits = a.ask_stores("who hears of it")
        self.assertEqual([h["sentence"] for h in hits], [r["sentence"] for r in rows[4:7]])
        self.assertEqual(hits[0]["sha256"], page().sha256)

    def test_the_line_under_the_results(self):
        hit = {"store": "Target", "score": 0.41, "sentence": MAIL, "url": URL, "fetched": "2026-12-26T00:00:00Z", "sha256": "a" * 64}
        line = "<p><small>Order from: Pinecone, hybrid search (meaning and exact words) over 74 sentences from 16 stores' own pages.</small></p>"
        self.assertIn("</ol>" + line, pages.ask("q", [{**hit, "among": {"sentences": 74, "stores": 16}}]))
        self.assertIn("over 1 sentence from 1 store's own pages.", pages.ask("q", [{**hit, "among": {"sentences": 1, "stores": 1}}]))
        self.assertNotIn("Order from", pages.ask("q", [hit]))  # the search by meaning answered
        self.assertNotIn("Order from", pages.ask("q", []))

    def test_filling_makes_the_index_once_and_copies_what_still_stands(self):
        sent = Pinecone(documents=False, dense=[row(MAIL), row("Gone from the page since then, this one.", id="2")])
        a = an_agent(sent)
        self.assertTrue(fill.make(a.memory))
        self.assertFalse(fill.make(a.memory))
        made, = [json.loads(b) for m, p, b, _ in sent.calls if (m, p) == ("POST", "indexes")]
        self.assertEqual(set(made["schema"]["fields"]["sentence"]), {"type", "embed", "full_text_search"})
        self.assertEqual(fill.fill(a), 1)
        self.assertEqual([(d["_id"], d["sha256"]) for d in sent.docs.values()], [("target-1", page().sha256)])
