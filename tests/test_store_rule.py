import datetime as dt
import json
import unittest

from tests.support import agent, page
from gift_exit import rules
from gift_exit.rules import SILENT, Claim, check


def one(claims, topic):
    return [c for c in claims if c.topic == topic]


class Verbatim(unittest.TestCase):
    def test_a_sentence_that_is_not_on_the_page_becomes_does_not_say(self):
        kept = check([Claim("told", "The giver never hears.", "We never tell the purchaser that a gift was returned.")], [page()])
        self.assertEqual([c.statement for c in one(kept, "told")], [SILENT])
        self.assertEqual(one(kept, "told")[0].sentence, "")

    def test_a_changed_number_in_a_real_sentence_becomes_does_not_say(self):
        real = "Gifts bought in December can be returned within 30 days of purchase."
        self.assertEqual(one(check([Claim("last_day", "", real)], [page()]), "last_day")[0].sentence, real)
        kept = check([Claim("last_day", "", real.replace("30", "90"))], [page()])
        self.assertEqual(one(kept, "last_day")[0].statement, SILENT)

    def test_a_number_cut_short_does_not_match(self):
        self.assertIsNone(page(b"<p>You can return it within 115 days of purchase.</p>").find("15 days of purchase."))

    def test_a_clipped_sentence_comes_back_whole(self):
        kept = check([Claim("money", "The giver's card is refunded.", "refund the giver's card for a gift")], [page()])
        self.assertTrue(one(kept, "money")[0].sentence.startswith("We will not refund"))

    def test_a_statement_with_a_number_its_sentence_lacks_loses_the_statement(self):
        kept = check([Claim("proof", "Bring it within 14 days.", "Please bring your gift receipt to any store.")], [page()])
        self.assertEqual((one(kept, "proof")[0].statement, one(kept, "proof")[0].sentence),
                         ("", "Please bring your gift receipt to any store."))

    def test_text_kept_as_json_in_a_script_is_read(self):
        inner = json.dumps({"title": "How do I return a gift?", "body": "<p>You get a refund on a <a href='/x'>gift card</a>.</p>"})
        found = page(f"<script>window.x={json.dumps(inner)}</script>".encode())
        self.assertEqual(found.find("You get a refund on a gift card."), "You get a refund on a gift card.")
        self.assertIn("How do I return a gift?", [s.heading for s in found.sentences])


class Reading(unittest.TestCase):
    def test_routes_put_the_giver_on_the_other_side(self):
        pages = [page()]
        quiet, loud = rules.routes(check(rules.read_by_pattern(pages), pages))
        self.assertIn("With a gift receipt, we refund the recipient on a Sample Store gift card.", [r["sentence"] for r in quiet])
        mail = next(r for r in loud if "by mail" in r["sentence"])
        self.assertEqual((mail["way"], mail["to"], mail["tells"]), ("by mail", "giver", True))

    def test_last_day_is_the_earliest_the_sentences_give(self):
        claims = [Claim("last_day", "", s) for s in (
            "Purchases made Oct. 30 through Dec. 31 can be returned through Jan. 15, 2027.",
            "Items bought between November 1, 2026 and December 31, 2026 can be returned through January 31, 2027.")]
        self.assertEqual(rules.last_day(claims, dt.date(2026, 12, 25))[0], dt.date(2027, 1, 15))

    def test_a_store_that_refuses_the_page_is_reported_unread_with_the_earlier_capture(self):
        answer, _ = agent(status=403, body=b"").read_store("Amazon")
        self.assertFalse(answer["read"])
        self.assertEqual(answer["unread"][0]["why"], "The store answered 403.")
        self.assertTrue(answer["earlier"]["captured"].startswith("2026-12-26"))


class ModelFixture(unittest.TestCase):
    def test_fixture_model_reading_of_a_store_passes_through_the_check(self):
        a = agent(["openrouter"], {"chat/completions": "model_store"})
        claims = a.read_store("Target", "waffle maker")[1]
        self.assertEqual(one(claims, "money")[0].statement, "You get a store gift card.")
        self.assertEqual(one(claims, "told")[0].statement, SILENT)  # invented sentence
        self.assertEqual(one(claims, "last_day")[0].statement, SILENT)  # 30 days turned into 90
        self.assertEqual(one(claims, "proof")[0].statement, "")  # number the sentence lacks


if __name__ == "__main__":
    unittest.main()
