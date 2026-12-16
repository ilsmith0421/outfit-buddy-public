"""The optional fashion rules 11-17 (docs/fashion-rules.md, F55a): the prompt asks Claude to weigh each one
and mark it for every outfit; a reply missing a mark is asked again within the retry limit, then shown
anyway (tests/fake_claude.py stands in for Claude)."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, picker  # noqa: E402,F401  (app first: picker alone is a circular import)
from tests.test_picker import ALL_MARKS, PickerBase, reply  # noqa: E402


def without(obj, *rules):
    """obj with the marks of the given optional rules taken out."""
    return dict(obj, soft_rules={k: v for k, v in obj["soft_rules"].items() if int(k) not in rules})


class MarksTest(unittest.TestCase):
    """soft_marks() reads Claude's marks, never raising on a bad one."""

    def test_reads_each_mark_and_its_reason(self):
        marks = picker.soft_marks({"soft_rules": {
            "11": {"mark": "met", "reason": None},
            "12": {"mark": "not met", "reason": "  three bold colors "},
            "14": {"mark": "can't tell", "reason": "no skin tone stored"},
            "15": "not met: all cotton",
            "16": "Can’t tell",
            "17": {"mark": "NOT_MET", "reason": "no third piece"}}})
        self.assertEqual(marks[11], {"mark": "met", "reason": None})
        self.assertEqual(marks[12], {"mark": "not_met", "reason": "three bold colors"})
        self.assertEqual(marks[14], {"mark": "cant_tell", "reason": "no skin tone stored"})
        self.assertEqual(marks[15], {"mark": "not_met", "reason": "all cotton"})
        self.assertEqual(marks[16], {"mark": "cant_tell", "reason": None})
        self.assertEqual(marks[17]["mark"], "not_met")
        self.assertEqual(picker.missing_marks(marks), [13])
        marks[12]["reason"] = None  # "not met" needs its short reason
        self.assertEqual(picker.missing_marks(marks), [12, 13])

    def test_a_list_of_marks_is_read_too(self):
        marks = picker.soft_marks({"soft_rules": [{"rule": 13, "mark": "met"}, {"rule": "14", "mark": "can't tell"}]})
        self.assertEqual(sorted(marks), [13, 14])

    def test_bad_marks_are_missing_not_errors(self):
        for raw in (None, "met", 5, [], {"11": "maybe", "99": "met", "x": "met", "12": 3}):
            self.assertEqual(picker.soft_marks({"soft_rules": raw}), {}, raw)
        self.assertEqual(picker.soft_marks("not an object"), {})
        self.assertEqual(picker.missing_marks({}), list(range(11, 18)))

    def test_marks_list_is_in_rule_order(self):
        marks = picker.soft_marks({"soft_rules": {"14": "can't tell: no skin tone", "11": "met"}})
        self.assertEqual(picker.marks_list(marks), [
            {"rule": 11, "mark": "met", "reason": None},
            {"rule": 14, "mark": "cant_tell", "reason": "no skin tone"}])


