"""F39: sweatshirts and hoodies are outer layers, so jackets. Tagging lists them under jacket and its prompt
says so; a closet made before moves a shirt tagged sweatshirt or hoodie to the jacket kind when it opens;
the rules still lay such a jacket over a shirt, with warmth that makes sense."""

import os
import sys
import tempfile
import unittest
from datetime import date

from tests.test_server import ServerCase  # first: it puts server/ on sys.path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))

from outfit_buddy import db, rules, tagging  # noqa: E402


class MoveOnOpenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        closet = db.Closet(self.tmp.name)
        self.sweat = closet.add_item("shirt", "a.jpg", {"subkind": "sweatshirt", "warmth": 3,
                                                         "main_color": "grey"})["id"]
        self.hood = closet.add_item("shirt", "b.jpg", {"subkind": "hoodie", "also_as": "jacket"})["id"]
        self.tee = closet.add_item("shirt", "c.jpg", {"subkind": "t-shirt"})["id"]
        self.sweater = closet.add_item("shirt", "d.jpg", {"subkind": "sweater"})["id"]
        self.bare = closet.add_item("shirt", "e.jpg")["id"]
        closet.close()  # add_item does not move: the move is for closets made before F39, on open

    def tearDown(self):
        self.tmp.cleanup()

    def items(self):
        closet = db.Closet(self.tmp.name)
        try:
            return {i["id"]: i for i in closet.list_items()}
        finally:
            closet.close()

    def test_moves_sweatshirts_and_hoodies_keeping_tags(self):
        items = self.items()
        self.assertEqual(items[self.sweat]["kind"], "jacket")
        self.assertEqual(items[self.sweat]["tags"], {"subkind": "sweatshirt", "warmth": 3, "main_color": "grey"})
        self.assertEqual(items[self.hood]["kind"], "jacket")
        self.assertEqual(items[self.hood]["tags"]["subkind"], "hoodie")
        self.assertIsNone(items[self.hood]["tags"]["also_as"], "a jacket's also_as may not name the jacket slot")
        for other in (self.tee, self.sweater, self.bare):
            self.assertEqual(items[other]["kind"], "shirt", "a sweater stays a shirt")

    def test_opening_twice_changes_nothing(self):
        first = self.items()
        self.assertEqual(self.items(), first)


class KindsTest(ServerCase):
    def test_kinds_lists_them_under_jacket_only(self):
        status, out = self.c.call("GET", "/kinds")
        self.assertEqual(status, 200, out)
        for word in ("sweatshirt", "hoodie"):
            self.assertIn(word, out["subkinds"]["jacket"])
            for kind, words in out["subkinds"].items():
                if kind != "jacket":
                    self.assertNotIn(word, words, kind)
        self.assertIn("sweater", out["subkinds"]["shirt"])
        self.assertTrue(tagging.subkind_fits("hoodie", "jacket"))
        self.assertFalse(tagging.subkind_fits("hoodie", "shirt"))


class PromptTest(unittest.TestCase):
    def test_prompt_says_a_sweatshirt_is_a_jacket(self):
        self.assertIn('a sweatshirt or hoodie is a "jacket"', tagging.PROMPT)
        self.assertIn("sweatshirt", tagging.UPLOADED)
        self.assertIn("sweatshirt", tagging.UPLOADED_AUTO)
        self.assertIn('"sweatshirt", "hoodie"', tagging.subkinds_note().split("for a jacket:")[1])


class PickerTest(unittest.TestCase):
    """The rules lay a jacket-kind sweatshirt over a shirt, and its warmth (3) suits a cool day, not a hot one."""
    TODAY = date(2026, 12, 13)
    CLOSET = [
        {"id": 1, "kind": "shirt", "status": "available", "tags": {"subkind": "t-shirt", "warmth": 1}},
        {"id": 2, "kind": "pants", "status": "available", "tags": {"warmth": 2}},
        {"id": 3, "kind": "shoes", "status": "available", "tags": {}},
        {"id": 4, "kind": "jacket", "status": "available", "tags": {"subkind": "sweatshirt", "warmth": 3}},
    ]

    def check(self, candidate, warmth):
        return [b["rule"] for b in rules.check(candidate, self.CLOSET, [], today=self.TODAY,
                                                weather={"warmth": warmth, "rain": False})]

    def test_sweatshirt_over_a_shirt(self):
        outfit = {"shirt": 1, "pants": 2, "shoes": 3, "jacket": 4}
        self.assertEqual(self.check(outfit, [3, 4]), [])
        self.assertEqual(rules.outfit_warmth({k: self.CLOSET[i - 1] for k, i in outfit.items()}), 3)
        self.assertTrue(self.check(outfit, [1, 2]), "too warm for a hot day")
        self.assertTrue(self.check({"shirt": 4, "pants": 2, "shoes": 3}, [3, 4]), "not the shirt itself")


if __name__ == "__main__":
    unittest.main()
