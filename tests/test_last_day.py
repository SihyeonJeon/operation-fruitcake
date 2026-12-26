"""Last days. The store sentences are the stores' own, read on 2026-12-26."""
import datetime as dt
import unittest

from tests.support import agent
from gift_exit import goods, rules
from gift_exit.rules import Claim

GOT = dt.date(2026, 12, 25)
APPLE = ("Apple & Beats products and mobile phones (unlocked or pre-paid): You'll have 14 days from December 26 to make a "
         "return - items must be returned by January 8, 2027.")
ELECTRONICS = ("Electronics & Entertainment items (excluding Apple and Beats): You'll have 30 days from December 26 to make a "
               "return - items must be returned by January 24, 2027.")
PLUS = ("Most Target Plus™ items (excluding seasonal holiday décor) will have 30 days from December 26 to make a return - "
        "items must be returned by January 24, 2027.")
MOST = "Most unopened items sold by Target in new condition and returned within 90 days will receive a refund or exchange."
BEST_BUY = ("Purchases made Oct. 30 through Dec. 31 have an extended return period through Jan. 15, 2027, excluding items "
            "purchased with a third-party contract (e.g., activatable devices [cell phones, cellular tablets, mobile hotspots, "
            "cellular wearables] and AppleCare+ plans, etc.), and holiday decorations (e.g., artificial trees, lights, "
            "decorations, etc.).")
TARGET_PAGE = "".join(f"<p>{s}</p>" for s in (APPLE, ELECTRONICS, PLUS, MOST)).encode() + b"".join(
    b"<p>Filler line number %d about other things.</p>" % i for i in range(25))


def settle(sentences, item, store="Target", bought=None):
    return rules.settle([Claim("last_day", "", s) for s in sentences], item, store, GOT, bought)


class WhoseDay(unittest.TestCase):
    def test_a_waffle_maker_does_not_get_the_day_for_apple_products(self):
        claims, best, aside = settle([ELECTRONICS, APPLE, PLUS, MOST], "waffle maker shaped like a moose")
        self.assertEqual((best["day"], best["claim"].sentence), (dt.date(2027, 3, 25), MOST))
        self.assertEqual({c.sentence for c in aside}, {APPLE, ELECTRONICS})
        self.assertEqual([c.sentence for c in claims if c.covers == "unsure"], [PLUS])

    def test_a_phone_does_get_it(self):
        self.assertEqual(settle([ELECTRONICS, APPLE, MOST], "mobile phone")[1]["claim"].sentence, APPLE)

    def test_only_other_goods_leaves_no_day_and_says_so(self):
        claims, best, _ = settle([APPLE], "wool scarf")
        self.assertIsNone(best)
        self.assertEqual([c.statement for c in claims], [rules.OTHER_GOODS])

    def test_what_words_cannot_settle_is_shown_without_a_day(self):
        for item, sentence in (("wireless earbuds", APPLE), ("thing from my uncle", APPLE), ("wool scarf", PLUS)):
            claims, best, _ = settle([sentence], item)
            self.assertIsNone(best, item)
            self.assertEqual([(c.sentence, c.covers) for c in claims], [(sentence, "unsure")])

    def test_goods_a_sentence_leaves_out(self):
        self.assertEqual(goods.covers(BEST_BUY, "wireless earbuds", "Best Buy")[0], "yes")
        self.assertEqual(goods.covers(BEST_BUY, "a mobile phone", "Best Buy")[0], "no")
        self.assertEqual(goods.covers(BEST_BUY, "artificial tree with lights", "Best Buy")[0], "no")

    def test_a_stores_own_name_is_not_a_kind_of_goods(self):
        s = "Eligible products at the Apple Store Online that are received between November 6, 2026 and December 25, 2026, may be returned through January 8, 2027."
        self.assertEqual(settle([s], "phone case with a plush reindeer", "Apple")[1]["day"], dt.date(2027, 1, 8))
        s = "Eligible products purchased from Ulta Beauty at Ulta Beauty stores can be returned through January 31, 2027."
        self.assertEqual(goods.covers(s, "wool scarf", "Ulta")[0], "yes")

    def test_a_sentence_about_it_is_read_with_the_one_before(self):
        a = agent(body=b"<p>Bought used gear online? You can return it within 30 days of purchase.</p>" + b"".join(
            b"<p>Filler line number %d about other things.</p>" % i for i in range(25)))
        found = a.read_store("REI", "camping hammock", GOT)
        self.assertIsNone(found["last_day"])
        self.assertIn("Bought used gear online? You can return it within 30 days of purchase.",
                      [c["sentence"] for c in found["claims"] if c["covers"] == "unsure"])

    def test_the_earliest_of_two_dates_and_a_date_before_a_count(self):
        both = ["Purchases made Oct. 30 through Dec. 31 can be returned through Jan. 15, 2027.",
                "Most items bought between November 1, 2026 and December 31, 2026 can be returned through January 31, 2027.",
                "Most items can be returned within 14 days of purchase."]
        self.assertEqual(settle(both, "scarf")[1]["day"], dt.date(2027, 1, 15))

    def test_days_count_from_the_receipt_when_there_is_one(self):
        best = settle([MOST], "waffle maker", bought=dt.date(2026, 12, 12))[1]
        self.assertEqual(best["day"], dt.date(2027, 3, 12))
        self.assertIn("the day it was bought", best["how"])

    def test_the_wake_up_uses_the_day_on_show_and_goes_when_the_day_goes(self):
        a = agent(body=TARGET_PAGE)
        g = a.records.add_gift("waffle maker", a.records.save_person("Carol", ["family"]), "Target", "2026-12-25")
        a.records.set_gift(g, last_day="2027-01-08", last_day_from="store")
        a.work_out(g)
        self.assertEqual(a.records.gift(g)["last_day"], "2027-03-25")
        self.assertEqual([at.date() for at in a.waker.automations.held.values()], [dt.date(2027, 3, 18)])
        self.assertIn(MOST, a.waker.pending()[0]["why"])
        a.library.fetcher = lambda url: (403, b"", "")
        with a.records.write() as db:
            db.execute("delete from pages")
        a.work_out(g)
        self.assertIsNone(a.records.gift(g)["last_day"])
        self.assertEqual(a.waker.automations.held, {})


class ModelFixture(unittest.TestCase):
    def choose(self, fixture, item="waffle maker"):
        return agent(["gemini"], {":generateContent": fixture}, body=TARGET_PAGE).read_store("Target", item, GOT)

    def test_fixture_model_picks_the_sentence_for_this_gift(self):
        found = self.choose("model_days_right")
        self.assertEqual((found["last_day"]["day"], found["last_day"]["sentence"]), ("2027-03-25", MOST))

    def test_fixture_model_cannot_bring_back_other_goods(self):
        self.assertIsNone(self.choose("model_days_wrong")["last_day"])

    def test_fixture_model_settles_what_words_leave_open(self):
        found = self.choose("model_days_open")["last_day"]
        self.assertEqual(found["day"], "2027-01-24")
        self.assertIn("fixture-model picked it", found["why"])


if __name__ == "__main__":
    unittest.main()