class SoftRulesPickTest(PickerBase):
    """The pick asks for the marks, asks again when one is missing, and shows the outfit anyway."""

    def test_prompt_holds_every_optional_rule(self):
        self.steps(self.full())
        self.pick()
        prompt = self.prompts()[0]
        self.assertIn(picker.SOFT_RULES_TEXT, prompt)
        self.assertIn("weigh each of these", prompt)
        for n in range(11, 18):  # docs/fashion-rules.md's OPTIONAL rules are 11-17
            self.assertIn("\n%d. " % n, picker.SOFT_RULES_TEXT)
        for words in ("Color wheel pairings", "60-30-10", "One statement piece", "skin tone", "Mix textures",
                      "Seasonal palettes", "The third piece"):
            self.assertIn(words, prompt)
        self.assertIn('"soft_rules"', prompt)
        self.assertIn("can't tell", prompt)

    def test_marks_are_in_the_answer(self):
        good = dict(self.good(), soft_rules=dict(ALL_MARKS, **{
            "14": {"mark": "can't tell", "reason": "no skin tone stored"},
            "17": {"mark": "not met", "reason": "no jacket"}}))
        # The alternates meet no more optional rules, so the main pick stays main (F55b ranks by them).
        self.steps(reply(good, *[dict(a, soft_rules=good["soft_rules"]) for a in self.alts()]))
        out = self.pick()
        self.assertEqual(len(self.prompts()), 1)
        marks = {m["rule"]: m for m in out["soft_rules"]}
        self.assertEqual(sorted(marks), list(range(11, 18)))
        self.assertEqual(marks[14], {"rule": 14, "mark": "cant_tell", "reason": "no skin tone stored"})
        self.assertEqual(marks[17], {"rule": 17, "mark": "not_met", "reason": "no jacket"})
        self.assertEqual(marks[11]["mark"], "met")
        for alt in out["alternates"]:
            self.assertEqual(len(alt["soft_rules"]), 7)

    def test_a_missing_mark_is_asked_again(self):
        alts = self.alts()
        alts[1] = without(alts[1], 14)
        self.steps(reply(self.good(), *alts), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertEqual(out["tries"], 2)
        self.assertIn("(shirt %d, pants %d, shoes %d): no mark (or a \"not met\" with no reason) for optional rule 14"
                      % (self.shirt_new, self.pants_b, self.shoes_c), prompts[1])
        self.assertNotIn("no mark (or", prompts[0])
        self.assertIn(picker.SOFT_RETRY_NOTE, prompts[1])
        for shown in [out] + out["alternates"]:
            self.assertEqual(len(shown["soft_rules"]), 7)

    def test_a_main_pick_with_no_marks_is_asked_again(self):
        bare = dict(self.good())
        del bare["soft_rules"]
        self.steps(reply(bare, *self.alts()), self.full())
        out = self.pick()
        self.assertEqual(len(self.prompts()), 2)
        self.assertIn("for optional rules 11, 12, 13, 14, 15, 16, 17", self.prompts()[1])
        self.assertEqual(len(out["soft_rules"]), 7)

    def test_still_missing_after_the_retries_is_shown(self):
        main = without(self.good(), 12, 13)
        alts = [without(a, *range(11, 18)) for a in self.alts()]
        self.steps(reply(main, *alts))  # the same reply every time
        out = self.pick()
        self.assertEqual(len(self.prompts()), 1 + picker.MAX_RETRIES)
        self.assertEqual(out["tries"], 1 + picker.MAX_RETRIES)
        self.assertEqual(out["outfit"]["shoes"], self.shoes_a)
        self.assertEqual(out["why"], self.good()["why"])
        self.assertEqual([m["rule"] for m in out["soft_rules"]], [11, 14, 15, 16, 17])
        self.assertEqual(len(out["alternates"]), 2)
        for alt in out["alternates"]:
            self.assertEqual(alt["soft_rules"], [])
            self.assertIsInstance(alt["id"], int)

    def test_a_later_reply_fills_in_the_marks(self):
        # The second reply gives the same outfits with every mark: the shown outfits carry them.
        bare = [without(o, *range(11, 18)) for o in [self.good()] + self.alts()]
        self.steps(reply(*bare), self.full())
        out = self.pick()
        self.assertEqual(len(self.prompts()), 2)
        self.assertEqual(len(out["soft_rules"]), 7)

    def test_a_marks_retry_that_breaks_rules_keeps_the_first_outfits(self):
        bare = [without(o, 15) for o in [self.good()] + self.alts()]
        broken = reply(dict(self.good(), shirt=99999), *self.alts())  # an id not in the closet
        self.steps(reply(*bare), broken, broken)
        out = self.pick()
        self.assertEqual(out["outfit"]["shirt"], self.shirt_new)
        # The same three outfits (the alternates got full marks later, so F55b may rank one first).
        self.assertEqual(sorted(o["outfit"]["shoes"] for o in [out] + out["alternates"]),
                         sorted([self.shoes_a, self.shoes_b, self.shoes_c]))


if __name__ == "__main__":
    unittest.main()
