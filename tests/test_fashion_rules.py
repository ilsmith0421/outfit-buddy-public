"""The fashion rules (server/outfit_buddy/fashion.py, docs/fashion-rules.md R2): each code check passes and
fails, the picker sends a pick that breaks one back to Claude (tests/fake_claude.py), and the prompt holds
every REQUIRED rule."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import fashion, picker  # noqa: E402
from tests.test_picker import TODAY, PickerBase, outfit, reply, tags  # noqa: E402


def item(item_id, kind, **tag):
    return {"id": item_id, "kind": kind, "status": "available", "tags": tag}


def broke(outfit_ids, items, exempt=()):
    return [b["rule"] for b in fashion.broken(outfit_ids, items, exempt)]


class ChecksTest(unittest.TestCase):
    """Each check in fashion.py, with an outfit that keeps it and one that breaks it."""

    def check(self, items, rule, outfit_ids=None):
        ids = outfit_ids or {i["kind"]: i["id"] for i in items}
        return rule in broke(ids, items)

    # Rule 1
    def test_same_color(self):
        shirt = item(1, "shirt", main_color="navy", material="cotton", pattern="solid")
        pants = item(2, "pants", main_color="Navy", material="cotton", pattern="solid")
        self.assertTrue(self.check([shirt, pants], "same_color"))
        faded = item(2, "pants", main_color="faded navy", material="cotton", pattern="solid")
        self.assertTrue(self.check([shirt, faded], "same_color"))  # a wear word is not another color
        self.assertFalse(self.check([shirt, item(2, "pants", main_color="khaki", material="cotton")], "same_color"))
        self.assertFalse(self.check([shirt, item(2, "pants", main_color="light navy", material="cotton")],
                                    "same_color"))  # a shade apart: a tonal look
        self.assertFalse(self.check([shirt, item(2, "pants", main_color="navy", material="denim")], "same_color"))
        self.assertFalse(self.check([shirt, item(2, "pants", main_color="navy", material="cotton",
                                                 pattern="plaid")], "same_color"))

    # Rule 2
    def test_belt_shoes(self):
        shoes = item(3, "shoes", main_color="black", material="leather", subkind="dress-shoes")
        brown_belt = item(5, "belt", main_color="tan", material="leather")
        self.assertTrue(self.check([shoes, brown_belt], "belt_shoes"))
        self.assertFalse(self.check([shoes, item(5, "belt", main_color="black", material="leather")], "belt_shoes"))
        sneakers = item(3, "shoes", main_color="black", material="leather", subkind="sneakers")
        self.assertFalse(self.check([sneakers, brown_belt], "belt_shoes"))  # sneakers set no leather color
        canvas = item(5, "belt", main_color="brown", material="canvas")
        self.assertFalse(self.check([shoes, canvas], "belt_shoes"))

    # Rule 3
    def test_leather_mix(self):
        shoes = item(3, "shoes", main_color="black", material="leather", subkind="dress-shoes")
        watch = item(6, "watch", main_color="brown", material="leather")
        self.assertTrue(self.check([shoes, watch], "leather_mix"))
        self.assertTrue(self.check([item(5, "belt", main_color="black", material="leather"), watch], "leather_mix"))
        self.assertFalse(self.check([shoes, item(6, "watch", main_color="black", material="leather")],
                                    "leather_mix"))
        self.assertFalse(self.check([shoes, item(6, "watch", main_color="silver", material="metal")],
                                    "leather_mix"))
        self.assertFalse(self.check([shoes, item(6, "watch", main_color="rust", material="leather")],
                                    "leather_mix"))  # not a brown family color

    # Rule 4
    def test_two_patterns(self):
        plaid = item(1, "shirt", pattern="plaid")
        self.assertTrue(self.check([plaid, item(2, "pants", pattern="striped")], "two_patterns"))
        self.assertTrue(self.check([plaid, item(4, "jacket", pattern="camo")], "two_patterns"))
        self.assertFalse(self.check([plaid, item(2, "pants", pattern="solid")], "two_patterns"))
        self.assertFalse(self.check([plaid, item(4, "jacket", pattern="heathered")], "two_patterns"))
        self.assertFalse(self.check([plaid, item(4, "jacket", pattern="pin stripe")], "two_patterns"))
        self.assertTrue(self.check([plaid, item(4, "jacket", pattern="tonal plaid")], "two_patterns"))

    # Rule 5
    def test_formality_spread(self):
        tee = item(1, "shirt", formality=3)
        self.assertTrue(self.check([tee, item(2, "pants", formality=6)], "formality_spread"))
        self.assertFalse(self.check([tee, item(2, "pants", formality=5)], "formality_spread"))
        self.assertTrue(self.check([tee, item(2, "pants", formality=4), item(4, "jacket", formality=8)],
                                   "formality_spread"))
        # The shoes may sit one step further out: dress shoes with a plain tee and jeans
        clothes = [item(1, "shirt", formality=4), item(2, "pants", formality=4)]
        self.assertFalse(self.check(clothes + [item(3, "shoes", formality=7)], "formality_spread"))
        self.assertTrue(self.check(clothes + [item(3, "shoes", formality=9)], "formality_spread"))
        self.assertFalse(self.check([tee, item(2, "pants")], "formality_spread"))  # untagged: skipped

    # Rule 6
    def test_shoes_bottom(self):
        dress = item(3, "shoes", subkind="dress-shoes")
        self.assertTrue(self.check([item(2, "pants", subkind="shorts"), dress], "shoes_bottom"))
        self.assertTrue(self.check([item(2, "pants", subkind="joggers"), item(3, "shoes", subkind="loafers")],
                                   "shoes_bottom"))
        self.assertTrue(self.check([item(4, "jacket", subkind="blazer"), item(3, "shoes", subkind="running-shoes")],
                                   "shoes_bottom"))
        self.assertFalse(self.check([item(2, "pants", subkind="chinos"), dress], "shoes_bottom"))
        self.assertFalse(self.check([item(2, "pants", subkind="shorts"), item(3, "shoes", subkind="sneakers")],
                                    "shoes_bottom"))

    # Rule 7
    def test_denim_on_denim(self):
        jeans = item(2, "pants", main_color="dark blue", material="denim", subkind="jeans")
        self.assertTrue(self.check([jeans, item(4, "jacket", main_color="dark blue", subkind="denim-jacket")],
                                   "denim_on_denim"))
        self.assertTrue(self.check([jeans, item(1, "shirt", main_color="dark blue", material="denim")],
                                   "denim_on_denim"))
        self.assertFalse(self.check([jeans, item(4, "jacket", main_color="light blue", subkind="denim-jacket")],
                                    "denim_on_denim"))
        self.assertFalse(self.check([jeans, item(4, "jacket", main_color="dark blue", material="wool")],
                                    "denim_on_denim"))

    def test_untagged_outfit_keeps_every_rule(self):
        items = [item(1, "shirt"), item(2, "pants"), item(3, "shoes"), item(5, "belt"), item(6, "watch")]
        self.assertEqual(broke({"shirt": 1, "pants": 2, "shoes": 3, "belt": 5, "watch": 6}, items), [])

    def test_chosen_pieces_are_exempt_together(self):
        shirt = item(1, "shirt", main_color="navy", material="cotton")
        pants = item(2, "pants", main_color="navy", material="cotton")
        ids = {"shirt": 1, "pants": 2}
        self.assertEqual(broke(ids, [shirt, pants], exempt=(1, 2)), [])
        self.assertEqual(broke(ids, [shirt, pants], exempt=(1,)), ["same_color"])  # the pants were Claude's

    def test_every_check_has_a_rule_name(self):
        self.assertEqual(len(fashion.CHECKS), len(fashion.RULES))


class PickerFashionTest(PickerBase):
    """The picker sends a pick that breaks a fashion rule back to Claude and asks again."""

    def setUp(self):
        super().setUp()
        self.navy_shirt = self.closet.add_item("shirt", "n1.jpg", dict(tags("navy"), material="cotton"))["id"]
        self.navy_pants = self.closet.add_item("pants", "n2.jpg", dict(tags("navy"), material="cotton"))["id"]

    def test_same_color_shirt_and_pants_is_sent_back(self):
        same = outfit(self.navy_shirt, self.navy_pants, self.shoes_c, why="all navy")
        self.steps(reply(same, *self.alts()), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertEqual(out["tries"], 2)
        self.assertIn("shirt %d and pants %d are both navy" % (self.navy_shirt, self.navy_pants), prompts[1])
        self.assertIn("broke the server's hard rules", prompts[1])
        self.assertNotEqual(out["outfit"]["pants"], self.navy_pants)
        self.assertEqual(out["why"], self.good()["why"])

    def test_chosen_shirt_and_pants_of_one_color_are_kept(self):
        same = outfit(self.navy_shirt, self.navy_pants, self.shoes_c, why="all navy")
        alts = [dict(same, shoes=self.shoes_b, why="b"), dict(same, shoes=self.shoes_a, why="a")]
        self.steps(reply(same, *alts))
        out = picker.pick(self.closet, "casual", None, today=TODAY, chosen=(self.navy_shirt, self.navy_pants))
        self.assertEqual(len(self.prompts()), 1)
        self.assertEqual(out["outfit"]["pants"], self.navy_pants)

    def test_prompt_holds_every_required_rule(self):
        self.steps(self.full())
        self.pick()
        prompt = self.prompts()[0]
        self.assertIn(fashion.FASHION_RULES, prompt)
        self.assertIn("Fashion rules (required", prompt)
        for n in range(1, 11):  # docs/fashion-rules.md's REQUIRED rules are 1-10
            self.assertIn("\n%d. " % n, fashion.FASHION_RULES)
        for words in ("not the same color", "belt matches the shoes", "Never mix black and brown leather",
                      "At most one loud pattern", "formality together", "The shoes fit the pants",
                      "Denim on denim", "A jacket goes with the other colors", "Athletic pieces",
                      "not lighter than the pants"):
            self.assertIn(words, prompt)


if __name__ == "__main__":
    unittest.main()
