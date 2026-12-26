import random
import unittest

from tests.support import agent
from gift_exit import circles
from gift_exit.agent import Refused

CIRCLES = ["family", "work", "choir", "neighbours", "book club", "school"]


def household(rng):
    people = [{"id": i, "name": f"Person {i}", "likes": "", "occasions": [],
               "circles": [c.upper() if rng.random() < .2 else c for c in rng.sample(CIRCLES, rng.randint(0, 3))]}
              for i in range(rng.randint(2, 14))]
    giver = rng.choice(people)
    present = rng.sample(people, rng.randint(0, min(4, len(people))))
    return people, giver, present


class Generated(unittest.TestCase):
    def test_nobody_near_the_giver_survives_in_1000_households(self):
        rng = random.Random(20261226)
        allowed_total = refused_total = 0
        for _ in range(1000):
            people, giver, present = household(rng)
            proposed = rng.sample(people, len(people))
            allowed, refused = circles.sort_out(proposed, giver, present)
            self.assertEqual(len(allowed) + len(refused), len(people))
            seen = {p["id"] for p in present}
            for person in allowed:
                self.assertNotEqual(person["id"], giver["id"])
                self.assertNotIn(person["id"], seen)
                self.assertFalse({c.lower() for c in person["circles"]} & {c.lower() for c in giver["circles"]})
            for person, why in refused:
                self.assertTrue(why)
                near = (person["id"] == giver["id"] or person["id"] in seen or not person["circles"] or not giver["circles"]
                        or {c.lower() for c in person["circles"]} & {c.lower() for c in giver["circles"]})
                self.assertTrue(near, "refused without cause")
            allowed_total += len(allowed)
            refused_total += len(refused)
        self.assertGreater(allowed_total, 500)
        self.assertGreater(refused_total, 500)
        print(f"\n1000 households: {allowed_total} candidates allowed, {refused_total} refused")


class ByHand(unittest.TestCase):
    def setUp(self):
        self.a = agent(["openrouter"], {"chat/completions": "model_people"})
        r = self.a.records
        self.carol = r.save_person("Aunt Carol", ["family"])
        self.ned = r.save_person("Uncle Ned", ["Family"], "waffles")
        self.rosa = r.save_person("Rosa", ["choir"], "baking", [{"name": "birthday", "date": "1990-02-10"}])
        self.dave = r.save_person("Dave", ["work"], "brunch")
        self.gift = r.add_gift("waffle maker", self.carol, "", "2026-12-25", [self.dave])

    def test_fixture_model_suggestions_are_filtered_and_the_refusal_says_why(self):
        found = self.a.propose(self.a.records.gift(self.gift))
        self.assertEqual([p["name"] for p in found["people"]], ["Rosa"])
        self.assertTrue(found["people"][0]["occasion"]["date"].endswith("-02-10"))
        self.assertEqual([(r["name"], r["why"]) for r in found["refused"]],
                         [("Uncle Ned", ["Uncle Ned and Aunt Carol are both in your family circle."])])

    def test_the_same_check_runs_when_a_gift_is_given(self):
        for person, words in ((self.ned, "both in your family circle"), (self.dave, "was there when you opened it"),
                              (self.carol, "gave you this")):
            with self.assertRaisesRegex(Refused, words):
                self.a.give(self.gift, person)
            with self.assertRaisesRegex(Refused, words):
                self.a.plan(self.gift, person, "2030-01-01")
        self.assertEqual(self.a.records.gift(self.gift)["state"], "undecided")
        self.a.give(self.gift, self.rosa)
        self.assertEqual(self.a.records.gift(self.gift)["state"], "passed on")
        self.assertEqual(self.a.records.person(self.carol)["name"], "Aunt Carol")

    def test_no_circle_on_record_is_a_refusal(self):
        new = self.a.records.save_person("Someone New")
        with self.assertRaisesRegex(Refused, "no circle recorded"):
            self.a.give(self.gift, new)


if __name__ == "__main__":
    unittest.main()
